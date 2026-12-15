"""
Service modular untuk Konsol Super Admin (/dashboard/super-admin/):
1. `build_super_admin_analytics`: agregasi prospek, SLA FRT, jam ramai 24 jam, perbandingan
   tenant, tren billing, dan radar konten/AI lintas tenant dengan rentang waktu dinamis.
2. `get_system_health_snapshot`: pengecekan read-only DB, WAHA, Flowise, Gemini API Keys
   (masked, tidak pernah menampilkan raw key), serta status env alert (di-cache 60 detik).
3. `build_command_palette_items`: daftar pencarian instan Ctrl+K lintas entitas.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from datetime import timedelta
from typing import Any

from django.conf import settings
from django.core.cache import cache
from django.db import connections
from django.db.models import Avg, Count, Q, Sum
from django.db.models.functions import ExtractHour, TruncDate
from django.utils import timezone

from portal.models import (
    AttributionEvent,
    ContentItem,
    ContentMetricsSnapshot,
    FeedStudioProject,
    InstructionTicket,
    Tenant,
    TenantBillingRecord,
    ToolkitContentPlan,
    UserProfile,
    WhatsAppChannelConfig,
    WhatsAppLead,
    WhatsAppMessageLog,
)
from portal.services.ai_gateway import get_gemini_api_keys
from portal.services.mustdhiya_proof_catalog import get_historical_finance_ledger
from portal.services.waha_direct_engine import DEFAULT_FLOWISE_API_URL, DEFAULT_WAHA_API_URL


_MONTH_ALIAS_TO_NUM = {
    'jan': 1, 'januari': 1, 'january': 1,
    'feb': 2, 'februari': 2, 'february': 2,
    'mar': 3, 'maret': 3, 'march': 3,
    'apr': 4, 'april': 4,
    'mei': 5, 'may': 5,
    'jun': 6, 'juni': 6, 'june': 6,
    'jul': 7, 'juli': 7, 'july': 7,
    'agu': 8, 'ags': 8, 'agustus': 8, 'aug': 8, 'august': 8,
    'sep': 9, 'sept': 9, 'september': 9,
    'okt': 10, 'oktober': 10, 'oct': 10, 'october': 10,
    'nov': 11, 'november': 11,
    'des': 12, 'desember': 12, 'dec': 12, 'december': 12,
}
_ID_SHORT_MONTHS = [
    '', 'Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun',
    'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des',
]


def _parse_billing_period_key(period_str: str) -> tuple[str, str]:
    """
    Konversi nama periode billing (mis. 'Desember 2026', 'Mar 2026', '2026-03')
    menjadi tuple (sort_key, display_label) agar sejajar dengan deret historis landing page.
    """
    raw = (period_str or '').strip()
    if not raw:
        return '9999-99-peri', 'Periode'
    m_iso = re.match(r'^(\d{4})[-/](\d{1,2})$', raw)
    if m_iso:
        yr, mo = int(m_iso.group(1)), int(m_iso.group(2))
        if 1 <= mo <= 12:
            return f'{yr:04d}-{mo:02d}', f'{_ID_SHORT_MONTHS[mo]} {yr}'
    tokens = re.findall(r'[A-Za-z]+|\d{4}', raw)
    month_num = None
    year_num = None
    for tok in tokens:
        low = tok.lower()
        if low in _MONTH_ALIAS_TO_NUM and month_num is None:
            month_num = _MONTH_ALIAS_TO_NUM[low]
        elif tok.isdigit() and len(tok) == 4 and year_num is None:
            year_num = int(tok)
    if month_num and year_num:
        return f'{year_num:04d}-{month_num:02d}', f'{_ID_SHORT_MONTHS[month_num]} {year_num}'
    return f'9999-99-{raw.lower()}', raw


def _safe_date(dt) -> Any:
    lt = timezone.localtime(dt) if timezone.is_aware(dt) else dt
    return lt.date()


def _safe_hour(dt) -> int:
    lt = timezone.localtime(dt) if timezone.is_aware(dt) else dt
    return int(lt.hour)


def _fetch_json_get(url: str, headers: dict[str, str] | None = None, timeout: float = 3.0) -> tuple[bool, int | None, Any, str]:
    req = urllib.request.Request(url, headers=headers or {}, method='GET')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode('utf-8', errors='replace')
            try:
                data = json.loads(raw) if raw else {}
            except Exception:
                data = raw[:200]
            return True, getattr(resp, 'status', 200), data, ''
    except urllib.error.HTTPError as exc:
        return False, exc.code, None, f'HTTP {exc.code}'
    except Exception as exc:
        return False, None, None, str(exc)[:120]


def build_super_admin_analytics(
    scope_tenants: list[Tenant],
    all_tenants: list[Tenant],
    range_days: int = 14,
) -> tuple[dict[str, Any], dict[str, Any], list[dict[str, Any]]]:
    """
    Hitung KPI utama, payload Chart.js (termasuk perbandingan tenant, billing trend, & content radar),
    serta ringkasan performa per tenant.
    """
    scope_ids = [t.id for t in scope_tenants]
    now_local = timezone.localtime(timezone.now())
    today = now_local.date()

    # Range filter: 7, 14, 30, 90, atau 0 (semua waktu)
    valid_ranges = (7, 14, 30, 90, 0)
    if range_days not in valid_ranges:
        range_days = 14
    trend_days = range_days if range_days > 0 else 30
    range_label_map = {
        7: '7 Hari',
        14: '14 Hari',
        30: '30 Hari',
        90: '90 Hari',
        0: 'Semua Waktu',
    }
    range_label = range_label_map[range_days]

    leads_qs = WhatsAppLead.objects.filter(tenant__id__in=scope_ids) if scope_ids else WhatsAppLead.objects.none()
    if range_days > 0 and scope_ids:
        since_dt = now_local - timedelta(days=range_days)
        scoped_leads_qs = leads_qs.filter(created_at__gte=since_dt)
        prev_since_dt = since_dt - timedelta(days=range_days)
        prev_period_count = leads_qs.filter(created_at__gte=prev_since_dt, created_at__lt=since_dt).count()
    else:
        since_dt = None
        scoped_leads_qs = leads_qs
        prev_period_count = 0

    scoped_leads = list(scoped_leads_qs.order_by('-updated_at', '-id')) if scope_ids else []
    total = len(scoped_leads)

    if range_days > 0 and prev_period_count > 0:
        leads_delta_pct = round(((total - prev_period_count) / prev_period_count) * 100, 1)
    elif range_days > 0 and total > 0:
        leads_delta_pct = 100.0
    else:
        leads_delta_pct = 0.0

    cnt_menjawab = sum(1 for l in scoped_leads if l.funnel_status == 'MENJAWAB')
    cnt_tertarik = sum(1 for l in scoped_leads if l.funnel_status == 'TERTARIK')
    cnt_sangat = sum(1 for l in scoped_leads if l.funnel_status == 'SANGAT_TERTARIK')
    cnt_closing = sum(1 for l in scoped_leads if l.funnel_status == 'CLOSING')
    cnt_perlu_up = sum(1 for l in scoped_leads if l.handoff_status == 'PERLU_DI_UP')
    cnt_resolved = sum(1 for l in scoped_leads if l.handoff_status == 'RESOLVED')
    cnt_ai_handled = sum(1 for l in scoped_leads if l.handoff_status == 'AI_HANDLED')
    cnt_admin_confirmed = sum(1 for l in scoped_leads if l.admin_chat_confirmed)
    cnt_bot_paused = sum(1 for l in scoped_leads if l.is_ai_paused)

    lead_counts = {
        'total': total,
        'menjawab': cnt_menjawab,
        'tertarik': cnt_tertarik,
        'sangat_tertarik': cnt_sangat,
        'closing': cnt_closing,
        'perlu_di_up': cnt_perlu_up,
        'admin_confirmed': cnt_admin_confirmed,
        'bot_paused': cnt_bot_paused,
        'leads_delta_pct': leads_delta_pct,
    }

    frt_vals = [l.first_response_time_sec for l in scoped_leads if l.first_response_time_sec is not None]
    avg_frt_sec = round(sum(frt_vals) / len(frt_vals), 1) if frt_vals else 0.0
    if avg_frt_sec == 0:
        avg_frt_display = '-'
    elif avg_frt_sec < 60:
        avg_frt_display = f'{int(round(avg_frt_sec))} dtk'
    else:
        avg_frt_display = f'{avg_frt_sec / 60.0:.1f} mnt'
    sla_pct = round((sum(1 for v in frt_vals if v < 120) / len(frt_vals)) * 100, 1) if frt_vals else 0.0
    closing_rate_pct = round((cnt_closing / total) * 100, 1) if total > 0 else 0.0

    # Tren harian & distribusi jam 24H via SQL aggregation (dengan fallback aman)
    days = [today - timedelta(days=offset) for offset in range(trend_days - 1, -1, -1)]
    day_index = {d: idx for idx, d in enumerate(days)}
    lead_daily = [0] * trend_days
    msg_daily = [0] * trend_days
    hour_buckets = [0] * 24

    for l in scoped_leads:
        d = _safe_date(l.created_at)
        if d in day_index:
            lead_daily[day_index[d]] += 1

    total_user_msgs = 0
    night_messages = 0
    if scope_ids:
        msg_qs = WhatsAppMessageLog.objects.filter(lead__tenant__id__in=scope_ids, sender='USER')
        if since_dt is not None:
            msg_qs = msg_qs.filter(timestamp__gte=since_dt)

        trend_since = timezone.make_aware(
            timezone.datetime.combine(days[0], timezone.datetime.min.time()),
            timezone.get_current_timezone(),
        )
        try:
            daily_rows = (
                msg_qs.filter(timestamp__gte=trend_since)
                .annotate(day=TruncDate('timestamp'))
                .values('day')
                .annotate(c=Count('id'))
            )
            for row in daily_rows:
                d_val = row.get('day')
                if d_val in day_index:
                    msg_daily[day_index[d_val]] = int(row['c'] or 0)

            hourly_rows = (
                msg_qs.annotate(hr=ExtractHour('timestamp'))
                .values('hr')
                .annotate(c=Count('id'))
            )
            for row in hourly_rows:
                hr = row.get('hr')
                if hr is not None and 0 <= int(hr) <= 23:
                    cnt = int(row['c'] or 0)
                    hour_buckets[int(hr)] = cnt
                    total_user_msgs += cnt
                    if int(hr) >= 18 or int(hr) < 6:
                        night_messages += cnt
        except Exception:
            for ts in msg_qs.values_list('timestamp', flat=True):
                d_val = _safe_date(ts)
                hr = _safe_hour(ts)
                total_user_msgs += 1
                hour_buckets[hr] += 1
                if hr >= 18 or hr < 6:
                    night_messages += 1
                if d_val in day_index:
                    msg_daily[day_index[d_val]] += 1

    if total_user_msgs == 0 and scoped_leads:
        for l in scoped_leads:
            hr = _safe_hour(l.created_at)
            total_user_msgs += 1
            hour_buckets[hr] += 1
            if hr >= 18 or hr < 6:
                night_messages += 1

    night_share_pct = round((night_messages / total_user_msgs) * 100, 1) if total_user_msgs > 0 else 0.0
    peak_hr = max(range(24), key=lambda h: hour_buckets[h]) if any(hour_buckets) else 0
    peak_hour_label = f'{peak_hr:02d}:00'

    # Source breakdown
    source_label_map = dict(WhatsAppLead.SOURCE_CHANNEL_CHOICES)
    src_counts = Counter(l.source_channel for l in scoped_leads)
    source_labels = [source_label_map.get(code, code.replace('_', ' ').title()) for code, _ in src_counts.most_common()]
    source_values = [cnt for _, cnt in src_counts.most_common()]
    if not source_labels:
        source_labels = ['Belum ada prospek']
        source_values = [0]

    # Per-tenant summary (seluruh all_tenants agar tabel Tenant selalu konsisten)
    all_ids = [t.id for t in all_tenants]
    owner_counts = dict(
        UserProfile.objects.filter(role='OWNER', tenant__id__in=all_ids)
        .values('tenant_id')
        .annotate(c=Count('id'))
        .values_list('tenant_id', 'c')
    )
    active_ticket_counts = dict(
        InstructionTicket.objects.filter(tenant__id__in=all_ids)
        .exclude(status='DONE')
        .values('tenant_id')
        .annotate(c=Count('id'))
        .values_list('tenant_id', 'c')
    )
    lead_by_tenant: dict[Any, list[WhatsAppLead]] = defaultdict(list)
    all_lead_rows_qs = WhatsAppLead.objects.filter(tenant__id__in=all_ids)
    if since_dt is not None:
        all_lead_rows_qs = all_lead_rows_qs.filter(created_at__gte=since_dt)
    for l in all_lead_rows_qs:
        lead_by_tenant[l.tenant_id].append(l)

    tenant_perf: list[dict[str, Any]] = []
    comp_labels: list[str] = []
    comp_leads: list[int] = []
    comp_closings: list[int] = []
    comp_perlu_up: list[int] = []
    for t in all_tenants:
        t_leads = lead_by_tenant.get(t.id, [])
        t_closings = sum(1 for l in t_leads if l.funnel_status == 'CLOSING')
        t_perlu_up = sum(1 for l in t_leads if l.handoff_status == 'PERLU_DI_UP')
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
            'closing_count': t_closings,
            'perlu_di_up': t_perlu_up,
            'owners_count': owner_counts.get(t.id, 0),
            'active_tickets': active_ticket_counts.get(t.id, 0),
            'poster_pct': min(poster_pct, 100),
        })
        if t.is_active:
            comp_labels.append(t.company_name[:22])
            comp_leads.append(len(t_leads))
            comp_closings.append(t_closings)
            comp_perlu_up.append(t_perlu_up)

    # Radar Konten & AI Studio lintas tenant aktif
    content_items_qs = ContentItem.objects.filter(tenant__id__in=scope_ids) if scope_ids else ContentItem.objects.none()
    content_total = content_items_qs.count()
    content_published = content_items_qs.filter(status='published').count()
    snap_agg = (
        ContentMetricsSnapshot.objects.filter(content__tenant__id__in=scope_ids)
        .aggregate(total_views=Sum('views'), total_likes=Sum('likes'), avg_ret=Avg('retention_3s_pct'))
        if scope_ids else {}
    )
    attr_conversions = (
        AttributionEvent.objects.filter(tenant__id__in=scope_ids, event_type__in=('wa_lead', 'closed_won')).count()
        if scope_ids else 0
    )
    feed_studio_count = FeedStudioProject.objects.filter(tenant__id__in=scope_ids).count() if scope_ids else 0
    toolkit_plans_count = ToolkitContentPlan.objects.filter(tenant__id__in=scope_ids).count() if scope_ids else 0

    content_radar = {
        'content_total': content_total,
        'content_published': content_published,
        'total_views': int(snap_agg.get('total_views') or 0),
        'total_likes': int(snap_agg.get('total_likes') or 0),
        'avg_retention_pct': round(float(snap_agg.get('avg_ret') or 0.0), 1),
        'attr_conversions': attr_conversions,
        'feed_studio_projects': feed_studio_count,
        'toolkit_plans': toolkit_plans_count,
    }

    # Tren arus kas bulanan gabungan: histori proyek landing page (2025-2026) + billing retainer portal
    hist_ledger = get_historical_finance_ledger('all')
    monthly_series = hist_ledger['monthly_series']
    timeline_buckets: dict[str, dict[str, Any]] = {}

    for idx, m_key in enumerate(monthly_series['month_keys']):
        timeline_buckets[m_key] = {
            'label': monthly_series['labels'][idx],
            'project_income': int(monthly_series['project_income'][idx] or 0),
            'monthly': 0,
            'setup': 0,
            'infra': int(monthly_series['infra_outlay'][idx] or 0),
        }

    for rec in TenantBillingRecord.objects.order_by('created_at', 'id'):
        p = (rec.billing_period or 'Periode').strip()
        sort_key, short_label = _parse_billing_period_key(p)
        if sort_key not in timeline_buckets:
            timeline_buckets[sort_key] = {
                'label': short_label,
                'project_income': 0,
                'monthly': 0,
                'setup': 0,
                'infra': 0,
            }
        timeline_buckets[sort_key]['monthly'] += int(rec.monthly_revenue or 0)
        timeline_buckets[sort_key]['setup'] += int(rec.setup_fee_paid or 0)

    ordered_keys = sorted(timeline_buckets.keys())
    recent_keys = ordered_keys[-12:]
    billing_trend = {
        'labels': [timeline_buckets[k]['label'] for k in recent_keys] if recent_keys else ['Belum Ada'],
        'project_income': [timeline_buckets[k]['project_income'] for k in recent_keys] if recent_keys else [0],
        'monthly': [timeline_buckets[k]['monthly'] for k in recent_keys] if recent_keys else [0],
        'setup': [timeline_buckets[k]['setup'] for k in recent_keys] if recent_keys else [0],
        'infra': [timeline_buckets[k]['infra'] for k in recent_keys] if recent_keys else [0],
    }

    analytics_payload = {
        'range_days': range_days,
        'range_label': range_label,
        'trend': {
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
        'tenant_comparison': {
            'labels': comp_labels or ['Belum ada bisnis'],
            'leads': comp_leads or [0],
            'closings': comp_closings or [0],
            'perlu_di_up': comp_perlu_up or [0],
        },
        'content_radar': content_radar,
        'billing_trend': billing_trend,
    }
    return lead_counts, analytics_payload, tenant_perf


def get_system_health_snapshot(tenants: list[Tenant], force_refresh: bool = False) -> dict[str, Any]:
    """
    Cek status layanan inti (DB, WAHA read-only, Flowise, Gemini keys ter-mask, env alert).
    Di-cache 60 detik dan dijamin tidak pernah menyentuh/restart container atau membuka raw key.
    """
    cache_key = 'sa_system_health_v1'
    if not force_refresh:
        cached = cache.get(cache_key)
        if isinstance(cached, dict):
            return cached

    # 1. Database check + latency
    t0 = time.monotonic()
    db_ok = True
    db_err = ''
    try:
        with connections['default'].cursor() as cur:
            cur.execute('SELECT 1')
            cur.fetchone()
    except Exception as exc:
        db_ok = False
        db_err = str(exc)[:100]
    db_latency_ms = round((time.monotonic() - t0) * 1000, 1)

    # 2. Gemini API keys (masked strictly)
    raw_keys = get_gemini_api_keys()
    masked_keys = [
        f'{k[:6]}...{k[-4:]}' if len(k) >= 12 else '***'
        for k in raw_keys
    ]

    # 3. WAHA sessions (read-only GET /api/sessions)
    waha_url = (os.environ.get('WAHA_API_URL') or DEFAULT_WAHA_API_URL).strip().rstrip('/')
    waha_key = (os.environ.get('WAHA_API_KEY') or '').strip()
    waha_status = {'configured': bool(waha_key), 'reachable': False, 'sessions': [], 'error': ''}
    if waha_key:
        ok, code, data, err = _fetch_json_get(
            f'{waha_url}/api/sessions?all=true',
            headers={'X-Api-Key': waha_key},
            timeout=2.5,
        )
        waha_status['reachable'] = ok
        waha_status['http_code'] = code
        waha_status['error'] = err
        if ok and isinstance(data, list):
            waha_status['sessions'] = [
                {
                    'name': str(item.get('name') or ''),
                    'status': str(item.get('status') or 'UNKNOWN'),
                }
                for item in data[:12] if isinstance(item, dict)
            ]

    # 4. Flowise ping (read-only GET)
    flowise_url = (os.environ.get('FLOWISE_API_URL') or DEFAULT_FLOWISE_API_URL).strip().rstrip('/')
    fl_ok, fl_code, _, fl_err = _fetch_json_get(f'{flowise_url}/api/v1/ping', timeout=2.5)
    flowise_status = {
        'url': flowise_url,
        'reachable': fl_ok,
        'http_code': fl_code,
        'error': fl_err,
    }

    # 5. Alerts config
    wa_alert_set = bool((os.environ.get('MDT_ALERT_WA_NUMBER') or '').strip())
    email_alert_set = bool(
        (os.environ.get('MDT_ALERT_EMAIL') or '').strip()
        and (getattr(settings, 'EMAIL_HOST', '') or os.environ.get('EMAIL_HOST', '').strip())
    )

    snapshot = {
        'checked_at': timezone.localtime(timezone.now()).strftime('%d %b %Y %H:%M:%S'),
        'database': {'ok': db_ok, 'latency_ms': db_latency_ms, 'error': db_err},
        'gemini': {'count': len(raw_keys), 'masked_keys': masked_keys},
        'waha': waha_status,
        'flowise': flowise_status,
        'alerts': {'wa_configured': wa_alert_set, 'email_configured': email_alert_set},
    }
    cache.set(cache_key, snapshot, 60)
    return snapshot


def build_command_palette_items(
    all_tenants: list[Tenant],
    accounts: list[UserProfile],
    recent_leads: list[WhatsAppLead],
    recent_tickets: list[InstructionTicket],
) -> list[dict[str, str]]:
    """Item pencarian cepat Ctrl+K lintas Tenant, Akun Owner, Prospek WA, & Tiket."""
    items: list[dict[str, str]] = [
        {'type': 'TAB', 'title': 'Tab 1: Analitik Visual Eksekutif', 'subtitle': 'Grafik 14H/30H, Funnel, Jam Malam', 'tab': 'analytics'},
        {'type': 'TAB', 'title': 'Tab 2: Bisnis & Akun Owner', 'subtitle': 'Tenant, Rollover Kuota, Akun Login', 'tab': 'tenants'},
        {'type': 'TAB', 'title': 'Tab 3: CRM Prospek & Lead Website', 'subtitle': 'Chat WA, Export CSV, Konversi Lead', 'tab': 'leads'},
        {'type': 'TAB', 'title': 'Tab 4: Operasional & SLA Produksi', 'subtitle': 'Tiket, Change Order, Heatmap Kuota, Laporan', 'tab': 'ops'},
        {'type': 'TAB', 'title': 'Tab 5: Keuangan, Paket & 5 Divisi', 'subtitle': 'RevenueConfig, Billing, Harga Paket', 'tab': 'finance'},
        {'type': 'TAB', 'title': 'Tab 6: Sistem, AI & Audit Log', 'subtitle': 'Health Check, WAHA, Flowise, Gemini, Log', 'tab': 'system'},
        {'type': 'LINK', 'title': 'Cetak Laporan Eksekutif (PDF)', 'subtitle': 'Ringkasan metrik investor & BRIDA', 'url': '/dashboard/super-admin/executive-report/print/'},
        {'type': 'LINK', 'title': 'API Token Manager', 'subtitle': 'Buat & revoke API token n8n / klien', 'url': '/dashboard/super-admin/tokens/'},
        {'type': 'LINK', 'title': 'Edit WYSIWYG Landing Page', 'subtitle': 'Sunting konten langsung di mustdhiya.com', 'url': '/?wysiwyg=1'},
    ]
    for t in all_tenants[:25]:
        items.append({
            'type': 'TENANT',
            'title': f'{t.company_name} ({t.package.code if t.package else "-"})',
            'subtitle': f'Buka Dashboard Owner · {t.slug}',
            'url': f'/dashboard/?tenant={t.slug}',
        })
    for prof in accounts[:30]:
        items.append({
            'type': 'AKUN',
            'title': f'{prof.user.username} ({prof.role})',
            'subtitle': prof.tenant.company_name if prof.tenant else 'PT MDT Internal',
            'tab': 'tenants',
        })
    for lead in recent_leads[:25]:
        t_slug = lead.tenant.slug if lead.tenant else ''
        items.append({
            'type': 'PROSPEK',
            'title': f'{lead.display_name or lead.phone_number}',
            'subtitle': f'{lead.get_funnel_status_display()} · {lead.phone_number} ({t_slug})',
            'lead_id': str(lead.id),
        })
    for tk in recent_tickets[:20]:
        items.append({
            'type': 'TIKET',
            'title': f'[{tk.ticket_number}] {tk.title}',
            'subtitle': f'{tk.tenant.company_name} · {tk.get_status_display()}',
            'tab': 'ops',
        })
    return items
