"""
Super Admin Executive Operating System Views & APIs:
- /dashboard/super-admin/ — konsol 6-tab (Analitik, Bisnis & Akun, CRM Prospek, Operasional, Keuangan & Divisi, Sistem & Audit Log)
- /dashboard/super-admin/executive-report/print/ — cetak laporan eksekutif lintas tenant PDF
- CRUD Bisnis/Tenant, Akun Owner/Staf, Rollover Kuota Bulanan, Tiket & Laporan Klien, Harga Paket,
  RevenueConfig, Billing & Cetak Invoice, 5 Divisi, Kontrol AI CS, API Token, & SuperAdminAuditLog.
"""

from __future__ import annotations

import csv
import uuid as _uuid
from collections import Counter

from django.contrib import messages as _flash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User as DjangoUser
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse as _reverse_url
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from .models import (
    ApiToken,
    AuditLeadRequest,
    DivisionAssignment,
    InstructionTicket,
    KnowledgeBaseEmbedding,
    ReportDocument,
    RevenueConfig,
    SubscriptionPackage,
    SuperAdminAuditLog,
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
from .services.mustdhiya_proof_catalog import get_historical_finance_ledger
from .services.super_admin_analytics import (
    build_command_palette_items,
    build_super_admin_analytics,
    get_system_health_snapshot,
)

ID_MONTHS = [
    'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
    'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember',
]


def _guard_super_admin(request):
    """Throw 403 jika bukan SUPER_ADMIN / superuser."""
    if not is_super_admin(request.user):
        raise PermissionDenied('Akses Super Admin ditolak (HTTP 403).')
    return True


def _client_ip(request) -> str:
    xff = (request.META.get('HTTP_X_FORWARDED_FOR') or '').split(',')[0].strip()
    return (xff or request.META.get('REMOTE_ADDR') or '')[:64]


def _log_audit(request, action: str, target_type: str, target_label: str, detail: str = '') -> None:
    try:
        SuperAdminAuditLog.objects.create(
            actor=request.user if getattr(request, 'user', None) and request.user.is_authenticated else None,
            action=action[:60],
            target_type=target_type[:40],
            target_label=target_label[:180],
            detail=detail[:400],
            ip_address=_client_ip(request),
        )
    except Exception:
        pass


def _sa_redirect(tab: str = '', extra: str = '') -> str:
    base = _reverse_url('portal:super_admin_dashboard')
    parts = []
    if tab:
        parts.append(f'tab={tab}')
    if extra:
        parts.append(extra.lstrip('&?'))
    return f'{base}?{"&".join(parts)}' if parts else base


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


def _parse_range_days(raw_range: str) -> int:
    val = (raw_range or '14').strip().lower()
    if val == 'all' or val == '0':
        return 0
    try:
        num = int(val)
        return num if num in (7, 14, 30, 90) else 14
    except (TypeError, ValueError):
        return 14


def _build_finance_summary(tenants: list[Tenant], total_monthly: int) -> tuple[RevenueConfig, dict]:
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
    return rev_cfg, finance_summary


def _build_combined_revenue_summary(historical_finance: dict, billing_totals: dict) -> dict:
    totals = historical_finance['totals']
    verified_cash = int(totals['verified_project_cash_in'])
    verified_infra = int(totals['verified_infra_outlay'])
    portal_total = int(billing_totals['total_combined'])
    return {
        'verified_project_cash_in': verified_cash,
        'verified_infra_outlay': verified_infra,
        'verified_gross_flow': int(totals['verified_gross_flow']),
        'portal_billing_total': portal_total,
        'all_time_cash_in': verified_cash + portal_total,
    }


@login_required(login_url='/login/')
def super_admin_dashboard_view(request):
    """Dashboard Super Admin 6-Tab Executive Operating System."""
    _guard_super_admin(request)

    granted_id = (request.GET.get('granted') or '').strip()
    granted_amount = (request.GET.get('amount') or '').strip()
    selected_tenant_slug = (request.GET.get('tenant') or '').strip()
    lead_status_filter = (request.GET.get('lead_status') or 'ALL').strip().upper()
    lead_search_q = (request.GET.get('q') or '').strip()
    range_days = _parse_range_days(request.GET.get('range', '14'))
    ticket_status_filter = (request.GET.get('ticket_status') or 'ALL').strip().upper()
    ticket_division_filter = (request.GET.get('ticket_division') or 'ALL').strip().upper()
    refresh_health = (request.GET.get('refresh_health') or '').strip() == '1'
    raw_fin_year = (request.GET.get('finance_year') or 'all').strip().lower()
    finance_year_filter = raw_fin_year if raw_fin_year in ('all', '2025', '2026') else 'all'

    active_tab = (request.GET.get('tab') or 'analytics').strip().lower()
    if active_tab not in ('analytics', 'tenants', 'leads', 'ops', 'finance', 'system'):
        active_tab = 'analytics'

    all_tenants_manage = list(
        Tenant.objects.all()
        .select_related('package')
        .prefetch_related('quotas', 'omnichannel_configs', 'wa_channel_config')
        .order_by('-is_active', 'company_name')
    )
    tenants = [t for t in all_tenants_manage if t.is_active]

    selected_tenant = None
    if selected_tenant_slug and selected_tenant_slug.lower() != 'all':
        selected_tenant = next((t for t in tenants if t.slug == selected_tenant_slug), None)
    scope_tenants = [selected_tenant] if selected_tenant else tenants
    scope_ids = [t.id for t in scope_tenants]

    lead_counts, analytics_payload, tenant_perf = build_super_admin_analytics(
        scope_tenants, all_tenants_manage, range_days=range_days,
    )
    perf_by_slug = {item['slug']: item for item in tenant_perf}
    for t in all_tenants_manage:
        t.sa_perf = perf_by_slug.get(t.slug, {})

    recent_leads, lead_status_filter = _filter_recent_leads(
        scope_ids, selected_tenant, lead_status_filter, lead_search_q,
    )

    accounts = list(
        UserProfile.objects.select_related('user', 'tenant')
        .order_by('role', '-user__is_active', 'user__username')
    )
    website_leads_total = AuditLeadRequest.objects.count()
    website_leads = list(AuditLeadRequest.objects.order_by('-created_at', '-id')[:40])
    active_tokens = list(ApiToken.objects.filter(is_active=True).select_related('user', 'tenant')[:50])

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

    rev_cfg, finance_summary = _build_finance_summary(tenants, total_monthly)
    historical_finance = get_historical_finance_ledger(year_filter=finance_year_filter)
    combined_revenue_summary = _build_combined_revenue_summary(historical_finance, billing_totals)
    analytics_payload['finance'] = {
        'labels': ['COGS Produksi', 'Porsi Platform PT MDT', 'Porsi Owner / Partner'],
        'values': [
            finance_summary['cogs_amount'],
            finance_summary['platform_amount'],
            finance_summary['owner_amount'],
        ],
    }

    # Operasional & SLA Produksi (Tab 4: Tiket, Heatmap Kuota, & Laporan)
    tickets_qs = InstructionTicket.objects.select_related('tenant', 'created_by')
    if selected_tenant:
        tickets_qs = tickets_qs.filter(tenant=selected_tenant)
    active_tickets_count = tickets_qs.exclude(status='DONE').count()
    change_order_count = tickets_qs.filter(is_change_order=True).count()
    if ticket_status_filter in dict(InstructionTicket.STATUS_CHOICES):
        tickets_qs = tickets_qs.filter(status=ticket_status_filter)
    else:
        ticket_status_filter = 'ALL'
    if ticket_division_filter in dict(InstructionTicket.DIVISION_CHOICES):
        tickets_qs = tickets_qs.filter(division=ticket_division_filter)
    else:
        ticket_division_filter = 'ALL'
    recent_tickets = list(tickets_qs.order_by('-created_at', '-id')[:60])

    quota_heatmap = []
    for t in tenants:
        q = t.quotas.filter(is_current=True).first()
        p_pct = int(round((q.poster_used / max(q.poster_total, 1)) * 100)) if q else 0
        v_pct = int(round((q.video_used / max(q.video_total, 1)) * 100)) if q else 0
        a_pct = int(round((q.automation_used / max(q.automation_total, 1)) * 100)) if q else 0
        quota_heatmap.append({
            'tenant': t,
            'quota': q,
            'poster_pct': min(p_pct, 100),
            'video_pct': min(v_pct, 100),
            'automation_pct': min(a_pct, 100),
            'max_pct': max(p_pct, v_pct, a_pct),
        })

    recent_reports = list(ReportDocument.objects.select_related('tenant').order_by('-published_at', '-id')[:25])

    # Tim & 5 Divisi Operasional (Tab 5)
    division_assignments = list(
        DivisionAssignment.objects.select_related('user', 'user__profile')
        .order_by('-active', 'division', 'user__username')
    )
    div_active_counts = Counter(a.division for a in division_assignments if a.active)
    div_ticket_counts = dict(
        InstructionTicket.objects.exclude(status='DONE')
        .values('division')
        .annotate(c=Count('id'))
        .values_list('division', 'c')
    )
    division_summary = [
        {
            'code': code,
            'label': label,
            'active_count': div_active_counts.get(code, 0),
            'open_tickets': div_ticket_counts.get(code, 0),
        }
        for code, label in DivisionAssignment.DIVISION_CHOICES
    ]
    all_users = list(DjangoUser.objects.select_related('profile').order_by('username'))

    # Sistem, Kontrol AI & Audit Log (Tab 6)
    system_health = get_system_health_snapshot(tenants, force_refresh=refresh_health)
    kb_counts = dict(
        KnowledgeBaseEmbedding.objects.values('tenant_id')
        .annotate(c=Count('id'))
        .values_list('tenant_id', 'c')
    )
    wa_lead_counts = dict(
        WhatsAppLead.objects.values('tenant_id')
        .annotate(c=Count('id'))
        .values_list('tenant_id', 'c')
    )
    channel_rows = []
    for t in tenants:
        try:
            wa_cfg = t.wa_channel_config
        except WhatsAppChannelConfig.DoesNotExist:
            wa_cfg = None
        channel_rows.append({
            'tenant': t,
            'wa_cfg': wa_cfg,
            'is_ai_active': bool(wa_cfg.is_ai_active) if wa_cfg else False,
            'wa_number': wa_cfg.whatsapp_number if wa_cfg else t.whatsapp_business_number,
            'session_name': (wa_cfg.wa_session_name if wa_cfg and wa_cfg.wa_session_name else t.slug),
            'chatflow_id': (wa_cfg.flowise_chatflow_id if wa_cfg else ''),
            'kb_count': kb_counts.get(t.id, 0),
            'leads_count': wa_lead_counts.get(t.id, 0),
        })
    audit_logs = list(SuperAdminAuditLog.objects.select_related('actor').order_by('-created_at', '-id')[:50])
    command_palette_items = build_command_palette_items(all_tenants_manage, accounts, recent_leads, recent_tickets)

    now_local = timezone.localtime(timezone.now())
    default_billing_period = f'{ID_MONTHS[now_local.month - 1]} {now_local.year}'
    next_month_idx = now_local.month % 12
    next_month_year = now_local.year + (1 if now_local.month == 12 else 0)
    next_period_label = f'{ID_MONTHS[next_month_idx]} {next_month_year}'
    new_account_creds = request.session.pop('sa_new_account_creds', None)

    context = {
        'tenants': tenants,
        'all_tenants_manage': all_tenants_manage,
        'selected_tenant': selected_tenant,
        'selected_tenant_slug': selected_tenant.slug if selected_tenant else 'all',
        'active_tab': active_tab,
        'range_days': range_days,
        'range_param': 'all' if range_days == 0 else str(range_days),
        'lead_status_filter': lead_status_filter,
        'lead_search_q': lead_search_q,
        'ticket_status_filter': ticket_status_filter,
        'ticket_division_filter': ticket_division_filter,
        'lead_counts': lead_counts,
        'analytics_payload': analytics_payload,
        'recent_leads': recent_leads,
        'accounts': accounts,
        'all_users': all_users,
        'role_choices': UserProfile.ROLE_CHOICES,
        'website_leads': website_leads,
        'website_leads_total': website_leads_total,
        'website_followup_choices': AuditLeadRequest.FOLLOWUP_STATUS_CHOICES,
        'recent_tickets': recent_tickets,
        'ticket_status_choices': InstructionTicket.STATUS_CHOICES,
        'ticket_division_choices': InstructionTicket.DIVISION_CHOICES,
        'active_tickets_count': active_tickets_count,
        'change_order_count': change_order_count,
        'quota_heatmap': quota_heatmap,
        'recent_reports': recent_reports,
        'report_type_choices': ReportDocument.REPORT_TYPE_CHOICES,
        'active_tokens': active_tokens,
        'packages': packages,
        'billing_records': billing_records,
        'billing_totals': billing_totals,
        'rev_cfg': rev_cfg,
        'finance_summary': finance_summary,
        'historical_finance': historical_finance,
        'finance_year_filter': finance_year_filter,
        'combined_revenue_summary': combined_revenue_summary,
        'division_assignments': division_assignments,
        'division_summary': division_summary,
        'division_choices': DivisionAssignment.DIVISION_CHOICES,
        'system_health': system_health,
        'channel_rows': channel_rows,
        'audit_logs': audit_logs,
        'command_palette_items': command_palette_items,
        'default_billing_period': default_billing_period,
        'next_period_label': next_period_label,
        'new_account_creds': new_account_creds,
        'user_role': get_user_role(request.user),
        'granted': granted_id,
        'granted_amount': granted_amount,
    }
    return render(request, 'portal/super_admin_dashboard.html', context)


@login_required(login_url='/login/')
def executive_report_print_view(request):
    """GET — Laporan Eksekutif Lintas Tenant siap cetak PDF (BRIDA / Investor Ready)."""
    _guard_super_admin(request)
    tenants = list(
        Tenant.objects.filter(is_active=True)
        .select_related('package')
        .prefetch_related('quotas')
        .order_by('company_name')
    )
    range_days = _parse_range_days(request.GET.get('range', '30'))
    lead_counts, analytics_payload, tenant_perf = build_super_admin_analytics(
        tenants, tenants, range_days=range_days,
    )
    billing_records = list(TenantBillingRecord.objects.select_related('tenant').order_by('-updated_at', '-id')[:50])
    total_monthly = sum(int(r.monthly_revenue or 0) for r in billing_records)
    total_setup = sum(int(r.setup_fee_paid or 0) for r in billing_records)
    billing_totals = {
        'total_monthly': total_monthly,
        'total_setup': total_setup,
        'total_combined': total_monthly + total_setup,
        'count': len(billing_records),
    }
    rev_cfg, finance_summary = _build_finance_summary(tenants, total_monthly)
    historical_finance = get_historical_finance_ledger('all')
    combined_revenue_summary = _build_combined_revenue_summary(historical_finance, billing_totals)

    context = {
        'generated_at': timezone.localtime(timezone.now()),
        'tenants': tenants,
        'tenant_perf': tenant_perf,
        'lead_counts': lead_counts,
        'analytics_payload': analytics_payload,
        'rev_cfg': rev_cfg,
        'finance_summary': finance_summary,
        'total_setup_recorded': total_setup,
        'historical_finance': historical_finance,
        'combined_revenue_summary': combined_revenue_summary,
        'website_leads_total': AuditLeadRequest.objects.count(),
        'active_tickets_total': InstructionTicket.objects.exclude(status='DONE').count(),
    }
    return render(request, 'portal/super_admin_executive_report.html', context)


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
        return redirect(_sa_redirect('tenants'))

    if Tenant.objects.filter(slug=slug).exists():
        _flash.error(request, f'Slug tenant "{slug}" sudah digunakan. Gunakan slug lain.')
        return redirect(_sa_redirect('tenants'))

    if DjangoUser.objects.filter(username=owner_username).exists():
        _flash.error(request, f'Username "{owner_username}" sudah terdaftar.')
        return redirect(_sa_redirect('tenants'))

    seed_subscription_packages()
    package = (
        SubscriptionPackage.objects.filter(code=package_code).first()
        or SubscriptionPackage.objects.order_by('sort_order').first()
    )
    if package is None:
        _flash.error(request, 'Paket langganan belum tersedia di database.')
        return redirect(_sa_redirect('tenants'))

    now_local = timezone.localtime(timezone.now())
    period_label = f'{ID_MONTHS[now_local.month - 1]} {now_local.year}'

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

    _log_audit(
        request, 'CREATE_TENANT', 'Tenant', f'{tenant.company_name} ({tenant.slug})',
        f'Paket {package.code}, Owner {owner_username}',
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
    return redirect(_sa_redirect('tenants'))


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
        return redirect(_sa_redirect('tenants'))

    if not username or len(password) < 6:
        _flash.error(request, 'Username wajib diisi dan password minimal 6 karakter.')
        return redirect(_sa_redirect('tenants'))

    if DjangoUser.objects.filter(username=username).exists():
        _flash.error(request, f'Username "{username}" sudah digunakan.')
        return redirect(_sa_redirect('tenants'))

    target_tenant = Tenant.objects.filter(id=tenant_id, is_active=True).first() if tenant_id else None
    if role == 'OWNER' and target_tenant is None:
        _flash.error(request, 'Akun Owner Bisnis wajib dihubungkan ke salah satu bisnis/tenant aktif.')
        return redirect(_sa_redirect('tenants'))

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

    _log_audit(
        request, 'CREATE_ACCOUNT', 'User', new_user.username,
        f'Role {role}, Tenant {target_tenant.slug if target_tenant else "internal"}',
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
    return redirect(_sa_redirect('tenants'))


@login_required(login_url='/login/')
@require_POST
def update_account_view(request, user_id: int):
    """POST — Edit profil, role, tenant terhubung, email & WA akun Owner/Staf."""
    _guard_super_admin(request)
    target_user = get_object_or_404(DjangoUser, pk=user_id)
    profile, _ = UserProfile.objects.get_or_create(user=target_user, defaults={'role': 'OWNER'})

    full_name = (request.POST.get('full_name') or '').strip()[:150]
    email = (request.POST.get('email') or '').strip()[:254]
    role = (request.POST.get('role') or profile.role).strip().upper()
    tenant_id = (request.POST.get('tenant_id') or '').strip()
    job_title = (request.POST.get('job_title') or '').strip()[:120]
    phone_whatsapp = (request.POST.get('phone_whatsapp') or '').strip()[:30]

    valid_roles = dict(UserProfile.ROLE_CHOICES)
    if role not in valid_roles:
        _flash.error(request, 'Role akun tidak valid.')
        return redirect(_sa_redirect('tenants'))

    if target_user.id == request.user.id and role != 'SUPER_ADMIN':
        _flash.error(request, 'Tidak dapat menurunkan role akun Super Admin yang sedang aktif digunakan.')
        return redirect(_sa_redirect('tenants'))

    target_tenant = Tenant.objects.filter(id=tenant_id).first() if tenant_id else None
    if role == 'OWNER' and target_tenant is None:
        _flash.error(request, 'Akun Owner wajib terhubung ke salah satu tenant.')
        return redirect(_sa_redirect('tenants'))

    first_name, _, last_name = full_name.partition(' ')
    target_user.first_name = first_name[:150]
    target_user.last_name = last_name[:150]
    if email:
        target_user.email = email
    target_user.is_staff = role in ('SPOC_ADMIN', 'CREATIVE_LEAD', 'TECH_LEAD', 'SUPER_ADMIN')
    target_user.is_superuser = role == 'SUPER_ADMIN'
    target_user.save()

    profile.role = role
    profile.tenant = target_tenant
    if job_title:
        profile.job_title = job_title
    profile.phone_whatsapp = normalize_wa_e164(phone_whatsapp) if phone_whatsapp else ''
    profile.save()

    _log_audit(
        request, 'UPDATE_ACCOUNT', 'User', target_user.username,
        f'Role {role}, Tenant {target_tenant.slug if target_tenant else "internal"}',
    )
    _flash.success(request, f'Profil akun "{target_user.username}" berhasil diperbarui.')
    return redirect(_sa_redirect('tenants'))


@login_required(login_url='/login/')
@require_POST
def reset_account_password_view(request, user_id: int):
    """POST — Super Admin mereset kata sandi akun Owner / staf."""
    _guard_super_admin(request)
    target_user = get_object_or_404(DjangoUser, pk=user_id)
    new_password = (request.POST.get('new_password') or '').strip()
    if len(new_password) < 6:
        _flash.error(request, 'Password baru minimal 6 karakter.')
        return redirect(_sa_redirect('tenants'))

    target_user.set_password(new_password)
    target_user.save(update_fields=['password'])

    profile = getattr(target_user, 'profile', None)
    _log_audit(request, 'RESET_PASSWORD', 'User', target_user.username, 'Reset password oleh Super Admin')
    request.session['sa_new_account_creds'] = {
        'username': target_user.username,
        'password': new_password,
        'role': profile.role if profile else ('SUPER_ADMIN' if target_user.is_superuser else 'USER'),
        'tenant_name': profile.tenant.company_name if (profile and profile.tenant) else 'PT MDT Internal',
        'tenant_slug': profile.tenant.slug if (profile and profile.tenant) else '',
        'action': 'Reset Kata Sandi',
    }
    _flash.success(request, f'Kata sandi akun "{target_user.username}" berhasil diperbarui.')
    return redirect(_sa_redirect('tenants'))


@login_required(login_url='/login/')
@require_POST
def toggle_account_active_view(request, user_id: int):
    """POST — Super Admin mengaktifkan atau menonaktifkan akses login akun."""
    _guard_super_admin(request)
    target_user = get_object_or_404(DjangoUser, pk=user_id)
    if target_user.id == request.user.id:
        _flash.error(request, 'Tidak dapat menonaktifkan akun Super Admin yang sedang Anda gunakan.')
        return redirect(_sa_redirect('tenants'))

    target_user.is_active = not target_user.is_active
    target_user.save(update_fields=['is_active'])
    state_label = 'diaktifkan' if target_user.is_active else 'dinonaktifkan'
    _log_audit(request, 'TOGGLE_ACCOUNT', 'User', target_user.username, f'Status login {state_label}')
    _flash.success(request, f'Akses login akun "{target_user.username}" berhasil {state_label}.')
    return redirect(_sa_redirect('tenants'))


@login_required(login_url='/login/')
@require_POST
def rollover_monthly_quotas_view(request):
    """POST — Rollover kuota bulanan baru untuk 1 tenant atau seluruh tenant aktif."""
    _guard_super_admin(request)
    target_scope = (request.POST.get('target_scope') or 'all').strip()
    period_month = (request.POST.get('period_month') or '').strip()[:30]
    if not period_month:
        _flash.error(request, 'Nama periode bulan wajib diisi (contoh: Januari 2027).')
        return redirect(_sa_redirect('tenants'))

    if target_scope == 'all':
        target_tenants = list(Tenant.objects.filter(is_active=True).select_related('package'))
    else:
        target_tenants = list(Tenant.objects.filter(id=target_scope, is_active=True).select_related('package'))
    if not target_tenants:
        _flash.error(request, 'Tenant target untuk rollover tidak ditemukan.')
        return redirect(_sa_redirect('tenants'))

    created_count = 0
    with transaction.atomic():
        for t in target_tenants:
            UsageQuota.objects.filter(tenant=t, is_current=True).update(is_current=False)
            pkg = t.package
            UsageQuota.objects.create(
                tenant=t,
                period_month=period_month,
                is_current=True,
                poster_total=int(getattr(pkg, 'poster_quota', 20) or 20),
                poster_used=0,
                video_total=int(getattr(pkg, 'video_quota', 4) or 4),
                video_used=0,
                automation_total=int(getattr(pkg, 'automation_quota', 2) or 2),
                automation_used=0,
            )
            created_count += 1

    _log_audit(
        request, 'ROLLOVER_QUOTA', 'UsageQuota', period_month,
        f'Scope={target_scope}, Total={created_count} tenant',
    )
    _flash.success(request, f'Kuota periode "{period_month}" berhasil dibuat untuk {created_count} tenant aktif.')
    return redirect(_sa_redirect('tenants'))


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

    _log_audit(
        request, 'UPDATE_TENANT', 'Tenant', f'{tenant.company_name} ({tenant.slug})',
        f'Paket={tenant.package.code if tenant.package else "-"}, Active={tenant.is_active}',
    )
    _flash.success(request, f'Pengaturan bisnis "{tenant.company_name}" berhasil diperbarui.')
    return redirect(_sa_redirect('tenants'))


@login_required(login_url='/login/')
@require_POST
def update_website_lead_status_view(request, lead_id: int):
    """POST — Perbarui status pipeline follow-up Lead Masuk Website (AuditLeadRequest)."""
    _guard_super_admin(request)
    wl = get_object_or_404(AuditLeadRequest, pk=lead_id)
    status_code = (request.POST.get('followup_status') or 'NEW').strip().upper()
    notes = (request.POST.get('followup_notes') or '').strip()[:300]
    if status_code not in dict(AuditLeadRequest.FOLLOWUP_STATUS_CHOICES):
        _flash.error(request, 'Status tindak lanjut tidak valid.')
        return redirect(_sa_redirect('leads'))
    wl.followup_status = status_code
    if notes:
        wl.followup_notes = notes
    wl.save(update_fields=['followup_status', 'followup_notes'])
    _log_audit(request, 'UPDATE_WEB_LEAD', 'AuditLeadRequest', f'{wl.business_name} (#{wl.id})', f'Status={status_code}')
    _flash.success(request, f'Status follow-up "{wl.business_name}" diubah ke {wl.get_followup_status_display()}.')
    return redirect(_sa_redirect('leads'))


@login_required(login_url='/login/')
@require_POST
def update_ticket_status_super_admin_view(request, ticket_id: int):
    """POST — Super Admin memajukan/mengubah status tiket operasional lintas tenant."""
    _guard_super_admin(request)
    ticket = get_object_or_404(InstructionTicket, pk=ticket_id)
    new_status = (request.POST.get('status') or '').strip().upper()
    if new_status not in dict(InstructionTicket.STATUS_CHOICES):
        _flash.error(request, 'Status tiket tidak valid.')
        return redirect(_sa_redirect('ops'))
    ticket.status = new_status
    if new_status == 'DONE' and not ticket.completed_at:
        ticket.completed_at = timezone.now()
    ticket.save()
    _log_audit(request, 'UPDATE_TICKET', 'InstructionTicket', ticket.ticket_number, f'Status={new_status}')
    _flash.success(request, f'Tiket [{ticket.ticket_number}] diperbarui ke {ticket.get_status_display()}.')
    return redirect(_sa_redirect('ops'))


@login_required(login_url='/login/')
@require_POST
def publish_report_document_view(request):
    """POST — Terbitkan ReportDocument baru langsung ke Client Portal tenant."""
    _guard_super_admin(request)
    tenant_id = (request.POST.get('tenant_id') or '').strip()
    tenant = get_object_or_404(Tenant, id=tenant_id)
    report_type = (request.POST.get('report_type') or 'MONTHLY').strip().upper()
    if report_type not in dict(ReportDocument.REPORT_TYPE_CHOICES):
        report_type = 'MONTHLY'
    title = (request.POST.get('title') or '').strip()[:200]
    period_label = (request.POST.get('period_label') or '').strip()[:80]
    document_number = (request.POST.get('document_number') or '').strip()[:60]
    executive_summary = (request.POST.get('executive_summary') or '').strip()
    next_month_strategy = (request.POST.get('next_month_strategy') or '').strip()

    if not title or not period_label:
        _flash.error(request, 'Judul laporan dan periode wajib diisi.')
        return redirect(_sa_redirect('ops'))

    def _to_pos_int(key: str, default: int = 0) -> int:
        try:
            return max(0, int(request.POST.get(key) or default))
        except (TypeError, ValueError):
            return default

    retainer_cost = int(tenant.package.monthly_price or 5500000) if tenant.package else 5500000
    internal_cost = int(tenant.package.estimated_internal_team_cost or 15500000) if tenant.package else 15500000
    savings_amount = max(0, internal_cost - retainer_cost)
    savings_pct = round((savings_amount / max(internal_cost, 1)) * 100, 1)

    doc = ReportDocument.objects.create(
        tenant=tenant,
        report_type=report_type,
        title=title,
        period_label=period_label,
        document_number=document_number or f'RPT/MDT/{timezone.now().strftime("%Y%m")}/{ReportDocument.objects.count() + 1:03d}',
        wa_chats_total=_to_pos_int('wa_chats_total', 0),
        sales_conversions_count=_to_pos_int('sales_conversions_count', 0),
        published_contents_count=_to_pos_int('published_contents_count', 0),
        internal_team_estimated_cost=internal_cost,
        mdt_retainer_cost=retainer_cost,
        tco_savings_amount=savings_amount,
        tco_savings_percent=savings_pct,
        executive_summary=executive_summary,
        next_month_strategy=next_month_strategy,
    )
    _log_audit(request, 'PUBLISH_REPORT', 'ReportDocument', doc.document_number, f'{tenant.slug} · {title}')
    _flash.success(request, f'Laporan "{doc.title}" diterbitkan ke portal {tenant.company_name}.')
    return redirect(_sa_redirect('ops'))


@login_required(login_url='/login/')
@require_POST
def update_subscription_package_view(request, package_id: int):
    """POST — Super Admin memperbarui harga, label & kuota bawaan SubscriptionPackage."""
    _guard_super_admin(request)
    pkg = get_object_or_404(SubscriptionPackage, pk=package_id)

    def _to_int(key: str, default: int) -> int:
        try:
            raw = str(request.POST.get(key) or default).replace('.', '').replace(',', '').strip()
            return max(0, int(raw))
        except (TypeError, ValueError):
            return default

    pkg.name = (request.POST.get('name') or pkg.name).strip()[:120]
    pkg.monthly_price = _to_int('monthly_price', int(pkg.monthly_price or 0))
    pkg.monthly_price_display = (request.POST.get('monthly_price_display') or pkg.monthly_price_display).strip()[:100]
    pkg.setup_fee = _to_int('setup_fee', int(pkg.setup_fee or 0))
    pkg.setup_fee_display = (request.POST.get('setup_fee_display') or pkg.setup_fee_display).strip()[:100]
    pkg.poster_quota = _to_int('poster_quota', pkg.poster_quota)
    pkg.video_quota = _to_int('video_quota', pkg.video_quota)
    pkg.automation_quota = _to_int('automation_quota', pkg.automation_quota)
    pkg.is_popular = str(request.POST.get('is_popular') or '').strip().lower() in ('on', '1', 'true', 'yes')
    pkg.save()

    _log_audit(
        request, 'UPDATE_PACKAGE', 'SubscriptionPackage', f'{pkg.code} ({pkg.name})',
        f'Monthly={pkg.monthly_price}, Kuota={pkg.poster_quota}/{pkg.video_quota}/{pkg.automation_quota}',
    )
    _flash.success(request, f'Paket {pkg.name} ({pkg.code}) berhasil diperbarui.')
    return redirect(_sa_redirect('finance'))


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

    _log_audit(
        request, 'SAVE_REVENUE_CONFIG', 'RevenueConfig', 'Global',
        f'Platform={cfg.platform_share_pct}%, Owner={cfg.owner_share_pct}%, COGS={cfg.co_cost_pct}%',
    )
    _flash.success(
        request,
        f'Konfigurasi keuangan diperbarui (Platform {cfg.platform_share_pct}% / Owner {cfg.owner_share_pct}% / COGS {cfg.co_cost_pct}%).',
    )
    return redirect(_sa_redirect('finance'))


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
        return redirect(_sa_redirect('finance'))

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
    _log_audit(
        request, 'SAVE_BILLING', 'TenantBillingRecord', f'{tenant.slug} @ {record.billing_period}',
        f'Retainer={monthly_revenue}, Setup={setup_fee_paid}',
    )
    verb = 'dicatat' if created else 'diperbarui'
    _flash.success(
        request,
        f'Billing {tenant.company_name} ({record.billing_period}) berhasil {verb}.',
    )
    return redirect(_sa_redirect('finance'))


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
        return redirect(_sa_redirect('finance'))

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
    _log_audit(request, 'ASSIGN_DIVISION', 'DivisionAssignment', f'{target_user.username} -> {division}', role_label)
    _flash.success(request, f'{target_user.username} ditugaskan ke divisi {dict(DivisionAssignment.DIVISION_CHOICES)[division]}.')
    return redirect(_sa_redirect('finance'))


@login_required(login_url='/login/')
@require_POST
def toggle_division_assignment_view(request, assignment_id: int):
    """POST — Mengaktifkan atau menonaktifkan penugasan personel di divisi."""
    _guard_super_admin(request)
    assignment = get_object_or_404(DivisionAssignment, pk=assignment_id)
    assignment.active = not assignment.active
    assignment.save(update_fields=['active'])
    state_label = 'diaktifkan' if assignment.active else 'dinonaktifkan'
    _log_audit(request, 'TOGGLE_DIVISION', 'DivisionAssignment', f'{assignment.user.username} ({assignment.division})', state_label)
    _flash.success(request, f'Penugasan {assignment.user.username} ({assignment.get_division_display()}) {state_label}.')
    return redirect(_sa_redirect('finance'))


@login_required(login_url='/login/')
@require_POST
def toggle_tenant_ai_view(request, tenant_id: _uuid.UUID):
    """POST — Saklar darurat AI CS ON/OFF per tenant dari Tab 6 Konsol Super Admin."""
    _guard_super_admin(request)
    tenant = get_object_or_404(Tenant, id=tenant_id)
    wa_cfg, _ = WhatsAppChannelConfig.objects.get_or_create(
        tenant=tenant,
        defaults={'wa_session_name': tenant.slug, 'is_ai_active': True},
    )
    wa_cfg.is_ai_active = not wa_cfg.is_ai_active
    wa_cfg.save(update_fields=['is_ai_active', 'updated_at'])
    if not wa_cfg.is_ai_active:
        WhatsAppLead.objects.filter(tenant=tenant).update(is_ai_paused=True)
    state_label = 'DIAKTIFKAN' if wa_cfg.is_ai_active else 'DIJEDA'
    _log_audit(request, 'TOGGLE_TENANT_AI', 'WhatsAppChannelConfig', tenant.slug, f'AI CS {state_label}')
    _flash.success(request, f'Bot AI CS untuk {tenant.company_name} berhasil {state_label}.')
    return redirect(_sa_redirect('system'))


@login_required(login_url='/login/')
def grant_bonus_limit_view(request, tenant_id: _uuid.UUID):
    _guard_super_admin(request)

    tenant = get_object_or_404(Tenant, id=tenant_id)
    if request.method != 'POST':
        return redirect(_sa_redirect('tenants'))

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

    quota = UsageQuota.objects.filter(tenant=tenant, is_current=True).first()
    if quota and amount > 0:
        quota.poster_total += amount
        quota.video_total += max(0, amount // 4)
        quota.automation_total += max(0, amount // 6)
        quota.save()

    _log_audit(request, 'GRANT_BONUS', 'Tenant', tenant.slug, f'Bonus={amount}, Note={note}')
    return redirect(_sa_redirect('tenants', f'granted={tenant.id}&amount={amount}'))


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


@login_required(login_url='/login/')
def export_super_admin_finance_csv_view(request):
    """GET — Ekspor buku kas terverifikasi (Landing Page 2025-2026 + Billing Portal) ke CSV."""
    _guard_super_admin(request)
    raw_year = (request.GET.get('finance_year') or 'all').strip().lower()
    finance_year = raw_year if raw_year in ('all', '2025', '2026') else 'all'
    ledger = get_historical_finance_ledger(year_filter=finance_year)

    flow_labels = {
        'income': 'Kas Masuk Proyek',
        'infrastructure': 'Belanja Infrastruktur',
        'confirmation': 'Konfirmasi Ganda (Non-Double-Count)',
    }

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="keuangan_mustdhiya_terverifikasi.csv"'
    response.write('\ufeff')
    writer = csv.writer(response)
    writer.writerow([
        'Sumber', 'Tanggal', 'Tahun', 'Bulan', 'Jenis Arus', 'Klien / Tenant',
        'Proyek / Periode', 'Channel & Ref', 'Kas Masuk (Rp)', 'Outlay Infra (Rp)', 'Catatan',
    ])

    for tx in ledger['entries']:
        is_income = tx['flow_type'] == 'income'
        is_infra = tx['flow_type'] == 'infrastructure'
        cash_in = int(tx['amount']) if is_income else 0
        infra_out = int(tx['amount']) if is_infra else 0
        note_text = tx.get('notes') or ''
        if tx['flow_type'] == 'confirmation':
            note_text = f'[Bukti Konfirmasi, tidak dihitung ganda] {note_text}'.strip()
        writer.writerow([
            'Landing Page Ledger',
            tx.get('date_iso') or tx.get('date_label', ''),
            tx.get('year', ''),
            tx.get('month_label', ''),
            flow_labels.get(tx['flow_type'], tx['flow_type']),
            tx.get('client', ''),
            tx.get('project', ''),
            f"{tx.get('channel', '')} ({tx.get('ref_code', '-')})",
            cash_in,
            infra_out,
            note_text,
        ])

    for rec in TenantBillingRecord.objects.select_related('tenant').order_by('-updated_at', '-id'):
        rec_year = ''
        for token in (rec.billing_period or '').split():
            if token.isdigit() and len(token) == 4:
                rec_year = token
                break
        if not rec_year:
            rec_year = str(timezone.localtime(rec.updated_at).year)
        if finance_year != 'all' and rec_year != finance_year:
            continue
        combined_amt = int(rec.monthly_revenue or 0) + int(rec.setup_fee_paid or 0)
        writer.writerow([
            'Portal Billing',
            timezone.localtime(rec.updated_at).strftime('%Y-%m-%d'),
            rec_year,
            rec.billing_period,
            'Retainer & Setup DDaaS',
            rec.tenant.company_name,
            rec.billing_period,
            f'Retainer Rp {int(rec.monthly_revenue or 0):,} / Setup Rp {int(rec.setup_fee_paid or 0):,}'.replace(',', '.'),
            combined_amt,
            0,
            rec.notes or '-',
        ])
    return response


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
    target_tenant = Tenant.objects.filter(slug=raw_tenant_slug, is_active=True).first() if raw_tenant_slug else None

    token = ApiToken.objects.create(
        user=target_user,
        tenant=target_tenant,
        label=label,
        scope=scope,
        created_by=request.user,
    )
    _log_audit(request, 'CREATE_TOKEN', 'ApiToken', label, f'User={username}, Scope={scope}')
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
    _log_audit(request, 'TOGGLE_TOKEN', 'ApiToken', token.label, state_label)
    _flash.success(request, f'Token "{token.label}" berhasil {state_label}.')
    return redirect('portal:super_admin_tokens')
