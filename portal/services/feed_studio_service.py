"""
Server-side services for AI Feed Studio Pro:
- Pre-fill brand context from Tenant ("Konfigurasi Bisnis & Panduan Konten") & ContentToolkitProfile
- Poster quota tracking & atomic enforcement via UsageQuota
- Gemini AI strategy (text + Vision) & image generation routed strictly through `ai_gateway`
- Motion direction choreography via `motion_feed_skill`
"""
import base64
import hashlib
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from django.db import transaction

from portal.models import ContentToolkitProfile, FeedStudioProject, Tenant, UsageQuota
from portal.services import ai_gateway
from portal.services.motion_feed_skill import (
    MOTION_FEED_SKILL_PROMPT,
    PILLAR_DEFAULT_MOTION,
    build_motion_direction_prompt,
    get_preset_meta,
)
from portal.services.socify_strategist import strip_emojis

logger = logging.getLogger(__name__)

PILLARS = [
    {'index': 1, 'code': '01 · HERO', 'name': 'Hero Hook', 'layoutName': 'Split Hero Poster'},
    {'index': 2, 'code': '02 · PROOF', 'name': 'Social Proof', 'layoutName': 'Testimonial Card'},
    {'index': 3, 'code': '03 · SHOWCASE', 'name': 'Product Showcase', 'layoutName': 'Editorial Showcase Frame'},
    {'index': 4, 'code': '04 · ACTION', 'name': 'Action / Feature', 'layoutName': 'Full-Bleed Action Overlay'},
    {'index': 5, 'code': '05 · COMPARE', 'name': 'Comparison / Myth', 'layoutName': 'Before-After Duel'},
    {'index': 6, 'code': '06 · TIPS', 'name': 'Education / Tips', 'layoutName': 'Education Spotlight'},
    {'index': 7, 'code': '07 · OFFER', 'name': 'Offer / Pricing', 'layoutName': 'Price Highlight'},
    {'index': 8, 'code': '08 · LIFESTYLE', 'name': 'Lifestyle / BTS', 'layoutName': 'Magazine Cover'},
    {'index': 9, 'code': '09 · CTA', 'name': 'Direct CTA', 'layoutName': 'Direct Conversion Card'},
]

PALETTE_PRESETS = [
    {'name': 'Warm Alabaster & Champagne', 'primary': '#1C1917', 'accent': '#C59B76', 'surface': '#FAF8F5'},
    {'name': 'Sage Luxury Studio', 'primary': '#1B3B2F', 'accent': '#D9F93D', 'surface': '#FAF8F5'},
    {'name': 'Editorial Noir & Gold', 'primary': '#111111', 'accent': '#E5B85B', 'surface': '#F8F7F4'},
    {'name': 'Electric Cobalt', 'primary': '#0F172A', 'accent': '#38BDF8', 'surface': '#FFFFFF'},
    {'name': 'Warm Terracotta', 'primary': '#2C1A1D', 'accent': '#E07A5F', 'surface': '#FAF3EB'},
]

DEFAULT_IMAGE_MODEL = 'gemini-3.1-flash-lite-image'


def _slug_handle(company_name: str, slug: str) -> str:
    raw = (slug or company_name or 'brand').lower()
    cleaned = re.sub(r'[^a-z0-9_.]+', '', raw.replace('-', ''))
    return (cleaned or 'brand')[:40]


def get_or_create_poster_quota(tenant: Tenant) -> UsageQuota:
    quota = tenant.quotas.filter(is_current=True).first()
    if quota:
        return quota
    default_total = getattr(getattr(tenant, 'package', None), 'poster_quota', 20) or 20
    return UsageQuota.objects.create(
        tenant=tenant,
        period_month=tenant.batch_calendar_month or 'November 2026',
        is_current=True,
        poster_total=default_total,
        poster_used=0,
    )


def serialize_quota(quota: UsageQuota) -> dict:
    return {
        'period_month': quota.period_month,
        'poster_total': quota.poster_total,
        'poster_used': quota.poster_used,
        'poster_remaining': quota.poster_remaining,
        'poster_usage_percent': quota.poster_usage_percent,
        'poster_remaining_percent': quota.poster_remaining_percent,
    }


def consume_poster_quota(tenant: Tenant, required_count: int) -> tuple[bool, dict]:
    """
    Validasi & konsumsi kuota poster tenant secara atomik.
    Mengembalikan (allowed: bool, quota_dict).
    """
    required_count = max(0, int(required_count))
    with transaction.atomic():
        quota = tenant.quotas.select_for_update().filter(is_current=True).first()
        if not quota:
            quota = get_or_create_poster_quota(tenant)
            quota = tenant.quotas.select_for_update().get(pk=quota.pk)
        if quota.poster_remaining < required_count:
            return False, serialize_quota(quota)
        if required_count > 0:
            quota.poster_used += required_count
            quota.save(update_fields=['poster_used', 'updated_at'])
        return True, serialize_quota(quota)


def build_default_slides(
    tenant: Tenant,
    brand_name: str = '',
    brand_handle: str = '',
    niche: str = '',
    audience: str = '',
    goal: str = 'Brand Awareness',
) -> list[dict]:
    name = strip_emojis(brand_name or tenant.company_name or 'Brand')
    b_upper = name.upper()
    handle = _slug_handle(name, brand_handle or tenant.slug)
    industry = strip_emojis(niche or tenant.industry_type or 'Layanan Spesialis')
    aud = strip_emojis(audience or tenant.target_audience or 'Pelanggan potensial usia 23-40 tahun')
    usp = strip_emojis(tenant.business_description or f'Layanan profesional unggulan dari {name}')[:140]
    cta_strat = strip_emojis(tenant.marketing_strategy or 'Konsultasi cepat via WhatsApp')[:90]

    specs = [
        (1, 'Hero Hook', 'BARU HADIR', f'SOLUSI TERPERCAYA {b_upper}', usp, 'KONSULTASI SEKARANG',
         f'High-end editorial photography representing {industry} with warm luxury lighting, clean architectural framing, no text',
         f'Kenalkan standar baru {industry} bersama {name}. Dirancang khusus untuk {aud}.',
         f'#{handle} #BrandStory #LayananUnggulan #KualitasTerbaik'),
        (2, 'Social Proof', 'ULASAN 5.0', 'DIPERCAYA RATUSAN KLIEN',
         f'"Pelayanan ramah, penjelasan transparan, dan respon WhatsApp cepat sekali." — Klien {name}', 'BACA TESTIMONI',
         f'Authentic editorial portrait of a satisfied customer in a modern clean studio environment for {industry}, warm daylight, no text',
         f'Kepercayaan Anda adalah prioritas kami di {name}. Cek pengalaman nyata pelanggan yang telah merasakan hasilnya.',
         f'#{handle} #TestimoniKlien #Terpercaya #ReviewJujur'),
        (3, 'Product Showcase', 'LAYANAN PRO', 'STANDAR KUALITAS TERBAIK',
         f'Protokol terstruktur dan teknologi modern di sektor {industry[:45]}.', 'LIHAT DETAIL',
         f'Minimalist commercial studio showcase photography for {industry}, refined luxury composition, crisp shadows, no text',
         f'Setiap detail layanan {name} disiapkan dengan standar tinggi untuk kenyamanan dan hasil optimal.',
         f'#{handle} #StandarPro #KualitasPremium #Showcase'),
        (4, 'Action / Feature', 'RESPON CEPAT', 'KONSULTASI TANPA ANTRE',
         f'Didukung asisten AI & SPOC berdedikasi untuk menjawab kebutuhan {aud[:45]}.', 'CHAT SEKARANG',
         f'Dynamic editorial lifestyle shot showcasing modern digital customer care and consultation in {industry}, crisp lighting, no text',
         f'Tidak perlu menunggu lama untuk tanya harga atau jadwal. Tim {name} siap merespon cepat kapan saja.',
         f'#{handle} #ResponCepat #BookingMudah #LayananModern'),
        (5, 'Comparison / Myth', 'PERBANDINGAN', 'CARA LAMA VS SISTEM BARU',
         'Chat lama dibalas & biaya membingungkan | Transparan sejak awal, terjadwal & terukur.', 'BANDINGKAN HASIL',
         f'Clean architectural geometric photography showing contrast and clarity for {industry}, warm minimalist tones, no text',
         f'Masih ragu memilih layanan {industry}? Ini perbedaan nyata saat Anda ditangani dengan sistem yang jelas.',
         f'#{handle} #FaktaIndustri #EdukasiKonsumen #StandarBaru'),
        (6, 'Education / Tips', '3 TIPS CEPAT', f'PANDUAN MEMILIH {industry[:18].upper()}',
         '01. Cek transparansi biaya · 02. Pastikan standar ahli · 03. Pilih jadwal fleksibel.', 'SIMPAN PANDUAN',
         f'Close-up editorial flatlay of checklist notes, warm ceramic desk accessories and studio props for {industry}, soft light, no text',
         f'Simpan checklist ini sebelum Anda mengambil keputusan. Edukasi singkat dari tim {name}.',
         f'#{handle} #TipsPraktis #Edukasi #PanduanCerdas'),
        (7, 'Offer / Pricing', 'PENAWARAN SPESIAL', 'PAKET HEMAT BULAN INI',
         f'Klaim sesi konsultasi awal + estimasi paket terbaik untuk {cta_strat[:55]}.', 'KLAIM PROMO',
         f'Inviting golden hour architectural interior photograph representing premium {industry} hospitality, no text',
         f'Slot promo periode {goal} terbatas setiap minggunya. Amankan jadwal Anda bersama {name}.',
         f'#{handle} #PromoSpesial #PenawaranTerbatas #JadwalKonsultasi'),
        (8, 'Lifestyle / BTS', 'EDITORIAL 08', 'DIBALIK LAYAR TIM KAMI',
         f'Komitmen harian tim {name} menjaga kenyamanan dan kepuasan setiap klien.', 'KENALI TIM KAMI',
         f'Aesthetic behind-the-scenes editorial photograph of specialists preparing equipment in warm modern studio, no text',
         f'Kualitas hasil selalu berawal dari persiapan tim yang rapi dan penuh perhatian di balik layar.',
         f'#{handle} #BehindTheScenes #DedikasiTim #BudayaKerja'),
        (9, 'Direct CTA', 'MULAI HARI INI', f'JADWALKAN SESI DI {b_upper}',
         'Klik link di bio atau balas DM untuk konsultasi langsung bersama tim kami.', 'HUBUNGI VIA BIO',
         f'Warm authentic commercial photograph of welcoming specialist greeting a happy client in modern space, no text',
         f'Siap melangkah lebih pasti? Hubungi {name} sekarang dan dapatkan arahan yang tepat untuk kebutuhan Anda.',
         f'#{handle} #MulaiSekarang #KonsultasiGratis #AksiNyata'),
    ]

    # 9 gaya berbeda (lintas 9 kategori skin & 9 arketipe layout dari katalog 100 gaya)
    diverse_default_styles = [1, 12, 23, 34, 45, 56, 67, 78, 89]
    slides = []
    for idx, pillar, badge, headline, sub, cta, img_prompt, caption, hashtags in specs:
        preset_key = PILLAR_DEFAULT_MOTION.get(idx, 'ken_burns')
        preset_meta = get_preset_meta(preset_key)
        slides.append({
            'index': idx,
            'pillar': pillar,
            'badge': badge,
            'headline': headline[:64],
            'subheadline': sub,
            'cta': cta,
            'layoutType': diverse_default_styles[(idx - 1) % len(diverse_default_styles)],
            'overlayOpacity': 54 if idx not in (5, 7, 9) else 64,
            'fontScale': 100,
            'imagePrompt': img_prompt,
            'imageUrl': None,
            'caption': caption,
            'hashtags': hashtags,
            'motionPreset': preset_key,
            'motionDirection': preset_meta['default_direction'],
        })
    return slides


def get_or_create_feed_project(tenant: Tenant) -> FeedStudioProject:
    project = FeedStudioProject.objects.filter(tenant=tenant).first()
    if project:
        if not isinstance(project.slides_json, list) or len(project.slides_json) != 9:
            project.slides_json = build_default_slides(
                tenant, project.brand_name, project.brand_handle,
                project.niche_description, project.target_audience, project.campaign_goal,
            )
            project.save(update_fields=['slides_json', 'updated_at'])
        return project

    profile = ContentToolkitProfile.objects.filter(tenant=tenant).first()
    niche_prefill = strip_emojis(
        (profile.niche_final if profile and profile.niche_final else '')
        or tenant.business_description
        or tenant.industry_type
    )
    aud_prefill = strip_emojis(
        tenant.target_audience
        or (profile.persona_statement if profile and profile.persona_statement else '')
        or 'Profesional & keluarga muda usia 23-40 tahun'
    )[:255]
    bio_prefill = strip_emojis(
        (profile.bio_formula if profile and profile.bio_formula else '')
        or f"{tenant.company_name} | {tenant.industry_type}\n{tenant.brand_voice}\nKlik link di bio untuk konsultasi cepat."
    )
    handle = _slug_handle(tenant.company_name, tenant.slug)

    slides = build_default_slides(
        tenant, tenant.company_name, handle, niche_prefill, aud_prefill, 'Brand Awareness',
    )
    return FeedStudioProject.objects.create(
        tenant=tenant,
        brand_name=strip_emojis(tenant.company_name)[:150],
        brand_handle=handle,
        brand_bio=bio_prefill,
        niche_description=niche_prefill,
        target_audience=aud_prefill,
        campaign_goal='Brand Awareness',
        typo_style='grotesk',
        color_primary='#1C1917',
        color_accent='#C59B76',
        color_surface='#FAF8F5',
        generation_mode='full_ai',
        motion_preset='ken_burns',
        motion_duration_sec=4.0,
        motion_loop=True,
        slides_json=slides,
    )


def _extract_gemini_text(raw_payload) -> str:
    if isinstance(raw_payload, dict):
        try:
            return str(raw_payload['candidates'][0]['content']['parts'][0]['text'])
        except (KeyError, IndexError, TypeError):
            return ''
    return ''


def generate_feed_strategy_server(
    tenant: Tenant,
    brand_ctx: dict,
    palette: dict,
    ref_image_data_url: str = '',
) -> dict:
    """
    Generate 9-post feed copy, bio, art direction, and Motion Feed choreography via Gemini.
    Always routes through `portal.services.ai_gateway`. Falls back cleanly to defaults.
    """
    brand_name = strip_emojis(brand_ctx.get('name') or tenant.company_name)
    brand_handle = _slug_handle(brand_name, brand_ctx.get('handle') or tenant.slug)
    niche = strip_emojis(brand_ctx.get('niche') or tenant.business_description or tenant.industry_type)
    audience = strip_emojis(brand_ctx.get('audience') or tenant.target_audience or 'Prospek ideal')
    goal = strip_emojis(brand_ctx.get('goal') or 'Brand Awareness')
    brand_voice = strip_emojis(tenant.brand_voice or 'Profesional, Edukatif & Empatik')
    guidelines = strip_emojis(tenant.content_guidelines or '-')
    strategy = strip_emojis(tenant.marketing_strategy or '-')

    prompt_text = f"""You are a Senior Social Media Creative Director & Motion Art Director.
Create a complete 3x3 Instagram Feed (9 posts) in crisp Indonesian for:
- Brand Name: {brand_name}
- Instagram Handle: @{brand_handle}
- Niche / Business & USP: {niche}
- Target Audience: {audience}
- Campaign Goal: {goal}
- Brand Voice: {brand_voice}
- Marketing Strategy: {strategy}
- Content Guidelines: {guidelines}
- Palette: Primary {palette.get('primary', '#1C1917')}, Accent {palette.get('accent', '#C59B76')}, Surface {palette.get('surface', '#FAF8F5')}
{ '- A brand visual reference image is attached. Match its aesthetic mood and color balance.' if ref_image_data_url else '' }

Strictly follow these 9 post pillars in order (index 1 to 9), and choose a DIFFERENT visual style ID (`layoutType` integer from 1 to 100, spanning 10 aesthetic categories x 10 structural layouts) for each slide so every post looks maximally varied and editorial (never repeat the same style):
1: Hero Hook
2: Social Proof / Testimonial
3: Product Showcase
4: Action / Feature
5: Comparison / Myth (subheadline format: "Cara lama | Cara baru")
6: Education / Tips (3 concise tips in subheadline separated by ·)
7: Offer / Pricing
8: Lifestyle / BTS
9: Direct CTA

{MOTION_FEED_SKILL_PROMPT}

Rules:
- ZERO emojis anywhere in bio, headlines, captions, hashtags, or motionDirection.
- Headlines must be crisp and punchy (max 6 words).
- imagePrompt must be detailed English 4:5 vertical editorial photography art direction (NO text/letters).

Return ONLY a valid JSON object with keys: "bio" (string) and "posts" (array of 9 objects each having: index, pillar, badge, headline, subheadline, cta, layoutType, imagePrompt, caption, hashtags, motionPreset, motionDirection)."""

    parts: list[dict] = [{'text': prompt_text}]
    if ref_image_data_url and ',' in ref_image_data_url:
        header, b64_data = ref_image_data_url.split(',', 1)
        mime_match = re.search(r'data:([^;]+);base64', header)
        mime = mime_match.group(1) if mime_match else 'image/png'
        if b64_data.strip():
            parts.append({'inline_data': {'mime_type': mime, 'data': b64_data.strip()}})

    model_name = (
        os.getenv('FEED_STUDIO_TEXT_MODEL', '').strip()
        or os.getenv('SOCIFY_GEMINI_MODEL', '').strip()
        or ai_gateway.DEFAULT_GEMINI_MODEL
    )
    raw_resp = ai_gateway.call_gemini_generate_content(
        parts,
        model=model_name,
        timeout=25.0,
        generation_config={'responseMimeType': 'application/json'},
    )

    fallback_posts = build_default_slides(tenant, brand_name, brand_handle, niche, audience, goal)
    fallback_bio = f"{brand_name} | {tenant.industry_type}\n{brand_voice}\nKlik link di bio untuk info & reservasi."

    parsed = None
    if isinstance(raw_resp, dict):
        if isinstance(raw_resp.get('posts'), list):
            parsed = raw_resp
        else:
            parsed = ai_gateway.extract_json_object(_extract_gemini_text(raw_resp))

    if parsed and isinstance(parsed.get('posts'), list) and len(parsed['posts']) >= 9:
        bio = strip_emojis(str(parsed.get('bio') or fallback_bio))
        merged = []
        for idx, fb in enumerate(fallback_posts):
            ai_post = parsed['posts'][idx] if isinstance(parsed['posts'][idx], dict) else {}
            preset_key = str(ai_post.get('motionPreset') or fb['motionPreset']).strip()
            preset_meta = get_preset_meta(preset_key)
            merged.append({
                'index': idx + 1,
                'pillar': strip_emojis(str(ai_post.get('pillar') or fb['pillar']))[:40],
                'badge': strip_emojis(str(ai_post.get('badge') or fb['badge']))[:36],
                'headline': strip_emojis(str(ai_post.get('headline') or fb['headline']))[:90],
                'subheadline': strip_emojis(str(ai_post.get('subheadline') or fb['subheadline'])),
                'cta': strip_emojis(str(ai_post.get('cta') or fb['cta']))[:36],
                'layoutType': (
                    max(1, min(100, int(ai_post.get('layoutType'))))
                    if str(ai_post.get('layoutType', '')).isdigit()
                    else fb['layoutType']
                ),
                'overlayOpacity': fb['overlayOpacity'],
                'fontScale': 100,
                'imagePrompt': strip_emojis(str(ai_post.get('imagePrompt') or fb['imagePrompt'])),
                'imageUrl': None,
                'caption': strip_emojis(str(ai_post.get('caption') or fb['caption'])),
                'hashtags': strip_emojis(str(ai_post.get('hashtags') or fb['hashtags'])),
                'motionPreset': preset_meta['key'],
                'motionDirection': strip_emojis(str(ai_post.get('motionDirection') or preset_meta['default_direction'])),
            })
        return {'bio': bio, 'posts': merged, 'source': 'gemini'}

    return {'bio': fallback_bio, 'posts': fallback_posts, 'source': 'fallback'}


def generate_slide_image_server(
    tenant: Tenant,
    image_prompt: str,
    palette: dict,
) -> dict:
    """
    Generate single 4:5 editorial background image via Gemini through `ai_gateway`.
    Never exposes API keys; returns `image_url: None, source: 'procedural_fallback'`
    when Gemini image generation is unavailable or fails.
    """
    primary = palette.get('primary', '#1C1917')
    accent = palette.get('accent', '#C59B76')
    clean_prompt = strip_emojis(image_prompt or f"Editorial photography for {tenant.company_name}")
    full_prompt = (
        f"{clean_prompt}. Color harmony with {primary} and subtle {accent} highlights. "
        f"Commercial editorial photography, 4:5 vertical portrait framing, ultra sharp, "
        f"strictly NO text, NO letters, NO watermarks."
    )
    image_model = os.getenv('FEED_STUDIO_IMAGE_MODEL', DEFAULT_IMAGE_MODEL).strip() or DEFAULT_IMAGE_MODEL

    raw_resp = ai_gateway.call_gemini_generate_content(
        [{'text': full_prompt}],
        model=image_model,
        timeout=25.0,
        generation_config={'responseModalities': ['TEXT', 'IMAGE']},
    )

    if isinstance(raw_resp, dict):
        try:
            parts = raw_resp['candidates'][0]['content']['parts']
            for part in parts:
                inline = part.get('inlineData') or part.get('inline_data') or {}
                b64 = inline.get('data')
                if b64:
                    mime = inline.get('mimeType') or inline.get('mime_type') or 'image/png'
                    return {'image_url': f'data:{mime};base64,{b64}', 'source': 'gemini'}
        except (KeyError, IndexError, TypeError):
            pass

    # Fallback gratis otomatis via Pollinations AI (4:5 vertical editorial photo, 768x960)
    # saat kuota Gemini Image sedang limit (429 pada free tier).
    if os.getenv('FEED_STUDIO_DISABLE_POLLINATIONS', '').strip().lower() not in ('1', 'true', 'yes'):
        short_prompt = full_prompt[:320]
        seed = int(hashlib.sha256(f'{tenant.slug}:{short_prompt}'.encode('utf-8')).hexdigest()[:8], 16) % 1000000
        encoded = urllib.parse.quote(short_prompt, safe='')
        poll_url = f'https://image.pollinations.ai/prompt/{encoded}?width=768&height=960&nologo=true&seed={seed}'
        try:
            req = urllib.request.Request(
                poll_url,
                headers={
                    'User-Agent': (
                        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                        'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
                    ),
                    'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
                },
                method='GET',
            )
            with urllib.request.urlopen(req, timeout=20.0) as resp:
                img_bytes = resp.read()
                ctype = (resp.headers.get('Content-Type') or 'image/jpeg').split(';')[0].strip()
                if img_bytes and len(img_bytes) > 2000 and ctype.startswith('image/'):
                    b64 = base64.b64encode(img_bytes).decode('ascii')
                    return {'image_url': f'data:{ctype};base64,{b64}', 'source': 'pollinations_ai'}
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
            logger.warning('Pollinations AI server-side fetch failed (%s); returning direct CORS URL.', type(exc).__name__)
        # Jika IP datacenter VPS dibatasi Cloudflare, kembalikan URL langsung (CORS-enabled)
        # agar browser user yang memuat gambar AI-nya secara langsung.
        return {'image_url': poll_url, 'source': 'pollinations_ai_direct'}

    return {'image_url': None, 'source': 'procedural_fallback'}


def generate_slide_motion_server(tenant: Tenant, slide: dict, preset_key: str) -> dict:
    """Generate AI Motion Direction choreography prompt via `ai_gateway` using Motion Feed Skill."""
    preset = get_preset_meta(preset_key)
    prompt = build_motion_direction_prompt(
        brand_name=strip_emojis(tenant.company_name),
        brand_voice=strip_emojis(tenant.brand_voice or 'Profesional & Edukatif'),
        slide=slide,
        preset_key=preset['key'],
    )
    raw_resp = ai_gateway.call_gemini_generate_content(
        [{'text': prompt}],
        timeout=20.0,
        generation_config={'responseMimeType': 'application/json'},
    )
    parsed = None
    if isinstance(raw_resp, dict):
        if raw_resp.get('motionDirection'):
            parsed = raw_resp
        else:
            parsed = ai_gateway.extract_json_object(_extract_gemini_text(raw_resp))

    if parsed and parsed.get('motionDirection'):
        return {
            'motionPreset': preset['key'],
            'motionDirection': strip_emojis(str(parsed['motionDirection']))[:400],
            'source': 'gemini',
        }
    return {
        'motionPreset': preset['key'],
        'motionDirection': preset['default_direction'],
        'source': 'skill_default',
    }
