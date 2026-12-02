import csv
import json
import os
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import close_old_connections
from django.db.models import Q
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AdSpyItem, ContentToolkitProfile, Tenant, ToolkitContentPlan
from .permissions import IsAuthenticatedTenantOrMDTStaff, get_user_role, is_internal_mdt_user
from .demo_guard import ensure_seed_data_guarded, block_if_production
from .services.socify_strategist import strip_emojis
from .services.toolkit_analyzer import (
    auto_analyze_ad_spy_item,
    auto_analyze_toolkit_profile,
    generate_similar_ad_concept,
    recompute_tracker_verdicts,
)
from .services.toolkit_catalog import (
    CTA_CTV_TEMPLATES,
    GLOSSARY_TERMS,
    HOOK_BANK_TEMPLATES,
    IDEA_BANK_TEMPLATES,
    ROADMAP_PHASES,
    build_roadmap,
    phase_for_week,
)
from .services.yearly_content_generator import (
    delete_yearly_batch,
    generate_yearly_content_plan,
    regenerate_week_content,
)
from .services.competitor_research_generator import (
    COMPETITOR_STEPS,
    generate_competitor_research,
)


_GEN_STATE: dict = {}
_GEN_LOCK = threading.Lock()
_JOB_STATE_DIR = Path(tempfile.gettempdir()) / 'mdt_toolkit_jobs'
_JOB_STALE_SEC = 600


def _job_state_path(prefix: str, tenant_id) -> Path:
    _JOB_STATE_DIR.mkdir(parents=True, exist_ok=True)
    safe_id = str(tenant_id).replace('/', '_').replace('\\', '_')
    return _JOB_STATE_DIR / f'{prefix}_{safe_id}.json'


def _write_shared_state(prefix: str, tenant_id, state: dict) -> None:
    """Persist job state atomically so all Gunicorn workers see identical progress."""
    try:
        path = _job_state_path(prefix, tenant_id)
        tmp = path.with_suffix(f'.{os.getpid()}.{threading.get_ident()}.tmp')
        payload = dict(state)
        payload['_updated_at'] = time.time()
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        os.replace(tmp, path)
    except OSError:
        pass


def _read_shared_state(prefix: str, tenant_id, fallback_factory) -> dict:
    try:
        path = _job_state_path(prefix, tenant_id)
        if path.exists():
            data = json.loads(path.read_text(encoding='utf-8'))
            if isinstance(data, dict):
                updated_at = float(data.get('_updated_at') or 0)
                if data.get('status') == 'running' and updated_at and (time.time() - updated_at) > _JOB_STALE_SEC:
                    data['status'] = 'error'
                    data['error'] = 'Timeout'
                data.pop('_updated_at', None)
                return data
    except (OSError, ValueError, TypeError):
        pass
    return fallback_factory()


def _fresh_state() -> dict:
    return {
        'status': 'idle',
        'phases': [
            {'key': ph['key'], 'index': ph['index'], 'name': ph['name'], 'theme': ph['theme'],
             'total_weeks': ph['end_week'] - ph['start_week'] + 1, 'state': 'pending', 'done_weeks': 0}
            for ph in ROADMAP_PHASES
        ],
        'error': '',
        'summary': None,
    }


def _generation_state(tenant_id) -> dict:
    with _GEN_LOCK:
        shared = _read_shared_state('yearly', tenant_id, lambda: _GEN_STATE.get(tenant_id) or _fresh_state())
        return json.loads(json.dumps(shared))


def _start_generation(tenant, user) -> bool:
    """Start roadmap generation in a background thread. Returns False if already running."""
    with _GEN_LOCK:
        current = _read_shared_state('yearly', tenant.id, lambda: _GEN_STATE.get(tenant.id) or _fresh_state())
        if current and current['status'] == 'running':
            return False
        _GEN_STATE[tenant.id] = state = _fresh_state()
        state['status'] = 'running'
        _write_shared_state('yearly', tenant.id, state)

    def on_progress(key, phase_state, done_weeks):
        with _GEN_LOCK:
            for ph in state['phases']:
                if ph['key'] == key:
                    ph['state'] = phase_state
                    ph['done_weeks'] = done_weeks
            _write_shared_state('yearly', tenant.id, state)

    def worker():
        try:
            summary = generate_yearly_content_plan(tenant=tenant, user=user, progress=on_progress)
            with _GEN_LOCK:
                state['summary'] = summary
                state['status'] = 'done'
                _write_shared_state('yearly', tenant.id, state)
        except Exception as exc:  # noqa: BLE001
            with _GEN_LOCK:
                state['status'] = 'error'
                state['error'] = type(exc).__name__
                _write_shared_state('yearly', tenant.id, state)
        finally:
            close_old_connections()

    threading.Thread(target=worker, daemon=True).start()
    return True


_COMP_STATE: dict = {}
_COMP_LOCK = threading.Lock()


def _fresh_comp_state() -> dict:
    return {
        'status': 'idle',
        'steps': [
            {'key': st['key'], 'index': st['index'], 'name': st['name'], 'theme': st['theme'], 'state': 'pending', 'pct': 0}
            for st in COMPETITOR_STEPS
        ],
        'error': '',
        'summary': None,
    }


def _competitor_state(tenant_id) -> dict:
    with _COMP_LOCK:
        shared = _read_shared_state('comp', tenant_id, lambda: _COMP_STATE.get(tenant_id) or _fresh_comp_state())
        return json.loads(json.dumps(shared))


def _start_competitor_generation(tenant, user) -> bool:
    with _COMP_LOCK:
        current = _read_shared_state('comp', tenant.id, lambda: _COMP_STATE.get(tenant.id) or _fresh_comp_state())
        if current and current['status'] == 'running':
            return False
        _COMP_STATE[tenant.id] = state = _fresh_comp_state()
        state['status'] = 'running'
        _write_shared_state('comp', tenant.id, state)

    def on_progress(key, step_state, pct):
        with _COMP_LOCK:
            for st in state['steps']:
                if st['key'] == key:
                    st['state'] = step_state
                    st['pct'] = pct
            _write_shared_state('comp', tenant.id, state)

    def worker():
        try:
            summary = generate_competitor_research(
                tenant=tenant,
                user=user,
                progress=on_progress,
            )
            with _COMP_LOCK:
                state['summary'] = summary
                state['status'] = 'done'
                _write_shared_state('comp', tenant.id, state)
        except Exception as exc:  # noqa: BLE001
            with _COMP_LOCK:
                state['status'] = 'error'
                state['error'] = type(exc).__name__
                _write_shared_state('comp', tenant.id, state)
        finally:
            close_old_connections()

    threading.Thread(target=worker, daemon=True).start()
    return True


def _safe_csv_cell(value) -> str:
    text = str(value if value is not None else '')
    if text and text[0] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + text
    return text


def _resolve_toolkit_tenant(request, require_admin: bool = False):
    """
    Isolasi multi-tenant & pemisahan tugas:
    - Pelanggan langganan (OWNER) hanya bisa melihat hasil analisis tenant sendiri;
      aksi analisis otomatis/manual Admin ditolak HTTP 403.
    - Tim Admin internal (SPOC_ADMIN, CREATIVE_LEAD, TECH_LEAD) dapat memilih tenant
      serta menjalankan analisis otomatis maupun manual.
    """
    ensure_seed_data_guarded()
    is_admin = is_internal_mdt_user(request.user)
    if require_admin and not is_admin:
        return None, [], False, HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Tugas analisis otomatis & manual hanya dapat dijalankan oleh Admin MDT.'
        )

    profile = getattr(request.user, 'profile', None)
    user_tenant = getattr(profile, 'tenant', None)
    requested_slug = (request.GET.get('tenant') or request.POST.get('tenant_slug') or '').strip()

    if is_admin:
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
            'Akses ditolak (HTTP 403): Akun Anda belum terhubung ke Tenant berlangganan aktif.'
        )

    if requested_slug and requested_slug != user_tenant.slug:
        return None, [user_tenant], False, HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Anda tidak memiliki izin mengakses data tenant lain.'
        )

    return user_tenant, [user_tenant], False, None


@login_required(login_url='/login/')
def toolkit_dashboard_view(request):
    """
    The Ultimate Content Toolkit & All-in-One Ads Intelligence Dashboard:
    - Pelanggan langganan melihat hasil analisis yang sudah dipublikasikan.
    - Admin MDT menganalisis secara otomatis (AI) maupun manual.
    """
    active_tenant, accessible_tenants, is_admin, forbidden_res = _resolve_toolkit_tenant(request)
    if forbidden_res:
        return forbidden_res

    tab = (request.GET.get('tab') or 'overview').strip().lower()
    platform_filter = (request.GET.get('platform') or 'ALL').strip().upper()
    format_filter = (request.GET.get('ad_format') or 'ALL').strip().upper()
    status_filter = (request.GET.get('ad_status') or 'ALL').strip().upper()
    period_filter = (request.GET.get('period') or 'ALL').strip().upper()
    niche_filter = (request.GET.get('niche') or '').strip()
    competitor_q = (request.GET.get('competitor') or '').strip()

    toolkit_profile, _ = ContentToolkitProfile.objects.get_or_create(tenant=active_tenant)

    ads_qs = AdSpyItem.objects.filter(tenant=active_tenant)
    if not is_admin:
        ads_qs = ads_qs.filter(is_published_to_client=True)
    all_ads = list(ads_qs)

    filtered_ads = list(all_ads)
    if platform_filter != 'ALL':
        filtered_ads = [a for a in filtered_ads if a.platform == platform_filter]
    if format_filter != 'ALL':
        filtered_ads = [a for a in filtered_ads if a.ad_format == format_filter]
    if status_filter != 'ALL':
        filtered_ads = [a for a in filtered_ads if a.status == status_filter]
    if period_filter != 'ALL':
        filtered_ads = [a for a in filtered_ads if a.period_bucket == period_filter]
    if niche_filter:
        filtered_ads = [a for a in filtered_ads if niche_filter.lower() in (a.niche or '').lower()]
    if competitor_q:
        ql = competitor_q.lower()
        filtered_ads = [
            a for a in filtered_ads
            if ql in (a.advertiser_name or '').lower()
            or ql in (a.brand_domain or '').lower()
            or ql in (a.ad_title or '').lower()
            or ql in (a.product_name or '').lower()
        ]

    trending_ads = [a for a in filtered_ads if a.is_trending]
    saved_collections = [a for a in all_ads if a.is_saved_collection]
    product_research_ads = sorted(filtered_ads, key=lambda a: (-a.product_opportunity_score, -a.active_days))

    # Overview metrics
    platform_counts = Counter(a.platform for a in all_ads)
    niche_counts = Counter(a.niche for a in all_ads if a.niche)
    advertiser_counts = Counter(a.advertiser_name for a in all_ads if a.advertiser_name)

    plans_qs = ToolkitContentPlan.objects.filter(tenant=active_tenant)
    if not is_admin:
        plans_qs = plans_qs.filter(is_published_to_client=True)
    # Separate manual tracker items from yearly batch items
    yearly_plans = list(plans_qs.exclude(batch_id='').order_by('week_number', 'funnel_layer'))
    manual_plans = list(plans_qs.filter(batch_id='').order_by('-created_at', '-id'))
    # Performance Tracker = konten manual + seluruh konten hasil peta jalan (per minggu)
    plans = manual_plans + yearly_plans
    for p in plans:
        p.roadmap_phase = phase_for_week(p.week_number) if p.week_number else None
    roadmap = build_roadmap(plans)

    # Group yearly plans by month (4 weeks per month approx)
    yearly_by_month = {}
    for yp in yearly_plans:
        month_num = ((yp.week_number or 1) - 1) // 4 + 1
        month_num = min(month_num, 13)
        yearly_by_month.setdefault(month_num, []).append(yp)
    yearly_months = sorted(yearly_by_month.items())
    yearly_batch_id = yearly_plans[0].batch_id if yearly_plans else ''

    # Verdict hanya dihitung untuk konten yang sudah punya data views
    measured = [p for p in plans if p.views > 0]
    tracker_counts = {
        'WINNING': sum(1 for p in measured if p.verdict == 'WINNING'),
        'GOOD': sum(1 for p in measured if p.verdict == 'GOOD'),
        'OPTIMASI': sum(1 for p in measured if p.verdict == 'OPTIMASI'),
        'STOP': sum(1 for p in measured if p.verdict == 'STOP'),
    }
    tracker_summary = {
        'total': len(plans),
        'posted': len(measured),
        'unposted': len(plans) - len(measured),
        **tracker_counts,
    }
    posted_views = [p.views for p in measured]
    avg_plan_views = int(round(sum(posted_views) / len(posted_views))) if posted_views else 0

    # Strip emojis from user/admin text for strict zero-emoji guarantee
    for ad in all_ads:
        ad.ad_title = strip_emojis(ad.ad_title)
        ad.ai_hook = strip_emojis(ad.ai_hook)
        ad.ai_pain_point = strip_emojis(ad.ai_pain_point)
        ad.ai_desire = strip_emojis(ad.ai_desire)
        ad.ai_copywriting = strip_emojis(ad.ai_copywriting)
        ad.ai_marketing_angle = strip_emojis(ad.ai_marketing_angle)
        ad.ai_cta = strip_emojis(ad.ai_cta)
        ad.ai_creative_strategy = strip_emojis(ad.ai_creative_strategy)
        ad.ai_landing_page_analysis = strip_emojis(ad.ai_landing_page_analysis)
        ad.ai_similar_ad_concept = strip_emojis(ad.ai_similar_ad_concept)

    admin_gen_state = None
    admin_comp_state = None
    if is_admin:
        admin_gen_state = _generation_state(active_tenant.id)
        admin_gen_state['created_so_far'] = len(yearly_plans)
        admin_comp_state = _competitor_state(active_tenant.id)
        admin_comp_state['total_ads'] = len(all_ads)

    # Klasifikasi Competitor Research per Brand/Advertiser
    comp_map = {}
    for ad in all_ads:
        key = (ad.advertiser_name or 'Kompetitor').strip()
        entry = comp_map.setdefault(key, {
            'advertiser_name': key,
            'brand_domain': ad.brand_domain or '',
            'ad_count': 0,
            'platforms': set(),
            'scores': [],
            'max_active_days': 0,
            'trending_count': 0,
        })
        if not entry['brand_domain'] and ad.brand_domain:
            entry['brand_domain'] = ad.brand_domain
        entry['ad_count'] += 1
        entry['platforms'].add(ad.get_platform_display())
        entry['scores'].append(ad.product_opportunity_score or 0)
        entry['max_active_days'] = max(entry['max_active_days'], ad.active_days or 0)
        if ad.is_trending:
            entry['trending_count'] += 1
    competitor_groups = [
        {
            'advertiser_name': g['advertiser_name'],
            'brand_domain': g['brand_domain'],
            'ad_count': g['ad_count'],
            'platforms': sorted(g['platforms']),
            'avg_score': int(round(sum(g['scores']) / len(g['scores']))) if g['scores'] else 0,
            'max_active_days': g['max_active_days'],
            'trending_count': g['trending_count'],
        }
        for g in comp_map.values()
    ]
    competitor_groups.sort(key=lambda g: (-g['ad_count'], -g['avg_score']))

    context = {
        'active_tenant': active_tenant,
        'accessible_tenants': accessible_tenants,
        'is_admin': is_admin,
        'user_role': get_user_role(request.user),
        'active_tab': tab,
        'toolkit_profile': toolkit_profile,
        'all_ads': all_ads,
        'filtered_ads': filtered_ads,
        'trending_ads': trending_ads,
        'product_research_ads': product_research_ads,
        'saved_collections': saved_collections,
        'overview': {
            'total_ads': len(all_ads),
            'trending_count': sum(1 for a in all_ads if a.is_trending),
            'active_advertisers': len(advertiser_counts),
            'new_creatives': sum(a.creative_variations for a in all_ads),
            'platform_distribution': [
                {'platform': k, 'count': v} for k, v in platform_counts.most_common()
            ],
            'top_niches': [{'niche': k, 'count': v} for k, v in niche_counts.most_common(5)],
            'top_advertisers': [{'name': k, 'count': v} for k, v in advertiser_counts.most_common(5)],
        },
        'plans': plans,
        'tracker_counts': tracker_counts,
        'tracker_summary': tracker_summary,
        'avg_plan_views': avg_plan_views,
        'platform_filter': platform_filter,
        'format_filter': format_filter,
        'status_filter': status_filter,
        'period_filter': period_filter,
        'niche_filter': niche_filter,
        'competitor_q': competitor_q,
        'ad_platform_choices': AdSpyItem.PLATFORM_CHOICES,
        'ad_format_choices': AdSpyItem.FORMAT_CHOICES,
        'ad_status_choices': AdSpyItem.STATUS_CHOICES,
        'ad_period_choices': AdSpyItem.PERIOD_CHOICES,
        'plan_funnel_choices': ToolkitContentPlan.FUNNEL_CHOICES,
        'plan_status_choices': ToolkitContentPlan.STATUS_CHOICES,
        'plan_verdict_choices': ToolkitContentPlan.VERDICT_CHOICES,
        'hook_bank': HOOK_BANK_TEMPLATES,
        'idea_bank': IDEA_BANK_TEMPLATES,
        'cta_bank': CTA_CTV_TEMPLATES,
        'glossary_terms': GLOSSARY_TERMS,
        'yearly_plans': yearly_plans,
        'roadmap': roadmap,
        'generation_state': admin_gen_state,
        'competitor_groups': competitor_groups,
        'competitor_steps': COMPETITOR_STEPS,
        'competitor_state': admin_comp_state,
        'yearly_months': yearly_months,
        'yearly_batch_id': yearly_batch_id,
        'yearly_total': len(yearly_plans),
    }
    return render(request, 'portal/toolkit_dashboard.html', context)


# ==============================================================================
# ADMIN-ONLY ANALYSIS ENDPOINTS (OTOMATIS & MANUAL)
# ==============================================================================

@login_required(login_url='/login/')
@require_POST
def toolkit_profile_update_view(request):
    active_tenant, _, _, forbidden_res = _resolve_toolkit_tenant(request, require_admin=True)
    if forbidden_res:
        return forbidden_res

    action = (request.POST.get('action') or 'manual').strip().lower()
    if action == 'auto_analyze':
        auto_analyze_toolkit_profile(active_tenant, user=request.user)
        messages.success(
            request,
            f"Analisis Otomatis Ikigai & Audience Profile untuk {active_tenant.company_name} berhasil diperbarui."
        )
        return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=toolkit")

    profile, _ = ContentToolkitProfile.objects.get_or_create(tenant=active_tenant)
    for list_field in ('ikigai_love', 'ikigai_skill', 'ikigai_world_needs', 'ikigai_paid_for'):
        raw_lines = (request.POST.get(list_field) or '').splitlines()
        cleaned = [strip_emojis(line.strip()) for line in raw_lines if line.strip()]
        if list_field in request.POST:
            setattr(profile, list_field, cleaned)

    text_fields = (
        'niche_final', 'core_value', 'bio_formula', 'persona_name', 'age_range',
        'gender_focus', 'location_focus', 'occupation', 'income_range',
        'primary_platforms', 'active_hours', 'pain_points', 'desires', 'fears',
        'language_style', 'buying_triggers', 'persona_statement', 'analysis_notes',
    )
    for f in text_fields:
        if f in request.POST:
            setattr(profile, f, strip_emojis((request.POST.get(f) or '').strip()))

    profile.analysis_mode = 'MANUAL'
    profile.is_published_to_client = request.POST.get('is_published_to_client', 'on') in ('on', 'true', '1', 'yes')
    profile.last_analyzed_by = request.user
    profile.last_analyzed_at = timezone.now()
    profile.save()

    messages.success(request, f"Analisis Manual Toolkit ({active_tenant.company_name}) berhasil disimpan.")
    return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=toolkit")


@login_required(login_url='/login/')
@require_POST
def toolkit_ad_save_view(request):
    active_tenant, _, _, forbidden_res = _resolve_toolkit_tenant(request, require_admin=True)
    if forbidden_res:
        return forbidden_res

    ad_id = request.POST.get('ad_id')
    if ad_id:
        ad_item = get_object_or_404(AdSpyItem, pk=ad_id, tenant=active_tenant)
    else:
        ad_item = AdSpyItem(tenant=active_tenant)

    ad_item.platform = (request.POST.get('platform') or ad_item.platform or 'META').strip().upper()
    ad_item.country = strip_emojis((request.POST.get('country') or ad_item.country or 'Indonesia').strip())[:80]
    ad_item.niche = strip_emojis((request.POST.get('niche') or ad_item.niche or 'Health').strip())[:80]
    ad_item.ad_format = (request.POST.get('ad_format') or ad_item.ad_format or 'VIDEO').strip().upper()
    ad_item.status = (request.POST.get('status') or ad_item.status or 'ACTIVE').strip().upper()
    ad_item.period_bucket = (request.POST.get('period_bucket') or ad_item.period_bucket or '7D').strip().upper()
    ad_item.is_trending = request.POST.get('is_trending') in ('on', 'true', '1', 'yes')

    ad_item.advertiser_name = strip_emojis((request.POST.get('advertiser_name') or ad_item.advertiser_name or 'Kompetitor').strip())
    ad_item.brand_domain = (request.POST.get('brand_domain') or ad_item.brand_domain or '').strip()[:180]
    ad_item.ad_title = strip_emojis((request.POST.get('ad_title') or ad_item.ad_title or 'Iklan Riset').strip())
    ad_item.product_name = strip_emojis((request.POST.get('product_name') or ad_item.product_name or '').strip())[:180]
    ad_item.landing_page_url = (request.POST.get('landing_page_url') or ad_item.landing_page_url or '').strip()[:500]

    for int_field, default_v in (('active_days', 14), ('creative_variations', 3), ('cta_count', 1)):
        raw_val = request.POST.get(int_field)
        if raw_val not in (None, ''):
            try:
                setattr(ad_item, int_field, max(0, int(raw_val)))
            except ValueError:
                setattr(ad_item, int_field, default_v)

    raw_eng = request.POST.get('engagement_score')
    if raw_eng not in (None, ''):
        try:
            ad_item.engagement_score = max(0.0, min(100.0, float(raw_eng)))
        except ValueError:
            pass

    ad_item.is_published_to_client = request.POST.get('is_published_to_client', 'on') in ('on', 'true', '1', 'yes')

    action = (request.POST.get('action') or 'auto_analyze').strip().lower()
    if action == 'auto_analyze':
        ad_item.product_opportunity_score = ad_item.compute_opportunity_score()
        auto_analyze_ad_spy_item(ad_item, active_tenant, user=request.user)
        messages.success(request, f"Iklan '{ad_item.ad_title}' berhasil dianalisis otomatis oleh AI Ad Analyzer.")
    else:
        for field in (
            'ai_hook', 'ai_pain_point', 'ai_desire', 'ai_copywriting',
            'ai_marketing_angle', 'ai_cta', 'ai_creative_strategy',
            'ai_landing_page_analysis', 'ai_similar_ad_concept',
        ):
            if field in request.POST:
                setattr(ad_item, field, strip_emojis((request.POST.get(field) or '').strip()))
        ad_item.product_opportunity_score = ad_item.compute_opportunity_score()
        ad_item.analysis_source = 'MANUAL_ADMIN'
        ad_item.analyzed_by = request.user
        ad_item.save()
        messages.success(request, f"Analisis manual iklan '{ad_item.ad_title}' berhasil disimpan.")

    return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=explorer")


@login_required(login_url='/login/')
@require_POST
def toolkit_tracker_save_view(request):
    active_tenant, _, _, forbidden_res = _resolve_toolkit_tenant(request, require_admin=True)
    if forbidden_res:
        return forbidden_res

    action = (request.POST.get('action') or 'save').strip().lower()
    if action == 'recompute_verdicts':
        summary = recompute_tracker_verdicts(active_tenant)
        messages.success(
            request,
            f"Verdict Performance Tracker dihitung ulang ({summary['total_plans']} konten, rata-rata {summary['avg_views']} views)."
        )
        return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=toolkit")

    plan_id = request.POST.get('plan_id')
    if plan_id:
        plan = get_object_or_404(ToolkitContentPlan, pk=plan_id, tenant=active_tenant)
    else:
        plan = ToolkitContentPlan(tenant=active_tenant)

    plan.funnel_layer = (request.POST.get('funnel_layer') or plan.funnel_layer or 'ENGAGEMENT').strip().upper()
    plan.topic = strip_emojis((request.POST.get('topic') or plan.topic or 'Topik Konten').strip())[:255]
    plan.platform = strip_emojis((request.POST.get('platform') or plan.platform or 'IG + TikTok').strip())[:50]
    plan.format_type = strip_emojis((request.POST.get('format_type') or plan.format_type or 'Reels').strip())[:40]
    plan.status = (request.POST.get('status') or plan.status or 'IDE').strip().upper()
    plan.hook_text = strip_emojis((request.POST.get('hook_text') or plan.hook_text or '').strip())
    plan.tension_text = strip_emojis((request.POST.get('tension_text') or plan.tension_text or '').strip())
    plan.payoff_text = strip_emojis((request.POST.get('payoff_text') or plan.payoff_text or '').strip())
    plan.ctv_text = strip_emojis((request.POST.get('ctv_text') or plan.ctv_text or '').strip())
    plan.learning_notes = strip_emojis((request.POST.get('learning_notes') or plan.learning_notes or '').strip())

    for metric in ('views', 'likes', 'comments', 'shares', 'saves'):
        raw_m = request.POST.get(metric)
        if raw_m not in (None, ''):
            try:
                setattr(plan, metric, max(0, int(raw_m)))
            except ValueError:
                pass

    manual_verdict = (request.POST.get('verdict') or '').strip().upper()
    if manual_verdict in ('WINNING', 'GOOD', 'OPTIMASI', 'STOP') and request.POST.get('verdict_override') in ('on', 'true', '1', 'yes'):
        plan.verdict = manual_verdict
        plan.verdict_override = True
    plan.is_published_to_client = request.POST.get('is_published_to_client', 'on') in ('on', 'true', '1', 'yes')
    plan.save()

    if not plan.verdict_override:
        recompute_tracker_verdicts(active_tenant)

    messages.success(request, f"Rencana & Performance Tracker '{plan.topic}' berhasil disimpan.")
    return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=toolkit")


# ==============================================================================
# YEARLY CONTENT PLAN — GENERATE, RE-GENERATE, DELETE
# ==============================================================================

@login_required(login_url='/login/')
@require_POST
def toolkit_yearly_generate_view(request):
    """Admin generates a full 52-week (156-item) content plan via AI."""
    active_tenant, _, _, forbidden_res = _resolve_toolkit_tenant(request, require_admin=True)
    if forbidden_res:
        return forbidden_res

    # Check if already running first so re-submit attaches instead of failing
    current_state = _generation_state(active_tenant.id)
    wants_json = request.headers.get('X-Requested-With') == 'fetch'
    if current_state['status'] == 'running':
        current_state['created_so_far'] = ToolkitContentPlan.objects.filter(tenant=active_tenant).exclude(batch_id='').count()
        if wants_json:
            return JsonResponse({'ok': True, 'started': False, 'state': current_state})
        return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=toolkit")

    # Check if a batch already exists — prevent duplicates
    existing = ToolkitContentPlan.objects.filter(tenant=active_tenant).exclude(batch_id='').exists()
    if existing:
        if wants_json:
            return JsonResponse({'ok': False, 'error': 'Content Plan 1 Tahun sudah ada. Hapus dahulu sebelum generate ulang.'}, status=409)
        messages.warning(
            request,
            "Content Plan 1 Tahun sudah ada. Hapus batch lama terlebih dahulu sebelum generate ulang."
        )
        return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=yearly")

    started = _start_generation(active_tenant, request.user)
    if wants_json:
        return JsonResponse({'ok': True, 'started': started, 'state': _generation_state(active_tenant.id)})
    messages.info(request, "Generate Content Plan 1 Tahun sedang berjalan di latar belakang.")
    return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=yearly")


@login_required(login_url='/login/')
def toolkit_yearly_progress_view(request):
    """Polling endpoint: progres peta jalan saat generate berjalan."""
    active_tenant, _, _, forbidden_res = _resolve_toolkit_tenant(request, require_admin=True)
    if forbidden_res:
        return forbidden_res
    state = _generation_state(active_tenant.id)
    state['created_so_far'] = ToolkitContentPlan.objects.filter(tenant=active_tenant).exclude(batch_id='').count()
    return JsonResponse(state)


@login_required(login_url='/login/')
@require_POST
def toolkit_yearly_regenerate_week_view(request):
    """Admin re-generates content for a specific week in an existing batch."""
    active_tenant, _, _, forbidden_res = _resolve_toolkit_tenant(request, require_admin=True)
    if forbidden_res:
        return forbidden_res

    batch_id = (request.POST.get('batch_id') or '').strip()
    week_number = int(request.POST.get('week_number', 0))
    if not batch_id or not (1 <= week_number <= 52):
        messages.error(request, "Parameter batch_id atau week_number tidak valid.")
        return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=yearly")

    summary = regenerate_week_content(
        tenant=active_tenant, batch_id=batch_id, week_number=week_number, user=request.user,
    )
    messages.success(
        request,
        f"Minggu {week_number} berhasil di-regenerate: {summary['deleted']} dihapus, {summary['created']} dibuat ulang."
    )
    return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=yearly")


@login_required(login_url='/login/')
@require_POST
def toolkit_yearly_delete_view(request):
    """Admin deletes an entire yearly content plan batch."""
    active_tenant, _, _, forbidden_res = _resolve_toolkit_tenant(request, require_admin=True)
    if forbidden_res:
        return forbidden_res

    batch_id = (request.POST.get('batch_id') or '').strip()
    if not batch_id:
        messages.error(request, "Batch ID tidak ditemukan.")
        return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=yearly")

    deleted = delete_yearly_batch(tenant=active_tenant, batch_id=batch_id)
    with _GEN_LOCK:
        _GEN_STATE[active_tenant.id] = _fresh_state()
    messages.success(request, f"Content Plan 1 Tahun ({deleted} konten) berhasil dihapus.")
    return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=yearly")


# ==============================================================================
# COMPETITOR RESEARCH AI — GENERATE & PROGRESS
# ==============================================================================

@login_required(login_url='/login/')
@require_POST
def toolkit_competitor_generate_view(request):
    """Admin generates AI Competitor Research based on Tenant Ikigai & ICP."""
    active_tenant, _, _, forbidden_res = _resolve_toolkit_tenant(request, require_admin=True)
    if forbidden_res:
        return forbidden_res

    current = _competitor_state(active_tenant.id)
    wants_json = request.headers.get('X-Requested-With') == 'fetch'
    if current['status'] == 'running':
        current['total_ads'] = AdSpyItem.objects.filter(tenant=active_tenant).count()
        if wants_json:
            return JsonResponse({'ok': True, 'started': False, 'state': current})
        return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=competitor")

    started = _start_competitor_generation(active_tenant, request.user)

    if wants_json:
        state = _competitor_state(active_tenant.id)
        state['total_ads'] = AdSpyItem.objects.filter(tenant=active_tenant).count()
        return JsonResponse({'ok': True, 'started': started, 'state': state})
    messages.info(request, "Riset Kompetitor AI sedang berjalan di latar belakang.")
    return redirect(f"/dashboard/toolkit/?tenant={active_tenant.slug}&tab=competitor")


@login_required(login_url='/login/')
def toolkit_competitor_progress_view(request):
    """Polling endpoint: progres riset kompetitor AI."""
    active_tenant, _, _, forbidden_res = _resolve_toolkit_tenant(request, require_admin=True)
    if forbidden_res:
        return forbidden_res
    state = _competitor_state(active_tenant.id)
    state['total_ads'] = AdSpyItem.objects.filter(tenant=active_tenant).count()
    return JsonResponse(state)


# ==============================================================================
# CLIENT & ADMIN INTERACTIVE API ENDPOINTS
# ==============================================================================

class AdSpyAnalyzeAPIView(APIView):
    """
    POST /api/v1/toolkit/ads/<ad_id>/analyze/
    Membedah iklan atau men-generate konsep iklan serupa (Generate Similar Ad).
    """
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]

    def post(self, request, ad_id: int, *args, **kwargs):
        ad_item = get_object_or_404(AdSpyItem, pk=ad_id)
        is_admin = is_internal_mdt_user(request.user)
        user_tenant = getattr(getattr(request.user, 'profile', None), 'tenant', None)

        if not is_admin:
            if not user_tenant or user_tenant.id != ad_item.tenant_id or not ad_item.is_published_to_client:
                return Response(
                    {'ok': False, 'error': 'Akses ditolak (HTTP 403): Iklan ini milik tenant lain.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        mode = str((request.data or {}).get('mode') or 'similar').strip().lower()
        if mode == 'full' and not is_admin:
            return Response(
                {'ok': False, 'error': 'Akses ditolak (HTTP 403): Analisis ulang penuh hanya untuk Admin.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        if mode == 'full' and is_admin:
            auto_analyze_ad_spy_item(ad_item, ad_item.tenant, user=request.user)
        else:
            ad_item.ai_similar_ad_concept = generate_similar_ad_concept(ad_item, ad_item.tenant)
            ad_item.save(update_fields=['ai_similar_ad_concept', 'updated_at'])

        return Response({
            'ok': True,
            'ad_id': ad_item.id,
            'ai_hook': ad_item.ai_hook,
            'ai_pain_point': ad_item.ai_pain_point,
            'ai_desire': ad_item.ai_desire,
            'ai_copywriting': ad_item.ai_copywriting,
            'ai_marketing_angle': ad_item.ai_marketing_angle,
            'ai_cta': ad_item.ai_cta,
            'ai_creative_strategy': ad_item.ai_creative_strategy,
            'ai_landing_page_analysis': ad_item.ai_landing_page_analysis,
            'ai_similar_ad_concept': ad_item.ai_similar_ad_concept,
            'product_opportunity_score': ad_item.product_opportunity_score,
        })


class AdSpyToggleCollectionAPIView(APIView):
    """
    POST /api/v1/toolkit/ads/<ad_id>/toggle-collection/
    Menyimpan/menghapus iklan dari My Collections (terisolasi per Tenant).
    """
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]

    def post(self, request, ad_id: int, *args, **kwargs):
        ad_item = get_object_or_404(AdSpyItem, pk=ad_id)
        is_admin = is_internal_mdt_user(request.user)
        user_tenant = getattr(getattr(request.user, 'profile', None), 'tenant', None)

        if not is_admin and (not user_tenant or user_tenant.id != ad_item.tenant_id):
            return Response(
                {'ok': False, 'error': 'Akses ditolak (HTTP 403).'},
                status=status.HTTP_403_FORBIDDEN,
            )

        ad_item.is_saved_collection = not ad_item.is_saved_collection
        ad_item.save(update_fields=['is_saved_collection', 'updated_at'])
        return Response({'ok': True, 'ad_id': ad_item.id, 'is_saved_collection': ad_item.is_saved_collection})


# ==============================================================================
# PRINT & CSV REPORTS
# ==============================================================================

@login_required(login_url='/login/')
def toolkit_report_print_view(request):
    active_tenant, _, is_admin, forbidden_res = _resolve_toolkit_tenant(request)
    if forbidden_res:
        return forbidden_res

    toolkit_profile, _ = ContentToolkitProfile.objects.get_or_create(tenant=active_tenant)
    ads_qs = AdSpyItem.objects.filter(tenant=active_tenant)
    plans_qs = ToolkitContentPlan.objects.filter(tenant=active_tenant)
    if not is_admin:
        ads_qs = ads_qs.filter(is_published_to_client=True)
        plans_qs = plans_qs.filter(is_published_to_client=True)

    return render(request, 'portal/toolkit_report_print.html', {
        'tenant': active_tenant,
        'profile': toolkit_profile,
        'ads': list(ads_qs[:20]),
        'plans': list(plans_qs[:20]),
        'generated_at': timezone.localtime(timezone.now()),
    })


@login_required(login_url='/login/')
def toolkit_report_csv_view(request):
    active_tenant, _, is_admin, forbidden_res = _resolve_toolkit_tenant(request)
    if forbidden_res:
        return forbidden_res

    ads_qs = AdSpyItem.objects.filter(tenant=active_tenant)
    plans_qs = ToolkitContentPlan.objects.filter(tenant=active_tenant)
    if not is_admin:
        ads_qs = ads_qs.filter(is_published_to_client=True)
        plans_qs = plans_qs.filter(is_published_to_client=True)

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="content_toolkit_adspy_{active_tenant.slug}.csv"'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(['THE ULTIMATE CONTENT TOOLKIT & ADSPY INTELLIGENCE REPORT', _safe_csv_cell(active_tenant.company_name)])
    writer.writerow([])
    writer.writerow(['=== ADSPY INTELLIGENCE & PRODUCT RESEARCH ==='])
    writer.writerow(['Platform', 'Advertiser', 'Judul Iklan', 'Niche', 'Format', 'Status', 'Hari Aktif', 'Variasi', 'Opportunity Score', 'Hook AI', 'Angle'])
    for ad in ads_qs:
        writer.writerow([
            _safe_csv_cell(ad.platform),
            _safe_csv_cell(ad.advertiser_name),
            _safe_csv_cell(ad.ad_title),
            _safe_csv_cell(ad.niche),
            _safe_csv_cell(ad.ad_format),
            _safe_csv_cell(ad.status),
            ad.active_days,
            ad.creative_variations,
            ad.product_opportunity_score,
            _safe_csv_cell(ad.ai_hook),
            _safe_csv_cell(ad.ai_marketing_angle),
        ])
    writer.writerow([])
    writer.writerow(['=== PERFORMANCE TRACKER (BCP TOOLKIT) ==='])
    writer.writerow(['Funnel', 'Topik', 'Platform', 'Format', 'Status', 'Views', 'Likes', 'Comments', 'Shares', 'Saves', 'Save Rate %', 'Verdict'])
    for p in plans_qs:
        writer.writerow([
            _safe_csv_cell(p.funnel_layer),
            _safe_csv_cell(p.topic),
            _safe_csv_cell(p.platform),
            _safe_csv_cell(p.format_type),
            _safe_csv_cell(p.status),
            p.views,
            p.likes,
            p.comments,
            p.shares,
            p.saves,
            p.save_rate_pct,
            _safe_csv_cell(p.verdict),
        ])
    return response
