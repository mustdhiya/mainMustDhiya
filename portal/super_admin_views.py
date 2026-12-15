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
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from .models import (
    ApiToken,
    DivisionAssignment,
    RevenueConfig,
    SubscriptionPackage,
    Tenant,
    TenantBillingRecord,
    UsageQuota,
    UserProfile,
    WhatsAppChannelConfig,
    WhatsAppLead,
    normalize_wa_e164,
)
from .permissions import get_user_role, is_super_admin
from .seed_data_packages import seed_subscription_packages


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

    # Paket langganan + catatan billing & omzet per tenant
    seed_subscription_packages()
    packages = list(SubscriptionPackage.objects.all().order_by('sort_order', 'monthly_price'))
    billing_records = list(
        TenantBillingRecord.objects.select_related('tenant', 'tenant__package', 'created_by')
        .order_by('-updated_at', '-id')[:50]
    )
    total_monthly = sum(int(r.monthly_revenue or 0) for r in billing_records)
    total_setup = sum(int(r.setup_fee_paid or 0) for r in billing_records)
    billing_totals = {
        'total_monthly': total_monthly,
        'total_setup': total_setup,
        'total_combined': total_monthly + total_setup,
        'count': len(billing_records),
    }

    now_local = timezone.localtime(timezone.now())
    id_months = [
        'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
        'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember',
    ]
    default_billing_period = f'{id_months[now_local.month - 1]} {now_local.year}'

    context = {
        'tenants': tenants,
        'lead_counts': lead_counts,
        'recent_leads': recent_leads,
        'active_tokens': active_tokens,
        'packages': packages,
        'billing_records': billing_records,
        'billing_totals': billing_totals,
        'default_billing_period': default_billing_period,
        'user_role': get_user_role(request.user),
        'granted': granted_id,
        'granted_amount': granted_amount,
    }
    return render(request, 'portal/super_admin_dashboard.html', context)


@login_required(login_url='/login/')
@require_POST
def create_tenant_with_owner_view(request):
    """POST — Super Admin mendaftarkan Tenant baru sekaligus akun Owner + kuota + WA config."""
    _guard_super_admin(request)

    company_name = (request.POST.get('company_name') or '').strip()[:150]
    raw_slug = (request.POST.get('slug') or '').strip()
    slug = slugify(raw_slug or company_name)[:150]
    industry_type = (request.POST.get('industry_type') or 'Bisnis & Layanan').strip()[:100]
    wa_number = (request.POST.get('whatsapp_business_number') or '+62 811-555-0199').strip()[:30]
    package_code = (request.POST.get('package_code') or 'PILOT').strip().upper()
    spoc_name = (request.POST.get('spoc_name') or 'Fitri Nur Andriyani').strip()[:100]

    owner_username = (request.POST.get('owner_username') or '').strip()[:150]
    owner_email = (request.POST.get('owner_email') or '').strip()[:254]
    owner_full_name = (request.POST.get('owner_full_name') or '').strip()[:150]
    owner_password = (request.POST.get('owner_password') or '').strip()

    if not company_name or not slug or not owner_username or not owner_password:
        _flash.error(request, 'Nama Bisnis, Username Owner, dan Password Owner wajib diisi.')
        return redirect('portal:super_admin_dashboard')

    if Tenant.objects.filter(slug=slug).exists():
        _flash.error(request, f'Slug tenant "{slug}" sudah digunakan. Gunakan slug lain.')
        return redirect('portal:super_admin_dashboard')

    if DjangoUser.objects.filter(username=owner_username).exists():
        _flash.error(request, f'Username "{owner_username}" sudah terdaftar.')
        return redirect('portal:super_admin_dashboard')

    seed_subscription_packages()
    package = (
        SubscriptionPackage.objects.filter(code=package_code).first()
        or SubscriptionPackage.objects.order_by('sort_order').first()
    )
    if package is None:
        _flash.error(request, 'Paket langganan belum tersedia di database.')
        return redirect('portal:super_admin_dashboard')

    now_local = timezone.localtime(timezone.now())
    id_months = [
        'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
        'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember',
    ]
    period_label = f'{id_months[now_local.month - 1]} {now_local.year}'

    with transaction.atomic():
        tenant = Tenant.objects.create(
            company_name=company_name,
            slug=slug,
            industry_type=industry_type,
            whatsapp_business_number=wa_number,
            package=package,
            spoc_name=spoc_name,
        )
        UsageQuota.objects.create(
            tenant=tenant,
            period_month=period_label,
            is_current=True,
            poster_total=int(getattr(package, 'poster_quota', 20) or 20),
            poster_used=0,
            video_total=int(getattr(package, 'video_quota', 4) or 4),
            video_used=0,
            automation_total=int(getattr(package, 'automation_quota', 2) or 2),
            automation_used=0,
        )
        WhatsAppChannelConfig.objects.create(
            tenant=tenant,
            whatsapp_number=normalize_wa_e164(wa_number),
            wa_session_name=tenant.slug,
        )
        first_name, _, last_name = owner_full_name.partition(' ')
        owner_user = DjangoUser.objects.create_user(
            username=owner_username,
            email=owner_email or f'{owner_username}@{slug}.id',
            password=owner_password,
            first_name=first_name[:150],
            last_name=last_name[:150],
        )
        UserProfile.objects.update_or_create(
            user=owner_user,
            defaults={
                'role': 'OWNER',
                'job_title': 'Owner / Pimpinan',
                'tenant': tenant,
            },
        )

    _flash.success(
        request,
        f'Tenant "{tenant.company_name}" ({tenant.slug}) dan akun Owner "{owner_username}" berhasil dibuat.',
    )
    return redirect('portal:super_admin_dashboard')


@login_required(login_url='/login/')
@require_POST
def save_tenant_billing_view(request):
    """POST — Catat atau perbarui record tagihan/omzet retainer & setup fee per tenant."""
    _guard_super_admin(request)

    tenant_id = (request.POST.get('tenant_id') or '').strip()
    tenant = get_object_or_404(Tenant, id=tenant_id)
    billing_period = (request.POST.get('billing_period') or '').strip()[:30]
    notes = (request.POST.get('notes') or '').strip()[:300]

    def _to_nonneg_int(val):
        try:
            return max(0, int(str(val or '0').replace('.', '').replace(',', '').strip()))
        except (TypeError, ValueError):
            return 0

    monthly_revenue = _to_nonneg_int(request.POST.get('monthly_revenue'))
    setup_fee_paid = _to_nonneg_int(request.POST.get('setup_fee_paid'))

    if not billing_period:
        _flash.error(request, 'Periode billing wajib diisi (contoh: Desember 2026).')
        return redirect('portal:super_admin_dashboard')

    record, created = TenantBillingRecord.objects.update_or_create(
        tenant=tenant,
        billing_period=billing_period,
        defaults={
            'monthly_revenue': monthly_revenue,
            'setup_fee_paid': setup_fee_paid,
            'notes': notes,
            'created_by': request.user,
        },
    )
    verb = 'dicatat' if created else 'diperbarui'
    _flash.success(
        request,
        f'Billing {tenant.company_name} ({record.billing_period}) berhasil {verb}.',
    )
    return redirect('portal:super_admin_dashboard')


@login_required(login_url='/login/')
def print_billing_invoice_view(request, record_id: int):
    """GET — Halaman cetak / simpan PDF invoice resmi untuk catatan billing tenant."""
    _guard_super_admin(request)
    record = get_object_or_404(
        TenantBillingRecord.objects.select_related('tenant', 'tenant__package', 'created_by'),
        pk=record_id,
    )
    monthly = int(record.monthly_revenue or 0)
    if monthly == 0 and record.tenant.package:
        monthly = int(record.tenant.package.monthly_price or 0)
    setup_fee = int(record.setup_fee_paid or 0)
    total_amount = monthly + setup_fee
    invoice_number = f'INV-MDT-{record.created_at.strftime("%Y%m")}-{record.id:04d}'
    context = {
        'record': record,
        'monthly_amount': monthly,
        'setup_amount': setup_fee,
        'total_amount': total_amount,
        'invoice_number': invoice_number,
        'issued_at': timezone.localtime(timezone.now()),
    }
    return render(request, 'portal/billing_invoice_print.html', context)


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


@login_required(login_url='/login/')
@require_POST
def toggle_api_token_view(request, token_id: int):
    """POST — Revoke (nonaktifkan) atau aktifkan kembali API Token."""
    _guard_super_admin(request)
    token = get_object_or_404(ApiToken, pk=token_id)
    token.is_active = not token.is_active
    token.save(update_fields=['is_active'])
    state_label = 'diaktifkan kembali' if token.is_active else 'dinonaktifkan (revoked)'
    _flash.success(request, f'Token "{token.label}" berhasil {state_label}.')
    return redirect('portal:super_admin_tokens')
