from django.http import HttpResponseForbidden, HttpResponseNotFound
from rest_framework import permissions
from rest_framework.exceptions import NotFound, PermissionDenied


def get_user_role(user) -> str:
    if not user or not user.is_authenticated:
        return 'ANONYMOUS'
    if hasattr(user, 'profile'):
        return user.profile.role
    if user.is_superuser or user.is_staff:
        return 'SPOC_ADMIN'
    return 'OWNER'


def is_internal_mdt_user(user) -> bool:
    role = get_user_role(user)
    return (
        role in ('SPOC_ADMIN', 'CREATIVE_LEAD', 'TECH_LEAD', 'SUPER_ADMIN')
        or bool(user and user.is_staff)
    )


class IsAuthenticatedTenantOrMDTStaff(permissions.BasePermission):
    """
    Sistem Otorisasi Berbasis Role (RBAC) & Multi-Tenant Isolation:
    - Owner/Client hanya dapat mengakses data milik Tenant-nya sendiri.
    - Admin/SPOC MDT (Fitri Nur Andriyani), Creative Lead, dan Tech Lead memiliki akses operasional lintas tenant.
    """

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if is_internal_mdt_user(request.user):
            return True

        user_tenant = getattr(getattr(request.user, 'profile', None), 'tenant', None)
        if not user_tenant:
            return False

        obj_tenant = getattr(obj, 'tenant', None)
        if obj_tenant is not None:
            return obj_tenant.id == user_tenant.id

        # Jika objek adalah Tenant itu sendiri
        if hasattr(obj, 'company_name') and hasattr(obj, 'package'):
            return obj.id == user_tenant.id

        return False


class CanTransitionTicketStatus(permissions.BasePermission):
    """
    Otorisasi perubahan status InstructionTicket:
    - SPOC_ADMIN dapat mengubah ke semua status (Submitted -> In Progress -> Internal Review -> Client Approval -> Done).
    - CREATIVE_LEAD & TECH_LEAD dapat memproses tiket teknis/kreatif hingga Done.
    - OWNER dapat menyetujui (Client Approval -> Done) atau mengajukan revisi.
    """

    def has_object_permission(self, request, view, obj):
        role = get_user_role(request.user)
        if role in ('SPOC_ADMIN', 'CREATIVE_LEAD', 'TECH_LEAD') or request.user.is_staff:
            return True

        user_tenant = getattr(getattr(request.user, 'profile', None), 'tenant', None)
        return bool(user_tenant and obj.tenant_id == user_tenant.id)


def is_spoc_admin(user) -> bool:
    """
    Hanya SPOC_ADMIN atau SUPER_ADMIN (atau superuser).
    CREATIVE_LEAD dan TECH_LEAD memiliki profile.role masing-masing sehingga returns False.
    """
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    profile = getattr(user, 'profile', None)
    if profile is None:
        return False
    return profile.role in ('SPOC_ADMIN', 'SUPER_ADMIN')


def is_super_admin(user) -> bool:
    """
    SUPER_ADMIN memiliki akses penuh lintas tenant + manajemen bonus limit + token.
    Hanya: profile.role == 'SUPER_ADMIN' ATAU user.is_superuser (bukan is_staff biasa).
    """
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    profile = getattr(user, 'profile', None)
    return bool(profile is not None and profile.role == 'SUPER_ADMIN')


class IsSocifySPOCOrOwner(permissions.BasePermission):
    """
    RBAC khusus modul Socify SPOC:
    - Diizinkan: SPOC_ADMIN (lintas tenant) dan OWNER yang terikat ke Tenant (khusus tenant sendiri).
    - Ditolak (403 / 401): Unauthenticated, CREATIVE_LEAD, TECH_LEAD, dan OWNER tanpa tenant.
    """
    message = 'Akses Socify SPOC dibatasi hanya untuk SPOC Admin dan Owner tenant terkait.'

    def has_permission(self, request, view) -> bool:
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return False
        if is_spoc_admin(user):
            return True
        if get_user_role(user) == 'OWNER':
            user_tenant = getattr(getattr(user, 'profile', None), 'tenant', None)
            return bool(user_tenant and user_tenant.is_active)
        return False

    def has_object_permission(self, request, view, obj) -> bool:
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return False
        if is_spoc_admin(user):
            return True
        if get_user_role(user) != 'OWNER':
            return False

        user_tenant = getattr(getattr(user, 'profile', None), 'tenant', None)
        if not user_tenant or not user_tenant.is_active:
            return False
        user_tenant_id = user_tenant.id

        if hasattr(obj, 'tenant_id'):
            return obj.tenant_id == user_tenant_id

        content = getattr(obj, 'content', None)
        if content is not None and hasattr(content, 'tenant_id'):
            return content.tenant_id == user_tenant_id

        if hasattr(obj, 'company_name') and hasattr(obj, 'package'):
            return obj.id == user_tenant_id

        return False


def _extract_socify_requested_slug(request, explicit_slug=None) -> str:
    if explicit_slug is not None:
        return str(explicit_slug).strip()
    if hasattr(request, 'query_params'):
        q_slug = request.query_params.get('tenant')
    else:
        q_slug = request.GET.get('tenant')
    post_slug = request.POST.get('tenant_slug') if hasattr(request, 'POST') else ''
    return str(q_slug or post_slug or '').strip()


def resolve_socify_tenant(request, explicit_slug=None):
    """
    Tenant resolver untuk HTML views Socify (/dashboard/socify/...).
    Returns tuple (Tenant | None, HttpResponse | None).
    """
    from .models import Tenant

    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return None, HttpResponseForbidden('Autentikasi diperlukan untuk mengakses Socify SPOC.')

    requested_slug = _extract_socify_requested_slug(request, explicit_slug=explicit_slug)

    if is_spoc_admin(user):
        if requested_slug:
            selected = Tenant.objects.filter(slug=requested_slug, is_active=True).first()
            if not selected:
                return None, HttpResponseNotFound(f"Tenant '{requested_slug}' tidak ditemukan atau tidak aktif.")
            return selected, None
        default_tenant = Tenant.objects.filter(is_active=True).order_by('company_name').first()
        if not default_tenant:
            return None, HttpResponseNotFound('Belum ada tenant aktif yang tersedia.')
        return default_tenant, None

    if get_user_role(user) != 'OWNER':
        return None, HttpResponseForbidden('Akses Socify SPOC dibatasi untuk SPOC Admin dan Owner.')

    user_tenant = getattr(getattr(user, 'profile', None), 'tenant', None)
    if not user_tenant or not user_tenant.is_active:
        return None, HttpResponseForbidden('Akun Owner belum terhubung ke Tenant aktif manapun.')

    if requested_slug and requested_slug != user_tenant.slug:
        return None, HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Owner hanya dapat mengakses data Socify milik tenant sendiri.'
        )

    return user_tenant, None


def resolve_socify_api_tenant(request, explicit_slug=None):
    """
    Tenant resolver untuk DRF API views Socify (/api/v1/socify/...).
    Raises PermissionDenied (HTTP 403) atau NotFound (HTTP 404) secara eksplisit.
    """
    from .models import Tenant

    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        raise PermissionDenied('Autentikasi diperlukan untuk mengakses API Socify.')

    requested_slug = _extract_socify_requested_slug(request, explicit_slug=explicit_slug)

    if is_spoc_admin(user):
        if requested_slug:
            selected = Tenant.objects.filter(slug=requested_slug, is_active=True).first()
            if not selected:
                raise NotFound(f"Tenant '{requested_slug}' tidak ditemukan atau tidak aktif.")
            return selected
        default_tenant = Tenant.objects.filter(is_active=True).order_by('company_name').first()
        if not default_tenant:
            raise NotFound('Belum ada tenant aktif yang tersedia.')
        return default_tenant

    if get_user_role(user) != 'OWNER':
        raise PermissionDenied('Akses API Socify dibatasi untuk SPOC Admin dan Owner.')

    user_tenant = getattr(getattr(user, 'profile', None), 'tenant', None)
    if not user_tenant or not user_tenant.is_active:
        raise PermissionDenied('Akun Owner belum terhubung ke Tenant aktif manapun.')

    if requested_slug and requested_slug != user_tenant.slug:
        raise PermissionDenied(
            'Akses ditolak (HTTP 403): Owner hanya dapat mengakses data Socify milik tenant sendiri.'
        )

    return user_tenant
