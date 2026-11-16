from rest_framework import permissions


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
    return role in ('SPOC_ADMIN', 'CREATIVE_LEAD', 'TECH_LEAD') or (user and user.is_staff)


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
