"""
Yearly Content Plan Generator — 52 Weeks x 3 Content/Week = 156 items.

Uses the tenant's Ikigai, Audience Profile, Hook Bank, Idea Bank, and CTA/CTV
catalog to generate contextual content briefs via the Gemini AI gateway.
"""
import json
import logging
import uuid
from datetime import date, timedelta

from django.utils import timezone

from portal.models import ContentToolkitProfile, Tenant, ToolkitContentPlan
from portal.services.ai_gateway import generate_gemini_json, extract_json_object
from portal.services.socify_strategist import strip_emojis
from portal.services.toolkit_catalog import (
    ROADMAP_PHASES,
    phase_for_week,
    CTA_CTV_TEMPLATES,
    HOOK_BANK_TEMPLATES,
    IDEA_BANK_TEMPLATES,
)

logger = logging.getLogger(__name__)

WEEKS_PER_YEAR = 52
CONTENTS_PER_WEEK = 3
FUNNEL_ROTATION = ['ENGAGEMENT', 'AUTHORITY', 'SALES']

# How many weeks we ask the LLM to generate per API call (to stay within token limits).
BATCH_CHUNK_SIZE = 4  # 4 weeks x 3 = 12 items per call


def _build_tenant_context(tenant: Tenant, profile: ContentToolkitProfile) -> str:
    """Build a rich context string from the tenant's Ikigai + Audience data."""
    parts = [
        f"Brand: {tenant.company_name}",
        f"Industri: {tenant.industry_type or 'Bisnis & Jasa'}",
        f"Deskripsi: {tenant.business_description or '-'}",
        f"Niche Final: {profile.niche_final or '-'}",
        f"Core Value: {profile.core_value or '-'}",
        f"Bio Formula: {profile.bio_formula or '-'}",
        f"Persona: {profile.persona_name or 'Persona Utama'}, Usia {profile.age_range or '24-40'}",
        f"Pain Points: {profile.pain_points or '-'}",
        f"Desires: {profile.desires or '-'}",
        f"Fears: {profile.fears or '-'}",
        f"Language Style: {profile.language_style or 'Profesional & Edukatif'}",
        f"Buying Triggers: {profile.buying_triggers or '-'}",
        f"Platform Utama: {profile.primary_platforms or 'Instagram + TikTok'}",
    ]
    return "\n".join(parts)


def _build_hook_examples() -> str:
    """Sample hooks from the catalog for the AI prompt."""
    examples = []
    for h in HOOK_BANK_TEMPLATES[:6]:
        examples.append(f"- [{h['category']}] {h['example']}")
    return "\n".join(examples)


def _build_idea_examples() -> str:
    """Sample content ideas from the catalog."""
    examples = []
    for idea in IDEA_BANK_TEMPLATES[:4]:
        examples.append(f"- [{idea['funnel']}] {idea['title']} (contoh: {idea['example']})")
    return "\n".join(examples)


def _build_cta_examples() -> str:
    """Sample CTA/CTV templates from the catalog."""
    examples = []
    for c in CTA_CTV_TEMPLATES[:4]:
        examples.append(f"- [{c['layer']} {c['type']}] {c['template']}")
    return "\n".join(examples)


def _generate_chunk(
    tenant_context: str,
    week_start: int,
    week_end: int,
    start_date: date,
) -> list[dict] | None:
    """Call Gemini to generate content plans for weeks [week_start..week_end]."""
    num_weeks = week_end - week_start + 1
    total_items = num_weeks * CONTENTS_PER_WEEK
    phase = phase_for_week(week_start)

    prompt = f"""Kamu adalah Content Strategist profesional. Buatkan rencana konten mingguan.

KONTEKS BRAND:
{tenant_context}

REFERENSI HOOK BANK:
{_build_hook_examples()}

REFERENSI IDE KONTEN:
{_build_idea_examples()}

REFERENSI CTA/CTV:
{_build_cta_examples()}

PETA JALAN (FASE {phase['index']} dari 4): {phase['name']}
Tema fase: {phase['theme']}
Fokus: {phase['focus']}
Semua topik WAJIB selaras dengan tema fase ini.

TUGAS:
Buat {total_items} konten untuk Minggu {week_start} sampai Minggu {week_end}.
Setiap minggu WAJIB berisi tepat 3 konten dengan distribusi funnel:
1. ENGAGEMENT (edukasi ringan, behind the scenes, storytelling)
2. AUTHORITY (bukti, case study, data, expertise)
3. SALES (penawaran, CTA langsung, promo)

ATURAN:
- Setiap konten harus punya: week_number, funnel_layer, topic, hook_text, tension_text, payoff_text, ctv_text, platform, format_type
- Topic harus spesifik dan relevan dengan niche brand, BUKAN generik
- Hook harus mengikuti pola Hook Bank (3 detik pertama yang menarik)
- Tension: perkuat masalah/keingintahuan
- Payoff: berikan solusi/jawaban bernilai
- CTV: ajakan bertindak yang menawarkan nilai konkret
- Platform: variasikan antara "IG Reels", "TikTok", "IG Carousel", "IG + TikTok"
- Format: variasikan antara "Reels", "Carousel", "Talking Head", "Storytelling"
- Jangan pakai emoji sama sekali
- Bahasa Indonesia, gaya kasual-profesional

Kembalikan HANYA JSON array dengan format:
[
  {{
    "week_number": {week_start},
    "funnel_layer": "ENGAGEMENT",
    "topic": "Judul topik spesifik",
    "hook_text": "Kalimat hook 3 detik",
    "tension_text": "Perkuat masalah/keingintahuan",
    "payoff_text": "Solusi/jawaban bernilai",
    "ctv_text": "Ajakan bertindak bernilai",
    "platform": "IG Reels",
    "format_type": "Reels"
  }}
]
Tanpa markdown, tanpa penjelasan, HANYA JSON array valid."""

    result = generate_gemini_json(prompt, timeout=60.0)
    if not result:
        logger.warning("Gemini returned None for weeks %d-%d", week_start, week_end)
        return None

    # Gemini's generateContent wraps content in candidates[0].content.parts[0].text
    items = None
    if isinstance(result, dict):
        # Try direct array first
        if isinstance(result.get('items'), list):
            items = result['items']
        else:
            # Navigate Gemini envelope
            try:
                text = result['candidates'][0]['content']['parts'][0]['text']
                # Strip markdown fences if present
                text = text.strip()
                if text.startswith('```'):
                    lines = text.splitlines()
                    if lines[0].startswith('```'):
                        lines = lines[1:]
                    if lines and lines[-1].strip().startswith('```'):
                        lines = lines[:-1]
                    text = '\n'.join(lines).strip()
                parsed = json.loads(text)
                if isinstance(parsed, list):
                    items = parsed
                elif isinstance(parsed, dict) and isinstance(parsed.get('items'), list):
                    items = parsed['items']
            except (KeyError, IndexError, json.JSONDecodeError, TypeError) as exc:
                logger.warning("Could not parse Gemini response for weeks %d-%d: %s", week_start, week_end, exc)
                return None

    if not items or not isinstance(items, list):
        logger.warning("No valid items from Gemini for weeks %d-%d", week_start, week_end)
        return None

    return items


def _deterministic_fallback(
    tenant: Tenant,
    profile: ContentToolkitProfile,
    week_number: int,
    funnel: str,
) -> dict:
    """Fallback when AI is unavailable — generates a sensible placeholder."""
    brand = strip_emojis(tenant.company_name)
    niche = strip_emojis(profile.niche_final or tenant.industry_type or 'Bisnis')

    topics = {
        'ENGAGEMENT': [
            f"Behind the scenes proses layanan {brand}",
            f"3 hal yang sering ditanyakan tentang {niche}",
            f"Kesalahan umum yang dihindari tim {brand}",
            f"Day in the life: bagaimana tim {brand} melayani klien",
        ],
        'AUTHORITY': [
            f"Studi kasus: hasil nyata klien {brand} dalam 30 hari",
            f"Data & fakta industri {niche} yang perlu diketahui",
            f"Panduan lengkap memilih layanan {niche} yang tepat",
            f"Perbandingan metode A vs B di bidang {niche}",
        ],
        'SALES': [
            f"Penawaran spesial {brand} bulan ini",
            f"Alasan klien memilih {brand} dibanding kompetitor",
            f"Promo terbatas: konsultasi gratis via WhatsApp {brand}",
            f"Testimoni & bukti transformasi klien {brand}",
        ],
    }

    hooks = {
        'ENGAGEMENT': f"Pernah penasaran gimana {brand} menjalankan operasional hariannya?",
        'AUTHORITY': f"Setelah melayani ratusan klien, ini pola yang kami temukan di {niche}.",
        'SALES': f"Kalau kamu masih ragu soal {niche}, ini fakta yang jarang dibahas.",
    }

    idx = (week_number - 1) % len(topics.get(funnel, topics['ENGAGEMENT']))
    topic_list = topics.get(funnel, topics['ENGAGEMENT'])

    return {
        'week_number': week_number,
        'funnel_layer': funnel,
        'topic': topic_list[idx],
        'hook_text': hooks.get(funnel, hooks['ENGAGEMENT']),
        'tension_text': f"Banyak yang salah kaprah soal ini dan akhirnya rugi waktu serta biaya.",
        'payoff_text': f"Di {brand}, kami sudah membuktikan pendekatan yang lebih efektif dan terukur.",
        'ctv_text': f"Balas 'INFO' via WhatsApp untuk konsultasi langsung dengan tim {brand}.",
        'platform': ['IG Reels', 'TikTok', 'IG Carousel', 'IG + TikTok'][week_number % 4],
        'format_type': ['Reels', 'Talking Head', 'Carousel', 'Storytelling'][week_number % 4],
    }


def _save_items(tenant, batch, items, start_date):
    plans = []
    for item in items:
        wn = int(item.get('week_number', 1))
        plans.append(ToolkitContentPlan(
            tenant=tenant,
            week_number=wn,
            batch_id=batch,
            funnel_layer=str(item.get('funnel_layer', 'ENGAGEMENT')).upper()[:20],
            topic=strip_emojis(str(item.get('topic', 'Topik Konten'))[:255]),
            hook_text=strip_emojis(str(item.get('hook_text', ''))),
            tension_text=strip_emojis(str(item.get('tension_text', ''))),
            payoff_text=strip_emojis(str(item.get('payoff_text', ''))),
            ctv_text=strip_emojis(str(item.get('ctv_text', ''))),
            platform=strip_emojis(str(item.get('platform', 'IG + TikTok'))[:50]),
            format_type=strip_emojis(str(item.get('format_type', 'Reels'))[:40]),
            scheduled_date=start_date + timedelta(weeks=wn - 1),
            status='IDE',
            is_published_to_client=True,
        ))
    ToolkitContentPlan.objects.bulk_create(plans)
    return len(plans)


def generate_yearly_content_plan(
    tenant: Tenant,
    user=None,
    start_date: date | None = None,
    progress=None,
) -> dict:
    """
    Generate 52 weeks x 3 = 156 contents, phase by phase (roadmap).
    Each phase is saved as soon as it is finished so the Performance Tracker
    fills progressively. `progress(phase_key, state, done_weeks)` is an optional callback.
    """
    profile, _ = ContentToolkitProfile.objects.get_or_create(tenant=tenant)
    batch = str(uuid.uuid4())
    start_date = start_date or date.today()
    tenant_context = _build_tenant_context(tenant, profile)

    total = ai_count = fallback_count = 0
    consecutive_failures = 0

    for phase in ROADMAP_PHASES:
        phase_items: list[dict] = []
        if progress:
            progress(phase['key'], 'running', 0)
        for chunk_start in range(phase['start_week'], phase['end_week'] + 1, BATCH_CHUNK_SIZE):
            chunk_end = min(chunk_start + BATCH_CHUNK_SIZE - 1, phase['end_week'])
            ai_items = None
            if consecutive_failures < 2:  # circuit breaker: stop hitting a dead API
                ai_items = _generate_chunk(tenant_context, chunk_start, chunk_end, start_date)
                consecutive_failures = 0 if ai_items else consecutive_failures + 1

            covered = {}
            for it in ai_items or []:
                if isinstance(it, dict):
                    try:
                        wn = int(it.get('week_number'))
                    except (TypeError, ValueError):
                        continue
                    if chunk_start <= wn <= chunk_end:
                        fl = str(it.get('funnel_layer', '')).upper()
                        if fl in FUNNEL_ROTATION and fl not in covered.setdefault(wn, set()):
                            it['funnel_layer'] = fl
                            covered[wn].add(fl)
                            phase_items.append(it)
                            ai_count += 1
            for wn in range(chunk_start, chunk_end + 1):
                for funnel in FUNNEL_ROTATION:
                    if funnel not in covered.get(wn, set()):
                        phase_items.append(_deterministic_fallback(tenant, profile, wn, funnel))
                        fallback_count += 1
            if progress:
                progress(phase['key'], 'running', chunk_end - phase['start_week'] + 1)

        total += _save_items(tenant, batch, phase_items, start_date)
        if progress:
            progress(phase['key'], 'done', phase['end_week'] - phase['start_week'] + 1)

    logger.info(
        "Generated yearly content plan for %s: batch=%s, total=%d (AI=%d, fallback=%d)",
        tenant.company_name, batch, total, ai_count, fallback_count,
    )
    return {
        'batch_id': batch,
        'total_created': total,
        'ai_generated': ai_count,
        'fallback_generated': fallback_count,
    }


def regenerate_week_content(
    tenant: Tenant,
    batch_id: str,
    week_number: int,
    user=None,
) -> dict:
    """Re-generate content for a single week within an existing batch."""
    profile, _ = ContentToolkitProfile.objects.get_or_create(tenant=tenant)
    tenant_context = _build_tenant_context(tenant, profile)

    # Delete existing items for this week+batch
    deleted, _ = ToolkitContentPlan.objects.filter(
        tenant=tenant, batch_id=batch_id, week_number=week_number,
    ).delete()

    ai_items = _generate_chunk(tenant_context, week_number, week_number, date.today())
    items_to_save = []

    if ai_items:
        for item in ai_items:
            if isinstance(item, dict):
                items_to_save.append(item)
    
    # Fallback for missing funnels
    covered = {i.get('funnel_layer') for i in items_to_save if isinstance(i, dict)}
    for funnel in FUNNEL_ROTATION:
        if funnel not in covered:
            items_to_save.append(_deterministic_fallback(tenant, profile, week_number, funnel))

    start_date = date.today()
    week_date = start_date + timedelta(weeks=week_number - 1)
    plans = []
    for item in items_to_save[:3]:  # Max 3 per week
        plans.append(ToolkitContentPlan(
            tenant=tenant,
            week_number=week_number,
            batch_id=batch_id,
            funnel_layer=str(item.get('funnel_layer', 'ENGAGEMENT')).upper()[:20],
            topic=strip_emojis(str(item.get('topic', 'Topik Konten'))[:255]),
            hook_text=strip_emojis(str(item.get('hook_text', ''))),
            tension_text=strip_emojis(str(item.get('tension_text', ''))),
            payoff_text=strip_emojis(str(item.get('payoff_text', ''))),
            ctv_text=strip_emojis(str(item.get('ctv_text', ''))),
            platform=strip_emojis(str(item.get('platform', 'IG + TikTok'))[:50]),
            format_type=strip_emojis(str(item.get('format_type', 'Reels'))[:40]),
            scheduled_date=week_date,
            status='IDE',
            is_published_to_client=True,
        ))
    ToolkitContentPlan.objects.bulk_create(plans)

    return {
        'week_number': week_number,
        'deleted': deleted,
        'created': len(plans),
    }


def delete_yearly_batch(tenant: Tenant, batch_id: str) -> int:
    """Delete an entire yearly content plan batch."""
    deleted, _ = ToolkitContentPlan.objects.filter(
        tenant=tenant, batch_id=batch_id,
    ).delete()
    return deleted
