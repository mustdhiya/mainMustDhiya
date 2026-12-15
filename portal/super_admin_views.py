"""
Super Admin Dashboard & API Token Manager
- /dashboard/super-admin/ — dashboard lintas tenant (semua prospek WA + kuota + bonus limit)
- /dashboard/super-admin/bonus/<uuid:tenant_id>/ — form grant bonus limit
- /dashboard/super-admin/tokens/ — daftar & buat API token untuk semua role
- /dashboard/super-admin/tokens/create/ — POST buat token
"""
import csv
import uuid as _uuid
from collections import Counter, defaultdict
from datetime import timedelta

from django.contrib import messages as _flash
from django.contrib.auth.models import User as DjangoUser
from django.http import HttpResponse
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
    AuditLeadRequest,
    DivisionAssignment,
    InstructionTicket,
    RevenueConfig,
    SubscriptionPackage,
    Tenant,
    TenantBillingRecord,
    UsageQuota,
    UserProfile,
    WhatsAppChannelConfig,
    WhatsAppLead,
    WhatsAppMessageLog,
    normalize_wa_e164,
)
from .permissions import get_user_role, is_super_admin
from .seed_data_packages import seed_subscription_packages


def _guard_super_admin(request):
    """Throw 403 jika bukan SUPER_ADMIN / superuser."""
    if not is_super_admin(request.user):
        raise PermissionDenied('Akses Super Admin ditolak (HTTP 403).')
    return True


def _build_super_admin_analytics(scope_tenants: list[Tenant], all_tenants: list[Tenant]) -> tuple[dict, dict, list[dict]]:
    """Menghitung KPI lintas-tenant/per-tenant dan payload visual Chart.js + performa tenant."""
    scope_ids = [t.id for t in scope_tenants]
    all_leads = (
        list(WhatsAppLead.objects.filter(tenant__id__in=scope_ids).order_by('-updated_at', '-id'))
        if scope_ids else []
    )
    total = len(all_leads)
    cnt_menjawab = sum(1 for l in all_leads if l.funnel_status == 'MENJAWAB')
    cnt_tertarik = sum(1 for l in all_leads if l.funnel_status == 'TERTARIK')
    cnt_sangat = sum(1 for l in all_leads if l.funnel_status == 'SANGAT_TERTARIK')
    cnt_closing = sum(1 for l in all_leads if l.funnel_status == 'CLOSING')
    cnt_perlu_up = sum(1 for l in all_leads if l.handoff_status == 'PERLU_DI_UP')
    cnt_resolved = sum(1 for l in all_leads if l.handoff_status == 'RESOLVED')
    cnt_ai_handled = sum(1 for l in all_leads if l.handoff_status == 'AI_HANDLED')
    cnt_admin_confirmed = sum(1 for l in all_leads if l.admin_chat_confirmed)
    cnt_bot_paused = sum(1 for l in all_leads if l.is_ai_paused)

    lead_counts = {
        'total': total,
        'menjawab': cnt_menjawab,
        'tertarik': cnt_tertarik,
        'sangat_tertarik': cnt_sangat,
        'closing': cnt_closing,
        'perlu_di_up': cnt_perlu_up,
        'admin_confirmed': cnt_admin_confirmed,
        'bot_paused': cnt_bot_paused,
    }

    frt_vals = [l.first_response_time_sec for l in all_leads if l.first_response_time_sec is not None]
    avg_frt_sec = round(sum(frt_vals) / len(frt_vals), 1) if frt_vals else 0.0
    if avg_frt_sec == 0:
        avg_frt_display = '-'
    elif avg_frt_sec < 60:
        avg_frt_display = f'{int(round(avg_frt_sec))} dtk'
    else:
        avg_frt_display = f'{avg_frt_sec / 60.0:.1f} mnt'
    sla_pct = round((sum(1 for v in frt_vals if v < 120) / len(frt_vals)) * 100, 1) if frt_vals else 0.0
    closing_rate_pct = round((cnt_closing / total) * 100, 1) if total > 0 else 0.0

    # 1. Tren 14 hari terakhir (prospek baru vs pesan masuk USER)
    now_local = timezone.localtime(timezone.now())
    today = now_local.date()
    days = [today - timedelta(days=offset) for offset in range(13, -1, -1)]
    day_index = {d: idx for idx, d in enumerate(days)}
    lead_daily = [0] * 14
    for l in all_leads:
        ld = (timezone.localtime(l.created_at) if timezone.is_aware(l.created_at) else l.created_at).date()
        if ld in day_index:
            lead_daily[day_index[ld]] += 1

    msg_daily = [0] * 14
    hour_buckets = [0] * 24
    night_messages = 0
    total_user_msgs = 0

    if scope_ids:
        user_logs = list(
            WhatsAppMessageLog.objects.filter(lead__tenant__id__in=scope_ids, sender='USER')
            .values_list('timestamp', flat=True)
        )
        for ts in user_logs:
            lt = timezone.localtime(ts) if timezone.is_aware(ts) else ts
            total_user_msgs += 1
            hour_buckets[lt.hour] += 1
            if lt.hour >= 18 or lt.hour < 6:
                night_messages += 1
            d = lt.date()
            if d in day_index:
                msg_daily[day_index[d]] += 1

    if total_user_msgs == 0 and all_leads:
        for l in all_leads:
            lt = timezone.localtime(l.created_at) if timezone.is_aware(l.created_at) else l.created_at
            total_user_msgs += 1
            hour_buckets[lt.hour] += 1
            if lt.hour >= 18 or lt.hour < 6:
                night_messages += 1

    night_share_pct = round((night_messages / total_user_msgs) * 100, 1) if total_user_msgs > 0 else 0.0
    peak_hr = max(range(24), key=lambda h: hour_buckets[h]) if any(hour_buckets) else 0
    peak_hour_label = f'{peak_hr:02d}:00'

    # 2. Source channel & handoff breakdown
    source_label_map = dict(WhatsAppLead.SOURCE_CHANNEL_CHOICES)
    src_counts = Counter(l.source_channel for l in all_leads)
    source_labels = [source_label_map.get(code, code.replace('_', ' ').title()) for code, _ in src_counts.most_common()]
    source_values = [cnt for _, cnt in src_counts.most_common()]
    if not source_labels:
        source_labels = ['Belum ada prospek']
        source_values = [0]

    # 3. Per-tenant summary table
    owner_counts = dict(
        UserProfile.objects.filter(role='OWNER', tenant__id__in=[t.id for t in all_tenants])
        .values('tenant_id')
        .annotate(c=Count('id'))
        .values_list('tenant_id', 'c')
    )
    active_ticket_counts = dict(
        InstructionTicket.objects.filter(tenant__id__in=[t.id for t in all_tenants])
        .exclude(status='DONE')
        .values('tenant_id')
        .annotate(c=Count('id'))
        .values_list('tenant_id', 'c')
    )
    lead_by_tenant: dict[_uuid.UUID, list[WhatsAppLead]] = defaultdict(list)
    for l in WhatsAppLead.objects.filter(tenant__id__in=[t.id for t in all_tenants]):
        lead_by_tenant[l.tenant_id].append(l)

    tenant_perf = []
    for t in all_tenants:
        t_leads = lead_by_tenant.get(t.id, [])
        t_quota = t.quotas.filter(is_current=True).first()
        poster_pct = (
            int(round((t_quota.poster_used / max(t_quota.poster_total, 1)) * 100))
            if t_quota else 0
        )
        tenant_perf.append({
            'id': str(t.id),
            'slug': t.slug,
            'company_name': t.company_name,
            'leads_total': len(t_leads),
            'closing_count': sum(1 for l in t_leads if l.funnel_status == 'CLOSING'),
            'perlu_di_up': sum(1 for l in t_leads if l.handoff_status == 'PERLU_DI_UP'),
            'owners_count': owner_counts.get(t.id, 0),
            'active_tickets': active_ticket_counts.get(t.id, 0),
            'poster_pct': min(poster_pct, 100),
        })

    analytics_payload = {
        'trend_14d': {
            'labels': [d.strftime('%d %b') for d in days],
            'leads': lead_daily,
            'messages': msg_daily,
        },
        'funnel': {
            'labels': ['Menjawab', 'Tertarik', 'Sangat Tertarik', 'Closing'],
            'counts': [cnt_menjawab, cnt_tertarik, cnt_sangat, cnt_closing],
            'cumulative': [
                total,
                cnt_tertarik + cnt_sangat + cnt_closing,
                cnt_sangat + cnt_closing,
                cnt_closing,
            ],
            'avg_frt_display': avg_frt_display,
            'sla_compliance_pct': sla_pct,
            'closing_rate_pct': closing_rate_pct,
            'admin_confirmed_count': cnt_admin_confirmed,
            'bot_paused_count': cnt_bot_paused,
        },
        'sources': {
            'labels': source_labels,
            'values': source_values,
        },
        'handoffs': {
            'labels': ['AI Handled', 'Perlu Di-Up', 'Resolved'],
            'values': [cnt_ai_handled, cnt_perlu_up, cnt_resolved],
        },
        'hourly': {
            'labels': [f'{h:02d}:00' for h in range(24)],
            'counts': hour_buckets,
            'night_share_pct': night_share_pct,
            'peak_hour_label': peak_hour_label,
            'total_user_msgs': total_user_msgs,
        },
    }
    return lead_counts, analytics_payload, tenant_perf


def _filter_recent_leads(scope_ids, selected_tenant, lead_status_filter, lead_search_q):
    if not scope_ids:
        return [], 'ALL'
    leads_qs = WhatsAppLead.objects.filter(
        Q(tenant__id__in=scope_ids) | (Q(tenant__isnull=True) if not selected_tenant else Q(pk__in=[]))
    ).select_related('tenant')
    normalized_filter = lead_status_filter
    if lead_status_filter == 'PERLU_DI_UP':
        leads_qs = leads_qs.filter(handoff_status='PERLU_DI_UP')
    elif lead_status_filter == 'ADMIN_CONFIRMED':
        leads_qs = leads_qs.filter(admin_chat_confirmed=True)
    elif lead_status_filter == 'BOT_PAUSED':
        leads_qs = leads_qs.filter(is_ai_paused=True)
    elif lead_status_filter in ('MENJAWAB', 'TERTARIK', 'SANGAT_TERTARIK', 'CLOSING'):
        leads_qs = leads_qs.filter(funnel_status=lead_status_filter)
    else:
        normalized_filter = 'ALL'

    if lead_search_q:
        leads_qs = leads_qs.filter(
            Q(display_name__icontains=lead_search_q)
            | Q(phone_number__icontains=lead_search_q)
            | Q(tenant__company_name__icontains=lead_search_q)
        )
    return list(leads_qs.order_by('-updated_at', '-id')[:100]), normalized_filter


@login_required(login_url='/login/')
def super_admin_dashboard_view(request):
    """
    Dashboard Super Admin: semua prospek lintas tenant + analisis visual +
    manajemen akun & owner bisnis + kuota + bonus limit + keuangan/divisi + billing/invoice.
    """
    _guard_super_admin(request)

    granted_id = (request.GET.get('granted') or '').strip()
    granted_amount = (request.GET.get('amount') or '').strip()
    selected_tenant_slug = (request.GET.get('tenant') or '').strip()
    lead_status_filter = (request.GET.get('lead_status') or 'ALL').strip().upper()
    lead_search_q = (request.GET.get('q') or '').strip()
    active_tab = (request.GET.get('tab') or 'analytics').strip().lower()
    if active_tab not in ('analytics', 'tenants', 'leads', 'finance'):
        active_tab = 'analytics'

    all_tenants_manage = list(
        Tenant.objects.all()
        .select_related('package')
        .prefetch_related('quotas', 'omnichannel_configs')
        .order_by('-is_active', 'company_name')
    )
    tenants = [t for t in all_tenants_manage if t.is_active]

    selected_tenant = None
    if selected_tenant_slug and selected_tenant_slug.lower() != 'all':
        selected_tenant = next((t for t in tenants if t.slug == selected_tenant_slug), None)
    scope_tenants = [selected_tenant] if selected_tenant else tenants
    scope_ids = [t.id for t in scope_tenants]

    lead_counts, analytics_payload, tenant_perf = _build_super_admin_analytics(scope_tenants, all_tenants_manage)
    perf_by_slug = {item['slug']: item for item in tenant_perf}
    for t in all_tenants_manage:
        t.sa_perf = perf_by_slug.get(t.slug, {})

    recent_leads, lead_status_filter = _filter_recent_leads(
        scope_ids, selected_tenant, lead_status_filter, lead_search_q,
    )

    # Semua akun & owner bisnis + lead masuk website (Free Audit / Paid Pilot)
    accounts = list(
        UserProfile.objects.select_related('user', 'tenant')
        .order_by('role', '-user__is_active', 'user__username')
    )
    website_leads_total = AuditLeadRequest.objects.count()
    website_leads = list(AuditLeadRequest.objects.order_by('-created_at', '-id')[:30])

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

    # Analitik Keuangan & Bagi Hasil (RevenueConfig)
    rev_cfg, _ = RevenueConfig.objects.get_or_create(
        pk=1, defaults={'platform_share_pct': 50, 'co_cost_pct': 25},
    )
    estimated_mrr = sum(int(t.package.monthly_price or 0) for t in tenants if t.package)
    basis_revenue = total_monthly if total_monthly > 0 else estimated_mrr
    revenue_basis_label = 'Omzet Tercatat' if total_monthly > 0 else 'Estimasi Retainer Aktif'
    cogs_amount = int(round(basis_revenue * (int(rev_cfg.co_cost_pct or 0) / 100.0)))
    net_profit = max(0, basis_revenue - cogs_amount)
    platform_amount = int(round(net_profit * (int(rev_cfg.platform_share_pct or 50) / 100.0)))
    owner_amount = max(0, net_profit - platform_amount)
    finance_summary = {
        'estimated_mrr': estimated_mrr,
        'actual_monthly_rev': total_monthly,
        'basis_revenue': basis_revenue,
        'revenue_basis_label': revenue_basis_label,
        'cogs_amount': cogs_amount,
        'net_profit': net_profit,
        'platform_amount': platform_amount,
        'owner_amount': owner_amount,
        'platform_share_pct': int(rev_cfg.platform_share_pct),
        'owner_share_pct': rev_cfg.owner_share_pct,
        'co_cost_pct': int(rev_cfg.co_cost_pct),
    }
    analytics_payload['finance'] = {
        'labels': ['COGS Produksi', 'Porsi Platform PT MDT', 'Porsi Owner / Partner'],
        'values': [cogs_amount, platform_amount, owner_amount],
    }

    # Tim & 5 Divisi Operasional (DivisionAssignment)
    division_assignments = list(
        DivisionAssignment.objects.select_related('user', 'user__profile')
        .order_by('-active', 'division', 'user__username')
    )
    div_active_counts = Counter(a.division for a in division_assignments if a.active)
    division_summary = [
        {
            'code': code,
            'label': label,
            'active_count': div_active_counts.get(code, 0),
        }
        for code, label in DivisionAssignment.DIVISION_CHOICES
    ]
    all_users = list(DjangoUser.objects.select_related('profile').order_by('username'))

    now_local = timezone.localtime(timezone.now())
    id_months = [
        'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
        'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember',
    ]
    default_billing_period = f'{id_months[now_local.month - 1]} {now_local.year}'
    new_account_creds = request.session.pop('sa_new_account_creds', None)

    context = {
        'tenants': tenants,
        'all_tenants_manage': all_tenants_manage,
        'selected_tenant': selected_tenant,
        'selected_tenant_slug': selected_tenant.slug if selected_tenant else 'all',
        'active_tab': active_tab,
        'lead_status_filter': lead_status_filter,
        'lead_search_q': lead_search_q,
        'lead_counts': lead_counts,
        'analytics_payload': analytics_payload,
        'recent_leads': recent_leads,
        'accounts': accounts,
        'all_users': all_users,
        'role_choices': UserProfile.ROLE_CHOICES,
        'website_leads': website_leads,
        'website_leads_total': website_leads_total,
        'active_tokens': active_tokens,
        'packages': packages,
        'billing_records': billing_records,
        'billing_totals': billing_totals,
        'rev_cfg': rev_cfg,
        'finance_summary': finance_summary,
        'division_assignments': division_assignments,
        'division_summary': division_summary,
        'division_choices': DivisionAssignment.DIVISION_CHOICES,
        'default_billing_period': default_billing_period,
        'new_account_creds': new_account_creds,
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

    request.session['sa_new_account_creds'] = {
        'username': owner_username,
        'password': owner_password,
        'role': 'OWNER',
        'tenant_name': tenant.company_name,
        'tenant_slug': tenant.slug,
        'action': 'Akun Owner & Bisnis Baru',
    }
    _flash.success(
        request,
        f'Tenant "{tenant.company_name}" ({tenant.slug}) dan akun Owner "{owner_username}" berhasil dibuat.',
    )
    return redirect('portal:super_admin_dashboard')


@login_required(login_url='/login/')
@require_POST
def create_account_view(request):
    """POST — Super Admin menambah akun baru (Owner bisnis yang sudah ada atau staf internal)."""
    _guard_super_admin(request)

    username = (request.POST.get('username') or '').strip()[:150]
    full_name = (request.POST.get('full_name') or '').strip()[:150]
    email = (request.POST.get('email') or '').strip()[:254]
    password = (request.POST.get('password') or '').strip()
    role = (request.POST.get('role') or 'OWNER').strip().upper()
    tenant_id = (request.POST.get('tenant_id') or '').strip()
    job_title = (request.POST.get('job_title') or '').strip()[:120]
    phone_whatsapp = (request.POST.get('phone_whatsapp') or '').strip()[:30]

    valid_roles = dict(UserProfile.ROLE_CHOICES)
    if role not in valid_roles:
        _flash.error(request, 'Role akun tidak valid.')
        return redirect('portal:super_admin_dashboard')

    if not username or len(password) < 6:
        _flash.error(request, 'Username wajib diisi dan password minimal 6 karakter.')
        return redirect('portal:super_admin_dashboard')

    if DjangoUser.objects.filter(username=username).exists():
        _flash.error(request, f'Username "{username}" sudah digunakan.')
        return redirect('portal:super_admin_dashboard')

    target_tenant = None
    if tenant_id:
        target_tenant = Tenant.objects.filter(id=tenant_id, is_active=True).first()
    if role == 'OWNER' and target_tenant is None:
        _flash.error(request, 'Akun Owner Bisnis wajib dihubungkan ke salah satu bisnis/tenant aktif.')
        return redirect('portal:super_admin_dashboard')

    first_name, _, last_name = full_name.partition(' ')
    is_staff = role in ('SPOC_ADMIN', 'CREATIVE_LEAD', 'TECH_LEAD', 'SUPER_ADMIN')
    is_superuser = role == 'SUPER_ADMIN'

    with transaction.atomic():
        new_user = DjangoUser.objects.create_user(
            username=username,
            email=email or f'{username}@mustdhiya.com',
            password=password,
            first_name=first_name[:150],
            last_name=last_name[:150],
            is_staff=is_staff,
            is_superuser=is_superuser,
        )
        UserProfile.objects.update_or_create(
            user=new_user,
            defaults={
                'role': role,
                'tenant': target_tenant,
                'job_title': job_title or valid_roles[role],
                'phone_whatsapp': normalize_wa_e164(phone_whatsapp) if phone_whatsapp else '',
            },
        )

    request.session['sa_new_account_creds'] = {
        'username': new_user.username,
        'password': password,
        'role': role,
        'tenant_name': target_tenant.company_name if target_tenant else 'PT MDT Internal (Lintas Tenant)',
        'tenant_slug': target_tenant.slug if target_tenant else '',
        'action': 'Akun Baru',
    }
    _flash.success(request, f'Akun "{new_user.username}" ({valid_roles[role]}) berhasil dibuat.')
    return redirect('portal:super_admin_dashboard')


@login_required(login_url='/login/')
@require_POST
def reset_account_password_view(request, user_id: int):
    """POST — Super Admin mereset kata sandi akun Owner / staf agar bisa langsung login kembali."""
    _guard_super_admin(request)
    target_user = get_object_or_404(DjangoUser, pk=user_id)
    new_password = (request.POST.get('new_password') or '').strip()
    if len(new_password) < 6:
        _flash.error(request, 'Password baru minimal 6 karakter.')
        return redirect('portal:super_admin_dashboard')

    target_user.set_password(new_password)
    target_user.save(update_fields=['password'])

    profile = getattr(target_user, 'profile', None)
    request.session['sa_new_account_creds'] = {
        'username': target_user.username,
        'password': new_password,
        'role': profile.role if profile else ('SUPER_ADMIN' if target_user.is_superuser else 'USER'),
        'tenant_name': profile.tenant.company_name if (profile and profile.tenant) else 'PT MDT Internal',
        'tenant_slug': profile.tenant.slug if (profile and profile.tenant) else '',
        'action': 'Reset Kata Sandi',
    }
    _flash.success(request, f'Kata sandi akun "{target_user.username}" berhasil diperbarui.')
    return redirect('portal:super_admin_dashboard')


@login_required(login_url='/login/')
@require_POST
def toggle_account_active_view(request, user_id: int):
    """POST — Super Admin mengaktifkan atau menonaktifkan akses login akun."""
    _guard_super_admin(request)
    target_user = get_object_or_404(DjangoUser, pk=user_id)
    if target_user.id == request.user.id:
        _flash.error(request, 'Tidak dapat menonaktifkan akun Super Admin yang sedang Anda gunakan.')
        return redirect('portal:super_admin_dashboard')

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=['is_active'])
    state_label = 'diaktifkan' if target_user.is_active else 'dinonaktifkan'
    _flash.success(request, f'Akses login akun "{target_user.username}" berhasil {state_label}.')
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


@login_required(login_url='/login/')
@require_POST
def update_tenant_view(request, tenant_id: _uuid.UUID):
    """POST — Super Admin memperbarui profil bisnis, paket langganan, atau status aktif tenant."""
    _guard_super_admin(request)
    tenant = get_object_or_404(Tenant, id=tenant_id)

    company_name = (request.POST.get('company_name') or '').strip()[:150]
    industry_type = (request.POST.get('industry_type') or '').strip()[:100]
    wa_number = (request.POST.get('whatsapp_business_number') or '').strip()[:30]
    spoc_name = (request.POST.get('spoc_name') or '').strip()[:100]
    package_code = (request.POST.get('package_code') or '').strip().upper()
    is_active_flag = str(request.POST.get('is_active') or '').strip().lower() in ('on', '1', 'true', 'yes')
    sync_quota_flag = str(request.POST.get('sync_quota') or '').strip().lower() in ('on', '1', 'true', 'yes')

    if company_name:
        tenant.company_name = company_name
    if industry_type:
        tenant.industry_type = industry_type
    if wa_number:
        tenant.whatsapp_business_number = wa_number
    if spoc_name:
        tenant.spoc_name = spoc_name
    tenant.is_active = is_active_flag

    new_package = SubscriptionPackage.objects.filter(code=package_code).first() if package_code else None
    if new_package is not None:
        tenant.package = new_package
    tenant.save()

    if sync_quota_flag and tenant.package is not None:
        quota = UsageQuota.objects.filter(tenant=tenant, is_current=True).first()
        if quota is not None:
            quota.poster_total = int(getattr(tenant.package, 'poster_quota', quota.poster_total) or quota.poster_total)
            quota.video_total = int(getattr(tenant.package, 'video_quota', quota.video_total) or quota.video_total)
            quota.automation_total = int(getattr(tenant.package, 'automation_quota', quota.automation_total) or quota.automation_total)
            quota.save(update_fields=['poster_total', 'video_total', 'automation_total'])

    _flash.success(request, f'Pengaturan bisnis "{tenant.company_name}" berhasil diperbarui.')
    return redirect(f'{_reverse_url("portal:super_admin_dashboard")}?tab=tenants')


@login_required(login_url='/login/')
@require_POST
def save_revenue_config_view(request):
    """POST — Super Admin menyimpan konfigurasi pembagian omzet & COGS (RevenueConfig)."""
    _guard_super_admin(request)

    def _clamp_pct(val, lo, hi, default):
        try:
            num = int(str(val or '').strip())
            return max(lo, min(hi, num))
        except (TypeError, ValueError):
            return default

    platform_pct = _clamp_pct(request.POST.get('platform_share_pct'), 0, 50, 50)
    cogs_pct = _clamp_pct(request.POST.get('co_cost_pct'), 0, 90, 25)
    notes = (request.POST.get('notes') or '').strip()[:300]

    cfg, _ = RevenueConfig.objects.get_or_create(pk=1)
    cfg.platform_share_pct = platform_pct
    cfg.co_cost_pct = cogs_pct
    cfg.notes = notes
    cfg.updated_by = request.user
    cfg.save()

    _flash.success(
        request,
        f'Konfigurasi keuangan diperbarui (Platform {cfg.platform_share_pct}% / Owner {cfg.owner_share_pct}% / COGS {cfg.co_cost_pct}%).',
    )
    return redirect(f'{_reverse_url("portal:super_admin_dashboard")}?tab=finance')


@login_required(login_url='/login/')
@require_POST
def assign_division_view(request):
    """POST — Menempatkan personel ke salah satu dari 5 divisi operasional MDT."""
    _guard_super_admin(request)
    user_id = (request.POST.get('user_id') or '').strip()
    division = (request.POST.get('division') or '').strip().upper()
    role_label = (request.POST.get('role_label') or '').strip()[:120]
    note = (request.POST.get('note') or '').strip()[:300]

    if division not in dict(DivisionAssignment.DIVISION_CHOICES):
        _flash.error(request, 'Pilihan divisi tidak valid.')
        return redirect(f'{_reverse_url("portal:super_admin_dashboard")}?tab=finance')

    target_user = get_object_or_404(DjangoUser, pk=user_id)
    DivisionAssignment.objects.update_or_create(
        user=target_user,
        division=division,
        defaults={
            'role_label': role_label,
            'note': note,
            'active': True,
        },
    )
    _flash.success(request, f'{target_user.username} ditugaskan ke divisi {dict(DivisionAssignment.DIVISION_CHOICES)[division]}.')
    return redirect(f'{_reverse_url("portal:super_admin_dashboard")}?tab=finance')


@login_required(login_url='/login/')
@require_POST
def toggle_division_assignment_view(request, assignment_id: int):
    """POST — Mengaktifkan atau menonaktifkan penugasan personel di divisi."""
    _guard_super_admin(request)
    assignment = get_object_or_404(DivisionAssignment, pk=assignment_id)
    assignment.active = not assignment.active
    assignment.save(update_fields=['active'])
    state_label = 'diaktifkan' if assignment.active else 'dinonaktifkan'
    _flash.success(request, f'Penugasan {assignment.user.username} ({assignment.get_division_display()}) {state_label}.')
    return redirect(f'{_reverse_url("portal:super_admin_dashboard")}?tab=finance')


@login_required(login_url='/login/')
def export_super_admin_leads_csv_view(request):
    """GET — Ekspor prospek WA lintas tenant ke file CSV sesuai filter aktif."""
    _guard_super_admin(request)
    selected_tenant_slug = (request.GET.get('tenant') or '').strip()
    lead_status_filter = (request.GET.get('lead_status') or 'ALL').strip().upper()
    lead_search_q = (request.GET.get('q') or '').strip()

    tenants = list(Tenant.objects.filter(is_active=True).order_by('company_name'))
    selected_tenant = None
    if selected_tenant_slug and selected_tenant_slug.lower() != 'all':
        selected_tenant = next((t for t in tenants if t.slug == selected_tenant_slug), None)
    scope_tenants = [selected_tenant] if selected_tenant else tenants
    scope_ids = [t.id for t in scope_tenants]

    leads, _ = _filter_recent_leads(scope_ids, selected_tenant, lead_status_filter, lead_search_q)

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="prospek_mustdhiya_lintas_tenant.csv"'
    response.write('\ufeff')
    writer = csv.writer(response)
    writer.writerow([
        'Tenant', 'Slug', 'Nama', 'Nomor WA', 'Channel', 'Status Funnel',
        'Handoff', 'Confidence', 'FRT (detik)', 'Minta Admin', 'Bot Dijeda', 'Updated',
    ])
    for lead in leads:
        writer.writerow([
            lead.tenant.company_name if lead.tenant else '-',
            lead.tenant.slug if lead.tenant else '-',
            lead.display_name or '-',
            lead.phone_number,
            lead.source_channel_display,
            lead.get_funnel_status_display(),
            lead.get_handoff_status_display(),
            f'{lead.confidence_score:.2f}',
            lead.first_response_time_sec if lead.first_response_time_sec is not None else '-',
            'Ya' if lead.admin_chat_confirmed else 'Tidak',
            'Ya' if lead.is_ai_paused else 'Tidak',
            timezone.localtime(lead.updated_at).strftime('%Y-%m-%d %H:%M'),
        ])
    return response
