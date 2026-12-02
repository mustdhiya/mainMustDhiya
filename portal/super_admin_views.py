"""
Super Admin Dashboard & API Token Manager
- /dashboard/super-admin/ — dashboard lintas tenant (semua prospek WA + kuota + bonus limit)
- /dashboard/super-admin/bonus/<uuid:tenant_id>/ — form grant bonus limit
- /dashboard/super-admin/tokens/ — daftar & buat API token untuk semua role
- /dashboard/super-admin/tokens/create/ — POST buat token
"""
import uuid as _uuid
from collections import defaultdict

from django.contrib import messages as _flash
from django.contrib.auth.models import User as DjangoUser
from django.urls import reverse as _reverse_url
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from .models import (
    ApiToken,
    DivisionAssignment,
    RevenueConfig,
    Tenant,
    TenantBillingRecord,
    UsageQuota,
    UserProfile,
    WhatsAppLead,
)
from .permissions import get_user_role, is_super_admin


def _guard_super_admin(request):
    """Throw 403 jika bukan SUPER_ADMIN / superuser."""
    if not is_super_admin(request.user):
        raise PermissionDenied('Akses Super Admin ditolak (HTTP 403).')
    return True


@login_required(login_url='/login/')
def super_admin_dashboard_view(request):
    """
    Dashboard Super Admin: semua prospek lintas tenant + kuota + bonus limit aktif.
    """
    _guard_super_admin(request)

    granted_id = (request.GET.get('granted') or '').strip()
    granted_amount = (request.GET.get('amount') or '').strip()

    tenants = list(
        Tenant.objects.filter(is_active=True)
        .prefetch_related('quotas', 'omnichannel_configs')
        .order_by('company_name')
    )
    tenant_ids = [t.id for t in tenants]

    # Aggregate prospek per tenant (funnel status)
    lead_counts = {
        'total': 0,
        'menjawab': 0,
        'tertarik': 0,
        'sangat_tertarik': 0,
        'closing': 0,
        'perlu_di_up': 0,
    }
    if tenant_ids:
        total = (
            WhatsAppLead.objects.filter(tenant__id__in=tenant_ids)
            .aggregate(total=Count('id'))['total']
        )
        lead_counts['total'] = total
        for code, key in [
            ('MENJAWAB', 'menjawab'),
            ('TERTARIK', 'tertarik'),
            ('SANGAT_TERTARIK', 'sangat_tertarik'),
            ('CLOSING', 'closing'),
        ]:
            lead_counts[key] = (
                WhatsAppLead.objects.filter(tenant__id__in=tenant_ids, funnel_status=code)
                .aggregate(c=Count('id'))['c']
            )
        lead_counts['perlu_di_up'] = (
            WhatsAppLead.objects.filter(tenant__id__in=tenant_ids, handoff_status='PERLU_DI_UP')
            .aggregate(c=Count('id'))['c']
        )

    # Semua prospek lintas tenant (limit 100 terbaru untuk dashboard)
    recent_leads = list(
        WhatsAppLead.objects.filter(Q(tenant__id__in=tenant_ids) | Q(tenant__isnull=True))
        .select_related('tenant')
        .order_by('-updated_at', '-id')[:100]
    ) if tenant_ids else []

    # Daftar token aktif
    active_tokens = list(ApiToken.objects.filter(is_active=True).select_related('user', 'tenant')[:50])

    context = {
        'tenants': tenants,
        'lead_counts': lead_counts,
        'recent_leads': recent_leads,
        'active_tokens': active_tokens,
        'user_role': get_user_role(request.user),
        'granted': granted_id,
        'granted_amount': granted_amount,
    }
    return render(request, 'portal/super_admin_dashboard.html', context)


@login_required(login_url='/login/')
def grant_bonus_limit_view(request, tenant_id: _uuid.UUID):
    _guard_super_admin(request)

    tenant = get_object_or_404(Tenant, id=tenant_id)
    if request.method != 'POST':
        return redirect('portal:super_admin_dashboard')

    raw_amount = (request.POST.get('bonus_limit') or '').strip()
    note = (request.POST.get('note') or '').strip()[:300]
    try:
        amount = int(raw_amount)
        if amount < 0:
            raise ValueError
    except (TypeError, ValueError):
        amount = 0

    tenant.bonus_limit = amount
    tenant.bonus_limit_note = note
    tenant.bonus_limit_granted_at = timezone.now()
    tenant.bonus_limit_granted_by = request.user
    tenant.save(update_fields=[
        'bonus_limit', 'bonus_limit_note', 'bonus_limit_granted_at', 'bonus_limit_granted_by',
    ])

    # Update UsageQuota aktif (tambah poster_total, video_total, automation_total)
    quota = UsageQuota.objects.filter(tenant=tenant, is_current=True).first()
    if quota and amount > 0:
        quota.poster_total += amount
        quota.video_total += max(0, amount // 4)
        quota.automation_total += max(0, amount // 6)
        quota.save()

    return redirect(f'{_reverse_url("portal:super_admin_dashboard")}?granted={tenant.id}&amount={amount}')


@login_required(login_url='/login/')
def list_api_tokens_view(request):
    """GET — Daftar semua API Token (aktif & tidak) untuk semua role."""
    _guard_super_admin(request)
    tokens = list(
        ApiToken.objects.select_related('user', 'tenant').order_by('-created_at')[:200]
    )
    users = list(UserProfile.objects.select_related('user').order_by('user__username'))
    all_tenants = list(Tenant.objects.filter(is_active=True).order_by('company_name'))
    created = (request.GET.get('created') or '').strip()
    new_token = (request.GET.get('new_token') or '').strip()
    context = {
        'tokens': tokens,
        'users': users,
        'all_tenants': all_tenants,
        'created': created,
        'new_token': new_token,
        'user_role': get_user_role(request.user),
    }
    return render(request, 'portal/super_admin_tokens.html', context)


@login_required(login_url='/login/')
def create_api_token_view(request):
    """POST — Super Admin membuat API token untuk user/role tertentu."""
    _guard_super_admin(request)
    if request.method != 'POST':
        return redirect('portal:super_admin_tokens')

    username = (request.POST.get('username') or '').strip()
    target_user = get_object_or_404(DjangoUser, username=username)
    label = (request.POST.get('label') or '').strip()[:120] or f'Token {username}'
    scope = (request.POST.get('scope') or 'READ_WRITE').strip().upper()[:30]
    if scope not in dict(ApiToken.SCOPE_CHOICES):
        scope = 'READ_WRITE'
    raw_tenant_slug = (request.POST.get('tenant_slug') or '').strip()
    target_tenant = None
    if raw_tenant_slug:
        target_tenant = Tenant.objects.filter(slug=raw_tenant_slug, is_active=True).first()

    token = ApiToken.objects.create(
        user=target_user,
        tenant=target_tenant,
        label=label,
        scope=scope,
        created_by=request.user,
    )
    return redirect(
        f'{_reverse_url("portal:super_admin_tokens")}?created={token.id}&new_token={token.token}'
    )
