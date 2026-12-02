import csv
import uuid
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import (
    BrandInsightMemory,
    ContentItem,
    ContentMetricsSnapshot,
    ReportDocument,
    Tenant,
)
from .permissions import get_user_role, is_spoc_admin
from .demo_guard import ensure_seed_data_guarded, block_if_production
from .services.socify_attribution import compute_tenant_attribution_summary
from .services.socify_strategist import sanitize_payload_emojis, strip_emojis


def _safe_csv_cell(value) -> str:
    """Mencegah CSV formula injection (Excel/Sheets) pada kolom teks."""
    text = str(value if value is not None else '')
    if text and text[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + text
    return text


def _resolve_socify_ui_tenant(request):
    """
    Resolve tenant aktif untuk halaman Socify SPOC dengan isolasi RBAC ketat:
    - Hanya SPOC_ADMIN (atau superuser) dan OWNER tenant terkait yang diizinkan.
    - CREATIVE_LEAD, TECH_LEAD, dan akses lintas-tenant oleh OWNER ditolak (HTTP 403).
    """
    ensure_seed_data_guarded()
    role = get_user_role(request.user)
    is_spoc = is_spoc_admin(request.user)

    if not is_spoc and role != 'OWNER':
        return None, [], False, HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Halaman Socify SPOC hanya untuk SPOC Admin dan Owner.'
        )

    profile = getattr(request.user, 'profile', None)
    user_tenant = getattr(profile, 'tenant', None)
    requested_slug = (request.GET.get('tenant') or '').strip()

    if is_spoc:
        accessible_tenants = list(Tenant.objects.filter(is_active=True).order_by('company_name'))
        active_tenant = None
        if requested_slug:
            active_tenant = Tenant.objects.filter(slug=requested_slug, is_active=True).first()
            if not active_tenant:
                raise Http404('Tenant tidak ditemukan atau tidak aktif.')
        if not active_tenant:
            active_tenant = accessible_tenants[0] if accessible_tenants else None
        return active_tenant, accessible_tenants, True, None

    if not user_tenant or not user_tenant.is_active:
        return None, [], False, HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Akun Owner Anda belum terhubung ke Tenant aktif.'
        )

    if requested_slug and requested_slug != user_tenant.slug:
        return None, [user_tenant], False, HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Anda tidak memiliki izin mengakses data tenant lain.'
        )

    return user_tenant, [user_tenant], False, None


def _build_timeseries_chart_data(contents: list[ContentItem]) -> dict:
    """
    Menyusun data perkembangan metrik time-series (H+1, H+7, H+30)
    untuk grafik pertumbuhan konten di Socify SPOC Dashboard & Laporan Operasional.
    """
    series = []
    bucket_totals = {'H+1': 0, 'H+7': 0, 'H+30': 0}

    for item in contents[:8]:
        snaps = list(item.snapshots.order_by('recorded_at', 'id'))
        if not snaps:
            continue
        points = []
        base_dt = item.published_at or item.created_at
        for idx, snap in enumerate(snaps):
            delta_days = max(0, (snap.recorded_at - base_dt).days) if base_dt and snap.recorded_at else idx
            if delta_days <= 2:
                label = 'H+1'
            elif delta_days <= 14:
                label = 'H+7'
            else:
                label = 'H+30'
            bucket_totals[label] = bucket_totals.get(label, 0) + snap.views
            points.append({
                'label': f"{label} ({timezone.localtime(snap.recorded_at).strftime('%d %b')})",
                'day_bucket': label,
                'views': snap.views,
                'likes': snap.likes,
                'comments': snap.comments,
                'shares': snap.shares,
                'saves': snap.saves,
                'retention_3s_pct': snap.retention_3s_pct,
                'avg_watch_time_sec': snap.avg_watch_time_sec,
            })
        series.append({
            'content_id': item.id,
            'title': strip_emojis(item.title),
            'platform': item.platform,
            'points': points,
        })

    max_bucket = max(bucket_totals.values()) if any(bucket_totals.values()) else 1
    milestone_bars = [
        {
            'label': lbl,
            'views': val,
            'height_pct': max(8, int(round((val / max(max_bucket, 1)) * 100))) if val > 0 else 4,
        }
        for lbl, val in bucket_totals.items()
    ]
    return {
        'series': series,
        'milestone_bars': milestone_bars,
    }


def _sanitize_content_for_display(item: ContentItem) -> ContentItem:
    item.title = strip_emojis(item.title or '')
    item.hook_text = strip_emojis(item.hook_text or '')
    return item


def _sanitize_memory_for_display(mem: BrandInsightMemory) -> BrandInsightMemory:
    mem.insight_summary = strip_emojis(mem.insight_summary or '')
    if mem.content:
        mem.content.title = strip_emojis(mem.content.title or '')
    return mem


@login_required(login_url='/login/')
def socify_dashboard_view(request):
    """
    Halaman Utama Socify SPOC:
    - Kanban Board & Content Calendar
    - Time-Series Growth Chart (H+1 / H+7 / H+30)
    - AI Metrics Extractor + Quick Review
    - AI Strategist & Script Generator
    - Full-Funnel Attribution & ROI Score Dashboard
    """
    active_tenant, accessible_tenants, is_spoc, forbidden_res = _resolve_socify_ui_tenant(request)
    if forbidden_res:
        return forbidden_res

    contents = [
        _sanitize_content_for_display(c)
        for c in ContentItem.objects.filter(tenant=active_tenant)
        .prefetch_related('snapshots', 'attribution_events')
        .order_by('-created_at', '-id')
    ]

    kanban_columns = []
    for status_code, status_label in ContentItem.STATUS_CHOICES:
        col_items = [c for c in contents if c.status == status_code]
        kanban_columns.append({
            'code': status_code,
            'label': status_label,
            'items': col_items,
            'count': len(col_items),
        })

    calendar_items = [c for c in contents if c.scheduled_date or c.published_at or c.status == 'published']
    attribution_summary = sanitize_payload_emojis(compute_tenant_attribution_summary(active_tenant))
    timeseries = _build_timeseries_chart_data(contents)
    memories = [
        _sanitize_memory_for_display(m)
        for m in BrandInsightMemory.objects.filter(tenant=active_tenant)
        .select_related('content')
        .order_by('-created_at', '-id')[:12]
    ]

    context = {
        'active_tenant': active_tenant,
        'accessible_tenants': accessible_tenants,
        'is_spoc': is_spoc,
        'user_role': get_user_role(request.user),
        'contents': contents,
        'kanban_columns': kanban_columns,
        'calendar_items': calendar_items,
        'attribution': attribution_summary,
        'timeseries': timeseries,
        'memories': memories,
        'platform_choices': ContentItem.PLATFORM_CHOICES,
        'pillar_choices': ContentItem.PILLAR_CHOICES,
        'format_choices': ContentItem.FORMAT_CHOICES,
        'status_choices': ContentItem.STATUS_CHOICES,
    }
    return render(request, 'portal/socify_dashboard.html', context)


@login_required(login_url='/login/')
def socify_report_print_view(request):
    """
    Laporan Operasional SPOC Socify (Print-Ready A4 PDF) per Tenant.
    """
    active_tenant, _, is_spoc, forbidden_res = _resolve_socify_ui_tenant(request)
    if forbidden_res:
        return forbidden_res

    contents = [
        _sanitize_content_for_display(c)
        for c in ContentItem.objects.filter(tenant=active_tenant)
        .prefetch_related('snapshots', 'attribution_events')
        .order_by('-created_at', '-id')
    ]
    attribution_summary = sanitize_payload_emojis(compute_tenant_attribution_summary(active_tenant))
    timeseries = _build_timeseries_chart_data(contents)
    memories = [
        _sanitize_memory_for_display(m)
        for m in BrandInsightMemory.objects.filter(tenant=active_tenant)
        .select_related('content')
        .order_by('-created_at', '-id')[:10]
    ]

    context = {
        'tenant': active_tenant,
        'is_spoc': is_spoc,
        'attribution': attribution_summary,
        'timeseries': timeseries,
        'memories': memories,
        'total_contents': len(contents),
        'total_snapshots': ContentMetricsSnapshot.objects.filter(content__tenant=active_tenant).count(),
        'generated_at': timezone.localtime(timezone.now()),
    }
    return render(request, 'portal/socify_report_print.html', context)


@login_required(login_url='/login/')
def socify_report_csv_view(request):
    """
    Export Laporan Operasional SPOC Socify ke CSV (UTF-8 BOM) dengan mitigasi formula injection.
    """
    active_tenant, _, _, forbidden_res = _resolve_socify_ui_tenant(request)
    if forbidden_res:
        return forbidden_res

    summary = compute_tenant_attribution_summary(active_tenant)
    totals = summary['totals']

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="socify_operational_report_{active_tenant.slug}.csv"'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow([
        'LAPORAN OPERASIONAL SOCIFY SPOC - CONTENT ANALYTICS & FULL-FUNNEL ATTRIBUTION',
        _safe_csv_cell(active_tenant.company_name),
    ])
    writer.writerow(['Total Konten', totals.get('content_count', len(summary['contents']))])
    writer.writerow(['Total Views', totals.get('views', 0)])
    writer.writerow(['Total Engagement', totals.get('engagement', 0)])
    writer.writerow(['Total Link Clicks', totals.get('clicks', 0)])
    writer.writerow(['Total WA Leads', totals.get('wa_lead', 0)])
    writer.writerow(['Total Meeting Booked', totals.get('meeting_booked', 0)])
    writer.writerow(['Total Closed Won', totals.get('closed_won', 0)])
    writer.writerow(['Total Deal Value (Rp)', str(totals.get('total_deal_value', 0))])
    writer.writerow([])
    writer.writerow([
        'Content ID', 'Judul Konten', 'Platform', 'Pillar', 'Format', 'Status', 'UTM Code',
        'Views', 'Engagement', 'Clicks', 'WA Leads', 'Meetings', 'Closed Won', 'Deal Value (Rp)', 'ROI Score',
    ])
    for row in summary['contents']:
        writer.writerow([
            row['content_id'],
            _safe_csv_cell(row['title']),
            _safe_csv_cell(row['platform']),
            _safe_csv_cell(row['content_pillar']),
            _safe_csv_cell(row['format']),
            _safe_csv_cell(row['status']),
            _safe_csv_cell(row['utm_code']),
            row['views'],
            row['engagement'],
            row['clicks'],
            row['wa_lead'],
            row['meeting_booked'],
            row['closed_won'],
            row['total_deal_value'],
            row['roi_score'],
        ])
    return response


@login_required(login_url='/login/')
@require_POST
def socify_save_report_document_view(request):
    """
    Menyimpan ringkasan laporan operasional Socify SPOC ke ReportDocument portal.
    """
    active_tenant, _, _, forbidden_res = _resolve_socify_ui_tenant(request)
    if forbidden_res:
        return forbidden_res

    summary = compute_tenant_attribution_summary(active_tenant)
    totals = summary['totals']
    now_dt = timezone.localtime(timezone.now())
    total_views = int(totals.get('views', 0))
    total_leads = int(totals.get('wa_lead', 0))
    total_closed = int(totals.get('closed_won', 0))
    conv_rate = round((total_closed / total_leads) * 100, 1) if total_leads > 0 else 0.0

    doc = ReportDocument.objects.create(
        tenant=active_tenant,
        report_type='MONTHLY',
        title=strip_emojis(f"Laporan Operasional Socify SPOC — {active_tenant.company_name}"),
        period_label=now_dt.strftime('%B %Y'),
        document_number=f"SOC/{now_dt.strftime('%y%m')}/{uuid.uuid4().hex[:4].upper()}",
        wa_chats_total=total_leads,
        sales_conversions_count=total_closed,
        conversion_rate_percent=conv_rate,
        published_contents_count=int(totals.get('content_count', len(summary['contents']))),
        executive_summary=(
            f"Ringkasan performa konten lintas platform: {total_views} views, "
            f"{totals.get('clicks', 0)} link clicks, {total_leads} WA leads, dan {total_closed} closed won "
            f"(nilai deal Rp {int(totals.get('total_deal_value', 0)):,})."
        ),
        highlights_json=[
            f"Total Konten Terlacak: {totals.get('content_count', 0)}",
            f"Total Views & Engagement: {total_views} views / {totals.get('engagement', 0)} interaksi",
            f"Full-Funnel Leads & Closing: {total_leads} WA leads / {total_closed} closing",
        ],
    )
    messages.success(request, f"Laporan Socify ({doc.document_number}) disimpan ke daftar Laporan Portal.")
    return redirect(f"/dashboard/socify/?tenant={active_tenant.slug}")
