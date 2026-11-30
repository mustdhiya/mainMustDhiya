"""
Socify F10 AI Strategist & Script Generator Service.

Provides:
- Content Performance Evaluator classifying tenant ContentItems into
  `top_performer`, `average`, and `underperformer` and upserting
  `BrandInsightMemory` records via direct Django ORM queries (zero M2 coupling).
- Performance-Grounded RAG Script & Idea Generator combining Tenant Business DNA
  with BrandInsightMemory, using optional external LLM via Python stdlib
  `urllib.request` or deterministic offline local RAG fallback.
- Strict recursive zero-emoji enforcement across all stored and returned text.
"""

from decimal import Decimal
import http.client
import json
import logging
import math
import os
import re
import urllib.error
import urllib.request

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Prefetch, Sum
from django.db.models.functions import Coalesce

from .ai_gateway import call_gemini_generate_content, get_gemini_api_keys
from ..models import (
    AttributionEvent,
    BrandInsightMemory,
    ContentItem,
    ContentMetricsSnapshot,
)

logger = logging.getLogger(__name__)

EMOJI_DISALLOWED_RE = re.compile(
    r'[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0E\uFE0F\u200D\u20E3]'
)

VALID_PLATFORMS = {key: label for key, label in ContentItem.PLATFORM_CHOICES}
VALID_PILLARS = {key: label for key, label in ContentItem.PILLAR_CHOICES}
VALID_FORMATS = {key: label for key, label in ContentItem.FORMAT_CHOICES}
DEFAULT_LLM_TIMEOUT_SEC = 12.0


class StrategistValidationError(Exception):
    """Raised when strategist evaluate or generate parameters fail validation."""

    def __init__(self, detail: str, errors=None):
        super().__init__(detail)
        self.detail = detail
        self.errors = errors


def strip_emojis(text: str) -> str:
    if text is None:
        return ''
    cleaned = EMOJI_DISALLOWED_RE.sub('', str(text))
    lines = [re.sub(r'[ \t]{2,}', ' ', line).strip() for line in cleaned.splitlines()]
    return '\n'.join(lines).strip()


def sanitize_payload_emojis(value):
    if isinstance(value, str):
        return strip_emojis(value)
    if isinstance(value, list):
        return [sanitize_payload_emojis(item) for item in value]
    if isinstance(value, tuple):
        return [sanitize_payload_emojis(item) for item in value]
    if isinstance(value, dict):
        return {
            (strip_emojis(k) if isinstance(k, str) else k): sanitize_payload_emojis(v)
            for k, v in value.items()
        }
    return value


def _get_config_value(key: str, default: str = '') -> str:
    val = getattr(settings, key, None)
    if val is None or str(val).strip() == '':
        val = os.environ.get(key, default)
    return str(val or default).strip()


def _percentile(sorted_values: list, pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    idx = (len(sorted_values) - 1) * pct
    low = int(math.floor(idx))
    high = int(math.ceil(idx))
    if low == high:
        return float(sorted_values[low])
    frac = idx - low
    return float(sorted_values[low]) * (1.0 - frac) + float(sorted_values[high]) * frac


def _compute_roi_score(
    views: int,
    engagement_rate_pct: float,
    wa_lead: int,
    meeting_booked: int,
    closed_won: int,
) -> float:
    leads = wa_lead + meeting_booked
    closing_rate = (closed_won / leads * 100.0) if leads > 0 else 0.0
    roi = (
        min(100.0, engagement_rate_pct * 2.0) * 0.25
        + min(100.0, (leads / max(views, 1)) * 1000.0) * 0.35
        + (closed_won * 25.0 if leads == 0 else closing_rate * 0.40)
    )
    return round(roi, 2)


def _classify_item(entry: dict, peer_count: int, p30: float) -> str:
    views = entry['views']
    er = entry['engagement_rate_pct']
    retention_3s = entry['retention_3s_pct']
    leads = entry['leads']
    closed_won = entry['closed_won']
    roi = entry['roi_score']
    perf_index = entry['perf_index']

    if closed_won >= 1 and roi >= 20.0:
        return 'top_performer'
    if leads >= 2 and roi >= 15.0:
        return 'top_performer'
    if er >= 6.0 and views >= 1000:
        if peer_count >= 3 and perf_index <= p30 and roi < 5.0:
            pass
        else:
            return 'top_performer'

    if closed_won == 0 and leads == 0:
        if roi < 1.5 and er < 2.0:
            return 'underperformer'
        if retention_3s > 0.0 and retention_3s < 25.0 and er < 3.0:
            return 'underperformer'
        if peer_count >= 3 and perf_index <= p30 and er < 3.5 and roi < 5.0:
            return 'underperformer'

    return 'average'


def _build_memory_texts(item: ContentItem, entry: dict, tier: str) -> tuple:
    raw_hook = strip_emojis(item.hook_text or item.display_title or 'Konten Operasional')
    hook_pattern = f"[{item.platform}/{item.content_pillar}] {raw_hook}"[:255]
    title_clean = strip_emojis(item.display_title)

    summary = (
        f"Konten '{title_clean}' ({item.get_platform_display()} / {item.get_content_pillar_display()}) "
        f"mencapai {entry['views']} views, engagement rate {entry['engagement_rate_pct']}%, "
        f"{entry['leads']} leads, dan {entry['closed_won']} closing "
        f"(ROI Score {entry['roi_score']}). "
    )

    if tier == 'top_performer':
        summary += 'Masuk kategori Top Performer karena konversi funnel atau resonansi audiens di atas rata-rata.'
        action = (
            f"Replikasi struktur hook '{raw_hook[:90]}' pada pilar {item.get_content_pillar_display()} "
            f"dengan format {item.get_format_display()} dan pertahankan CTA konversi langsung."
        )
    elif tier == 'underperformer':
        summary += 'Masuk kategori Underperformer karena rasio interaksi dan konversi funnel masih rendah.'
        action = (
            f"Perkuat 3 detik pertama hook pada topik '{title_clean[:80]}', "
            'hindari narasi promosi datar tanpa konteks masalah audiens, dan uji variasi CTA konsultasi.'
        )
    else:
        summary += 'Masuk kategori Average dengan performa stabil namun berpotensi ditingkatkan pada tahap hook dan CTA.'
        action = (
            f"Lakukan A/B test pada kalimat pembuka dan tambahkan bukti klinis atau studi kasus untuk konten '{title_clean[:80]}'."
        )

    return strip_emojis(hook_pattern)[:255], strip_emojis(summary), strip_emojis(action)


def evaluate_tenant_performance(tenant, content_ids=None) -> dict:
    queryset = ContentItem.objects.filter(tenant=tenant).prefetch_related(
        Prefetch(
            'snapshots',
            queryset=ContentMetricsSnapshot.objects.order_by('recorded_at', 'id'),
        )
    )
    if content_ids is not None:
        queryset = queryset.filter(id__in=content_ids)

    items = list(queryset.order_by('id'))
    if not items:
        return {
            'tenant_slug': tenant.slug,
            'evaluated_count': 0,
            'skipped_count': 0,
            'tier_counts': {'top_performer': 0, 'average': 0, 'underperformer': 0},
            'results': [],
        }

    item_ids = [item.id for item in items]
    attr_rows = (
        AttributionEvent.objects
        .filter(tenant=tenant, content_id__in=item_ids)
        .values('content_id', 'event_type')
        .annotate(
            cnt=Count('id'),
            total_deal=Coalesce(Sum('deal_value'), Decimal('0')),
        )
    )

    attr_map = {}
    for row in attr_rows:
        cid = row['content_id']
        bucket = attr_map.setdefault(
            cid,
            {'click': 0, 'wa_lead': 0, 'meeting_booked': 0, 'closed_won': 0, 'total_deal_value': Decimal('0')},
        )
        evt = row['event_type']
        if evt in bucket:
            bucket[evt] += int(row['cnt'] or 0)
        if evt == 'closed_won':
            bucket['total_deal_value'] += row['total_deal'] or Decimal('0')

    scored_entries = []
    skipped_count = 0

    for item in items:
        snapshots = list(item.snapshots.all())
        events = attr_map.get(item.id)
        has_events = bool(events and sum(events[k] for k in ('click', 'wa_lead', 'meeting_booked', 'closed_won')) > 0)
        if not snapshots and not has_events:
            skipped_count += 1
            continue

        latest = snapshots[-1] if snapshots else None
        views = int(latest.views) if latest else 0
        likes = int(latest.likes) if latest else 0
        comments = int(latest.comments) if latest else 0
        shares = int(latest.shares) if latest else 0
        saves = int(latest.saves) if latest else 0
        engagement = likes + comments + shares + saves
        engagement_rate_pct = round((engagement / views) * 100.0, 2) if views > 0 else 0.0
        retention_3s_pct = round(float(latest.retention_3s_pct or 0.0), 2) if latest else 0.0
        avg_watch_time_sec = round(float(latest.avg_watch_time_sec or 0.0), 2) if latest else 0.0

        ev = events or {'click': 0, 'wa_lead': 0, 'meeting_booked': 0, 'closed_won': 0, 'total_deal_value': Decimal('0')}
        clicks = ev['click']
        wa_lead = ev['wa_lead']
        meeting_booked = ev['meeting_booked']
        closed_won = ev['closed_won']
        leads = wa_lead + meeting_booked
        roi_score = _compute_roi_score(views, engagement_rate_pct, wa_lead, meeting_booked, closed_won)
        perf_index = round(roi_score * 0.65 + min(100.0, engagement_rate_pct * 8.0) * 0.35, 2)

        scored_entries.append({
            'item': item,
            'views': views,
            'likes': likes,
            'comments': comments,
            'shares': shares,
            'saves': saves,
            'engagement': engagement,
            'engagement_rate_pct': engagement_rate_pct,
            'retention_3s_pct': retention_3s_pct,
            'avg_watch_time_sec': avg_watch_time_sec,
            'clicks': clicks,
            'wa_lead': wa_lead,
            'meeting_booked': meeting_booked,
            'leads': leads,
            'closed_won': closed_won,
            'total_deal_value': float(ev['total_deal_value']),
            'roi_score': roi_score,
            'perf_index': perf_index,
        })

    if not scored_entries:
        return {
            'tenant_slug': tenant.slug,
            'evaluated_count': 0,
            'skipped_count': skipped_count,
            'tier_counts': {'top_performer': 0, 'average': 0, 'underperformer': 0},
            'results': [],
        }

    sorted_indices = sorted(entry['perf_index'] for entry in scored_entries)
    p30 = _percentile(sorted_indices, 0.30)
    peer_count = len(scored_entries)

    tier_counts = {'top_performer': 0, 'average': 0, 'underperformer': 0}
    results = []

    with transaction.atomic():
        for entry in scored_entries:
            item = entry['item']
            tier = _classify_item(entry, peer_count=peer_count, p30=p30)
            tier_counts[tier] += 1

            hook_pattern, insight_summary, recommended_action = _build_memory_texts(item, entry, tier)
            metrics_snapshot_json = sanitize_payload_emojis({
                'views': entry['views'],
                'likes': entry['likes'],
                'comments': entry['comments'],
                'shares': entry['shares'],
                'saves': entry['saves'],
                'engagement': entry['engagement'],
                'engagement_rate_pct': entry['engagement_rate_pct'],
                'retention_3s_pct': entry['retention_3s_pct'],
                'avg_watch_time_sec': entry['avg_watch_time_sec'],
                'clicks': entry['clicks'],
                'wa_lead': entry['wa_lead'],
                'meeting_booked': entry['meeting_booked'],
                'leads': entry['leads'],
                'closed_won': entry['closed_won'],
                'total_deal_value': entry['total_deal_value'],
                'roi_score': entry['roi_score'],
                'perf_index': entry['perf_index'],
            })

            existing = (
                BrandInsightMemory.objects
                .filter(tenant=tenant, content=item)
                .order_by('-created_at', '-id')
                .first()
            )
            if existing is None:
                mem = BrandInsightMemory(
                    tenant=tenant,
                    content=item,
                    performance_tier=tier,
                    engagement_rate_pct=entry['engagement_rate_pct'],
                    roi_score=entry['roi_score'],
                    insight_summary=insight_summary,
                    hook_pattern=hook_pattern,
                    recommended_action=recommended_action,
                    metrics_snapshot_json=metrics_snapshot_json,
                )
            else:
                mem = existing
                mem.performance_tier = tier
                mem.engagement_rate_pct = entry['engagement_rate_pct']
                mem.roi_score = entry['roi_score']
                mem.insight_summary = insight_summary
                mem.hook_pattern = hook_pattern
                mem.recommended_action = recommended_action
                mem.metrics_snapshot_json = metrics_snapshot_json

            mem.full_clean()
            mem.save()

            results.append({
                'memory_id': mem.id,
                'content_id': item.id,
                'content_title': strip_emojis(item.display_title),
                'platform': item.platform,
                'content_pillar': item.content_pillar,
                'performance_tier': mem.performance_tier,
                'performance_tier_display': mem.get_performance_tier_display(),
                'engagement_rate_pct': mem.engagement_rate_pct,
                'roi_score': mem.roi_score,
                'hook_pattern': mem.hook_pattern,
                'insight_summary': mem.insight_summary,
                'recommended_action': mem.recommended_action,
                'metrics_snapshot_json': mem.metrics_snapshot_json,
            })

    return sanitize_payload_emojis({
        'tenant_slug': tenant.slug,
        'evaluated_count': len(results),
        'skipped_count': skipped_count,
        'tier_counts': tier_counts,
        'results': results,
    })


def _extract_business_dna(tenant) -> dict:
    return {
        'company_name': strip_emojis(tenant.company_name or 'Brand Klien'),
        'industry_type': strip_emojis(tenant.industry_type or 'Layanan Profesional'),
        'business_description': strip_emojis(
            tenant.business_description or f'Layanan unggulan {tenant.company_name}'
        ),
        'target_audience': strip_emojis(
            tenant.target_audience or 'Calon pelanggan potensial di segmen utama brand'
        ),
        'brand_voice': strip_emojis(
            tenant.brand_voice or 'Profesional, Edukatif & Empatik'
        ),
        'marketing_strategy': strip_emojis(
            tenant.marketing_strategy or 'Edukasi berbasis bukti menuju konsultasi WhatsApp'
        ),
        'content_guidelines': strip_emojis(
            tenant.content_guidelines or 'Gunakan bahasa yang jelas, kredibel, dan bebas klaim berlebihan'
        ),
    }


def _fetch_grounded_memories(tenant) -> tuple:
    top_memories = list(
        BrandInsightMemory.objects
        .filter(tenant=tenant, performance_tier='top_performer')
        .order_by('-roi_score', '-engagement_rate_pct', '-created_at')[:3]
    )
    avoid_memories = list(
        BrandInsightMemory.objects
        .filter(tenant=tenant, performance_tier='underperformer')
        .order_by('roi_score', 'engagement_rate_pct', '-created_at')[:2]
    )
    grounded = []
    for mem in top_memories + avoid_memories:
        grounded.append({
            'id': mem.id,
            'performance_tier': mem.performance_tier,
            'hook_pattern': strip_emojis(mem.hook_pattern),
            'insight_summary': strip_emojis(mem.insight_summary),
            'recommended_action': strip_emojis(mem.recommended_action),
            'roi_score': float(mem.roi_score),
            'engagement_rate_pct': float(mem.engagement_rate_pct),
        })
    return top_memories, avoid_memories, grounded


def _extract_json_object_from_text(text: str) -> dict:
    cleaned = str(text or '').strip()
    if cleaned.startswith('```'):
        cleaned = re.sub(r'^```(?:json)?\s*', '', cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r'\s*```$', '', cleaned)
    start = cleaned.find('{')
    end = cleaned.rfind('}')
    if start != -1 and end > start:
        cleaned = cleaned[start:end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError('Respons LLM bukan JSON object.')
    return parsed


def _parse_llm_strategy_response(body_bytes: bytes) -> dict:
    payload = json.loads(body_bytes.decode('utf-8'))
    if not isinstance(payload, dict):
        raise ValueError('Respons HTTP LLM tidak valid.')

    if 'choices' in payload and isinstance(payload['choices'], list) and payload['choices']:
        content = payload['choices'][0].get('message', {}).get('content', '')
        return _extract_json_object_from_text(content)

    if 'candidates' in payload and isinstance(payload['candidates'], list) and payload['candidates']:
        parts = payload['candidates'][0].get('content', {}).get('parts', [])
        if parts and isinstance(parts[0], dict):
            return _extract_json_object_from_text(parts[0].get('text', ''))

    if all(k in payload for k in ('idea_title', 'hook_text', 'script_body', 'cta')):
        return payload

    raise ValueError('Format respons strategi LLM tidak dikenali.')


def _try_external_llm_generate(
    topic: str,
    platform: str,
    content_pillar: str,
    fmt: str,
    goal: str,
    dna: dict,
    grounded_memories: list,
):
    socify_key = _get_config_value('SOCIFY_LLM_API_KEY')
    openai_key = _get_config_value('OPENAI_API_KEY')
    gemini_keys = get_gemini_api_keys()
    if not (socify_key or openai_key or gemini_keys):
        return None

    try:
        timeout = float(_get_config_value('SOCIFY_LLM_TIMEOUT_SEC', str(DEFAULT_LLM_TIMEOUT_SEC)))
        if not math.isfinite(timeout) or timeout <= 0:
            timeout = DEFAULT_LLM_TIMEOUT_SEC
    except ValueError:
        timeout = DEFAULT_LLM_TIMEOUT_SEC

    prompt = (
        'Buat strategi ide dan skrip konten media sosial berbahasa Indonesia tanpa karakter emoji sama sekali. '
        f"Topik: {topic}. Platform: {platform}. Pilar: {content_pillar}. Format: {fmt}. Goal: {goal}. "
        f"Business DNA: {json.dumps(dna, ensure_ascii=False)}. "
        f"Histori Performa: {json.dumps(grounded_memories, ensure_ascii=False)}. "
        'Kembalikan JSON object murni dengan key: idea_title, hook_text, script_body, cta.'
    )

    if socify_key or openai_key:
        api_key = socify_key or openai_key
        base_url = _get_config_value('SOCIFY_LLM_BASE_URL', 'https://api.openai.com/v1/chat/completions')
        model_name = _get_config_value('SOCIFY_LLM_MODEL', 'gpt-4o-mini')
        req_body = {
            'model': model_name,
            'messages': [{'role': 'user', 'content': prompt}],
            'response_format': {'type': 'json_object'},
        }
        headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {api_key}',
        }
        req = urllib.request.Request(
            base_url,
            data=json.dumps(req_body).encode('utf-8'),
            headers=headers,
            method='POST',
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw_resp = resp.read()
        except (
            urllib.error.URLError,
            urllib.error.HTTPError,
            http.client.HTTPException,
            TimeoutError,
            OSError,
        ) as exc:
            logger.warning('External LLM strategist call failed; falling back to local RAG: %s', exc)
            return None
    else:
        model_name = _get_config_value('SOCIFY_GEMINI_MODEL', 'gemini-flash-latest')
        raw_resp = call_gemini_generate_content([{'text': prompt}], model_name=model_name, timeout=timeout)
        if not raw_resp:
            return None

    try:
        parsed = _parse_llm_strategy_response(raw_resp)
        idea_title = strip_emojis(parsed.get('idea_title') or parsed.get('title') or '')
        hook_text = strip_emojis(parsed.get('hook_text') or parsed.get('hook') or '')
        script_body = strip_emojis(parsed.get('script_body') or '')
        cta = strip_emojis(parsed.get('cta') or '')
        if not (idea_title and hook_text and script_body):
            raise ValueError('Field wajib dari LLM kosong.')
        if not cta:
            cta = f"Hubungi tim {dna['company_name']} melalui WhatsApp untuk konsultasi {topic}."
        return {
            'mode': 'external_llm',
            'idea_title': idea_title[:200],
            'hook_text': hook_text,
            'script_body': script_body,
            'cta': cta,
        }
    except (
        json.JSONDecodeError,
        ValueError,
        KeyError,
        TypeError,
    ) as exc:
        logger.warning('External LLM strategist parse failed; falling back to local RAG: %s', exc)
        return None


def _generate_local_rag_strategy(
    topic: str,
    platform: str,
    content_pillar: str,
    fmt: str,
    goal: str,
    dna: dict,
    top_memories: list,
    avoid_memories: list,
) -> dict:
    platform_label = VALID_PLATFORMS.get(platform, platform)
    pillar_name = VALID_PILLARS.get(content_pillar, content_pillar)
    format_name = VALID_FORMATS.get(fmt, fmt)

    idea_title = f"[{pillar_name}] {topic} - {dna['company_name']}"[:200]

    top_ref = ''
    if top_memories:
        top_ref = strip_emojis(top_memories[0].hook_pattern)
    avoid_ref = ''
    if avoid_memories:
        avoid_ref = strip_emojis(avoid_memories[0].recommended_action or avoid_memories[0].insight_summary)

    if content_pillar == 'studi_kasus':
        hook_text = (
            f"Bagaimana {dna['company_name']} membantu {dna['target_audience']} mengatasi tantangan {topic} secara terukur?"
        )
    elif content_pillar == 'hard_sell':
        hook_text = (
            f"Masih ragu memulai {topic}? Ini alasan klien {dna['target_audience']} memilih {dna['company_name']}."
        )
    else:
        hook_text = (
            f"3 hal penting tentang {topic} yang wajib dipahami {dna['target_audience']} sebelum mengambil keputusan."
        )

    if top_ref:
        hook_text = f"{hook_text} (Terinspirasi pola top performer: {top_ref[:95]})"

    if goal == 'meeting_booked':
        cta = (
            f"Jadwalkan sesi konsultasi atau meeting bersama tim {dna['company_name']} melalui link bio "
            f"sesuai strategi: {dna['marketing_strategy'][:110]}."
        )
    elif goal == 'closed_won':
        cta = (
            f"Amankan slot layanan {topic} bulan ini di {dna['company_name']} dengan klik link reservasi resmi."
        )
    else:
        cta = (
            f"Klik link WhatsApp resmi {dna['company_name']} untuk konsultasi awal {topic} bersama tim ahli kami."
        )

    guardrail_line = (
        f"Catatan hindari pola underperformer: {avoid_ref}"
        if avoid_ref
        else f"Patuhi panduan brand: {dna['content_guidelines']}"
    )

    if fmt == 'carousel':
        script_body = (
            f"Format {format_name} {platform_label} | Tone: {dna['brand_voice']}\n"
            f"Slide 1 (Hook): {hook_text}\n"
            f"Slide 2 (Konteks Masalah): Jelaskan kebutuhan utama {dna['target_audience']} terkait {topic}.\n"
            f"Slide 3-4 (Nilai & Bukti): Uraikan keunggulan {dna['business_description']}.\n"
            f"Slide 5 (Arah Strategi): Selaraskan dengan fokus {dna['marketing_strategy']}.\n"
            f"Slide 6 (Guardrail): {guardrail_line}\n"
            f"Slide 7 (CTA): {cta}"
        )
    else:
        script_body = (
            f"Format {format_name} {platform_label} | Tone: {dna['brand_voice']}\n"
            f"[0-3s HOOK] {hook_text}\n"
            f"[3-25s VALUE / BUKTI] Sajikan penjelasan inti mengenai {topic} untuk {dna['target_audience']}. "
            f"Hubungkan dengan proposisi nilai {dna['company_name']}: {dna['business_description']}. "
            f"{guardrail_line}\n"
            f"[25-35s CTA] {cta}"
        )

    return {
        'mode': 'local_rag_fallback',
        'idea_title': idea_title,
        'hook_text': hook_text,
        'script_body': script_body,
        'cta': cta,
    }


def generate_content_strategy(tenant, payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise StrategistValidationError(
            'Body permintaan harus berupa JSON object.',
            errors={'non_field_errors': ['Format payload tidak valid.']},
        )

    errors = {}
    topic = strip_emojis(str(payload.get('topic') or '')).strip()
    if not topic:
        errors['topic'] = ['Topic wajib diisi dan tidak boleh kosong.']

    if 'platform' in payload and payload.get('platform') is not None:
        platform = str(payload.get('platform')).strip().lower()
    else:
        platform = 'instagram'
    if platform not in VALID_PLATFORMS:
        errors['platform'] = [f"Platform tidak valid. Pilihan: {', '.join(sorted(VALID_PLATFORMS))}."]

    if 'content_pillar' in payload and payload.get('content_pillar') is not None:
        content_pillar = str(payload.get('content_pillar')).strip().lower()
    else:
        content_pillar = 'edukasi'
    if content_pillar not in VALID_PILLARS:
        errors['content_pillar'] = [f"Content pillar tidak valid. Pilihan: {', '.join(sorted(VALID_PILLARS))}."]

    if 'format' in payload and payload.get('format') is not None:
        fmt = str(payload.get('format')).strip().lower()
    else:
        fmt = 'reels'
    if fmt not in VALID_FORMATS:
        errors['format'] = [f"Format tidak valid. Pilihan: {', '.join(sorted(VALID_FORMATS))}."]

    if errors:
        raise StrategistValidationError('Parameter generator strategi tidak valid.', errors=errors)

    goal = strip_emojis(str(payload.get('goal') or 'wa_lead')).strip().lower() or 'wa_lead'
    dna = _extract_business_dna(tenant)
    top_memories, avoid_memories, grounded_memories = _fetch_grounded_memories(tenant)

    generated = _try_external_llm_generate(
        topic=topic,
        platform=platform,
        content_pillar=content_pillar,
        fmt=fmt,
        goal=goal,
        dna=dna,
        grounded_memories=grounded_memories,
    )
    if generated is None:
        generated = _generate_local_rag_strategy(
            topic=topic,
            platform=platform,
            content_pillar=content_pillar,
            fmt=fmt,
            goal=goal,
            dna=dna,
            top_memories=top_memories,
            avoid_memories=avoid_memories,
        )

    idea_title = generated['idea_title']
    hook_text = generated['hook_text']
    result = {
        'mode': generated['mode'],
        'idea_title': idea_title,
        'title': idea_title,
        'platform': platform,
        'content_pillar': content_pillar,
        'format': fmt,
        'goal': goal,
        'hook_text': hook_text,
        'hook': hook_text,
        'script_body': generated['script_body'],
        'cta': generated['cta'],
        'grounded_dna': dna,
        'grounded_memories': grounded_memories,
    }
    return sanitize_payload_emojis(result)
