"""
AI Competitor Research Generator — konsep seragam dengan Content Toolkit:
- Berbasis Ikigai Niche & Audience Profile (ICP) milik Tenant + target kompetitor opsional
- Menghasilkan 6-8 riset iklan kompetitor lintas platform (Meta, TikTok, Instagram, Google)
- Lengkap dengan 9 poin bedah strategi AI Ad Analyzer & Generate Similar Ad
- Mendukung progress callback 3 tahap & deterministic fallback (zero-emoji)
"""
import json
import logging

from django.utils import timezone

from portal.models import AdSpyItem, ContentToolkitProfile, Tenant
from portal.services.ai_gateway import generate_gemini_json
from portal.services.socify_strategist import strip_emojis
from portal.services.toolkit_analyzer import generate_similar_ad_concept

logger = logging.getLogger(__name__)

COMPETITOR_STEPS = [
    {
        'key': 'STEP1',
        'index': 1,
        'name': 'Pemetaan Kompetitor & Niche',
        'theme': 'Mengidentifikasi brand pembanding dan positioning iklan sesuai Ikigai & ICP tenant.',
    },
    {
        'key': 'STEP2',
        'index': 2,
        'name': 'Riset Materi Iklan & Funnel',
        'theme': 'Menyusun format kreatif, durasi aktif, variasi CTA, dan pola landing page kompetitor.',
    },
    {
        'key': 'STEP3',
        'index': 3,
        'name': 'AI Ad Analyzer & Konsep Tandingan',
        'theme': 'Membedah Hook, Pain Point, Desire, Angle, dan membuat konsep Similar Ad original.',
    },
]

VALID_PLATFORMS = {'META', 'TIKTOK', 'INSTAGRAM', 'GOOGLE'}
VALID_FORMATS = {'VIDEO', 'IMAGE', 'CAROUSEL'}


def _build_prompt(
    tenant: Tenant,
    profile: ContentToolkitProfile,
    focus_platforms: list[str],
) -> str:
    niche = strip_emojis(profile.niche_final or tenant.industry_type or 'Bisnis & Jasa')
    core_value = strip_emojis(profile.core_value or tenant.business_description or '-')
    biz_desc = strip_emojis(tenant.business_description or '-')
    target_aud = strip_emojis(tenant.target_audience or profile.persona_statement or '-')
    brand_voice = strip_emojis(tenant.brand_voice or profile.language_style or 'Profesional & Edukatif')
    mkt_strategy = strip_emojis(tenant.marketing_strategy or profile.buying_triggers or '-')
    guidelines = strip_emojis(tenant.content_guidelines or '-')
    visual_notes = strip_emojis(tenant.visual_identity_notes or '-')
    persona = strip_emojis(profile.persona_name or 'Prospek Ideal')
    pain = strip_emojis(profile.pain_points or target_aud or '-')
    desires = strip_emojis(profile.desires or '-')
    platforms_str = ', '.join(focus_platforms) if focus_platforms else 'META, TIKTOK, INSTAGRAM, GOOGLE'

    return f"""Kamu adalah Senior Ads Intelligence & Competitor Researcher.

KONFIGURASI BISNIS & PANDUAN KONTEN TENANT (SUDAH TERKONFIGURASI):
- Nama Brand: {strip_emojis(tenant.company_name)}
- Industri / Niche Ikigai: {niche}
- Deskripsi Bisnis & USP: {biz_desc}
- Target Audiens & Demografi: {target_aud}
- Brand Voice: {brand_voice}
- Strategi Marketing & CTA: {mkt_strategy}
- Panduan Konten & Pilar: {guidelines}
- Identitas Visual: {visual_notes}
- Core Value Ikigai: {core_value}
- Target Persona (ICP): {persona} ({strip_emojis(profile.age_range or '24-40 tahun')})
- Pain Points Audiens: {pain}
- Desires Audiens: {desires}

INSTRUKSI RISET KOMPETITOR:
- Otomatis identifikasi 3-4 tipe/nama brand kompetitor paling relevan di Indonesia berdasarkan Konfigurasi Bisnis, Niche, dan Target Audiens di atas.
- Platform yang diriset: {platforms_str}
- Hasilkan TEPAT 6 item iklan kompetitor yang realistis, bervariasi platform dan formatnya.
- Setiap item wajib punya field JSON berikut:
  - platform: salah satu dari ["META", "TIKTOK", "INSTAGRAM", "GOOGLE"]
  - ad_format: salah satu dari ["VIDEO", "IMAGE", "CAROUSEL"]
  - advertiser_name: nama brand kompetitor yang realistis
  - brand_domain: domain website/akun (contoh: brandkompetitor.id)
  - ad_title: judul kampanye iklan kompetitor (spesifik, bukan generik)
  - product_name: nama produk/layanan yang diiklankan
  - niche: kategori niche singkat
  - active_days: integer 7..45
  - creative_variations: integer 2..12
  - cta_count: integer 1..4
  - engagement_score: angka 65..95
  - is_trending: boolean
  - ai_hook: kalimat hook pembuka 3 detik iklan kompetitor
  - ai_pain_point: masalah pembeli yang disentuh iklan tersebut
  - ai_desire: keinginan target pasar yang dijanjikan
  - ai_copywriting: struktur copywriting (misal PAS/AIDA) yang digunakan
  - ai_marketing_angle: angle pemasaran utama
  - ai_cta: contoh ajakan bertindak
  - ai_creative_strategy: konsep visual/video yang dipakai
  - ai_landing_page_analysis: analisis alur landing page / WA funnel kompetitor
  - ai_similar_ad_concept: konsep iklan tandingan ORIGINAL untuk {strip_emojis(tenant.company_name)} (bukan menjiplak)

ATURAN KETAT:
- Dilarang memakai emoji sama sekali.
- Bahasa Indonesia profesional.
- Kembalikan HANYA JSON array valid berisi 6 objek, tanpa markdown atau teks tambahan."""


def _parse_gemini_array(result) -> list[dict] | None:
    if not result:
        return None
    if isinstance(result, dict) and isinstance(result.get('items'), list):
        return result['items']
    if isinstance(result, dict):
        try:
            text = result['candidates'][0]['content']['parts'][0]['text'].strip()
            if text.startswith('```'):
                lines = text.splitlines()
                if lines and lines[0].startswith('```'):
                    lines = lines[1:]
                if lines and lines[-1].strip().startswith('```'):
                    lines = lines[:-1]
                text = '\n'.join(lines).strip()
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return parsed
            if isinstance(parsed, dict) and isinstance(parsed.get('items'), list):
                return parsed['items']
        except (KeyError, IndexError, json.JSONDecodeError, TypeError) as exc:
            logger.warning("Failed parsing competitor Gemini response: %s", exc)
    return None


def _fallback_items(
    tenant: Tenant,
    profile: ContentToolkitProfile,
    focus_platforms: list[str],
) -> list[dict]:
    brand = strip_emojis(tenant.company_name)
    niche = strip_emojis(profile.niche_final or tenant.industry_type or 'Layanan Spesialis')[:80]
    pain = strip_emojis(profile.pain_points or tenant.target_audience or 'bingung memilih penyedia terpercaya & harga tidak transparan')[:120]
    platforms = [p for p in (focus_platforms or ['META', 'TIKTOK', 'INSTAGRAM', 'GOOGLE']) if p in VALID_PLATFORMS]
    if not platforms:
        platforms = ['META', 'TIKTOK', 'INSTAGRAM', 'GOOGLE']

    templates = [
        (f"Kompetitor Prima {niche[:24]}", "primakompetitor.id", "VIDEO", f"Kampanye Edukasi & Bukti Hasil {niche[:30]}", 28, 7, 3, 88.0, True),
        (f"Studio Nusantara {niche[:20]}", "studionusantara.id", "CAROUSEL", f"Promo Paket Hemat & Konsultasi Cepat", 19, 5, 2, 82.0, True),
        (f"Klinik/Brand Sentral", "sentralbrand.co.id", "VIDEO", f"UGC Testimoni Pelanggan & Before-After", 34, 9, 3, 91.0, True),
        (f"Mitra Digital Lokal", "mitralokal.id", "IMAGE", f"Penawaran Terbatas Akhir Bulan (Direct WA)", 14, 4, 2, 76.0, False),
        (f"Hub Spesialis Regional", "hubspesialis.id", "VIDEO", f"Debunk Mitos & Perbandingan Paket Layanan", 22, 6, 2, 84.0, False),
        (f"Leader Pasar Kategori", "leaderkategori.id", "CAROUSEL", f"Checklist 5 Poin Sebelum Memilih {niche[:26]}", 16, 4, 2, 79.0, False),
    ]

    items = []
    for idx, (adv, dom, fmt, title, days, vars_c, cta_c, eng, trend) in enumerate(templates):
        plat = platforms[idx % len(platforms)]
        items.append({
            'platform': plat,
            'ad_format': fmt,
            'advertiser_name': adv,
            'brand_domain': dom,
            'ad_title': title,
            'product_name': niche[:60],
            'niche': niche[:60],
            'active_days': days,
            'creative_variations': vars_c,
            'cta_count': cta_c,
            'engagement_score': eng,
            'is_trending': trend,
            'ai_hook': f"Masih mengalami masalah {pain[:70]}? Ini cara {adv} menyelesaikannya tanpa ribet.",
            'ai_pain_point': f"Audiens lelah dengan proses lambat, biaya tersembunyi, dan hasil yang tidak terukur.",
            'ai_desire': f"Mendapatkan solusi cepat, transparan, dan terbukti berhasil untuk kebutuhan {niche[:40]}.",
            'ai_copywriting': f"Struktur Problem-Agitation-Solution (PAS) dengan {vars_c} variasi hook dan social proof di pertengahan iklan.",
            'ai_marketing_angle': f"Authority & Risk-Reversal ({plat}): menonjolkan jaminan kualitas dan respon konsultasi cepat.",
            'ai_cta': f"Klik untuk konsultasi gratis & cek estimasi biaya via WhatsApp.",
            'ai_creative_strategy': f"Format {fmt} dengan teks pembuka kontras tinggi di 3 detik pertama dan bukti visual nyata.",
            'ai_landing_page_analysis': f"Mengarahkan trafik dari {dom} langsung ke form singkat / WhatsApp dengan 1 penawaran utama.",
            'ai_similar_ad_concept': (
                f"[KONSEP TANDINGAN UNTUK {brand.upper()}]\n"
                f"- Hook 3 Detik: \"Sebelum pilih {niche[:30]}, cek 3 standar ini biar nggak salah langkah.\"\n"
                f"- Angle: Tonjolkan keunggulan & respon <2 menit milik {brand}.\n"
                f"- CTV: \"Chat WhatsApp {brand} sekarang untuk audit/konsultasi awal gratis.\""
            ),
        })
    return items


def generate_competitor_research(
    tenant: Tenant,
    user=None,
    progress=None,
) -> dict:
    """
    Jalankan riset kompetitor AI langsung dari Konfigurasi Bisnis & Panduan Konten + Ikigai/ICP tenant.
    """
    profile, _ = ContentToolkitProfile.objects.get_or_create(tenant=tenant)
    platforms = ['META', 'TIKTOK', 'INSTAGRAM', 'GOOGLE']

    if progress:
        progress('STEP1', 'running', 25)

    prompt = _build_prompt(tenant, profile, platforms)

    if progress:
        progress('STEP1', 'done', 100)
        progress('STEP2', 'running', 40)

    raw_res = generate_gemini_json(prompt, timeout=60.0)
    parsed = _parse_gemini_array(raw_res)

    ai_count = 0
    fallback_count = 0
    rows: list[dict] = []

    if parsed:
        for item in parsed[:8]:
            if isinstance(item, dict) and item.get('ad_title'):
                rows.append(item)
                ai_count += 1

    if progress:
        progress('STEP2', 'done', 100)
        progress('STEP3', 'running', 50)

    if len(rows) < 6:
        fb = _fallback_items(tenant, profile, platforms)
        needed = 6 - len(rows)
        rows.extend(fb[:needed])
        fallback_count += needed

    created_ids = []
    today = timezone.localdate()
    for item in rows:
        plat = str(item.get('platform', 'META')).upper()
        if plat not in VALID_PLATFORMS:
            plat = 'META'
        fmt = str(item.get('ad_format', 'VIDEO')).upper()
        if fmt not in VALID_FORMATS:
            fmt = 'VIDEO'

        def _int(val, default, lo, hi):
            try:
                return max(lo, min(hi, int(val)))
            except (TypeError, ValueError):
                return default

        def _float(val, default, lo, hi):
            try:
                return max(lo, min(hi, float(val)))
            except (TypeError, ValueError):
                return default

        ad = AdSpyItem(
            tenant=tenant,
            platform=plat,
            country='Indonesia',
            niche=strip_emojis(str(item.get('niche') or profile.niche_final or tenant.industry_type or 'Bisnis'))[:80],
            ad_format=fmt,
            status='ACTIVE',
            is_trending=bool(item.get('is_trending', False)),
            period_bucket='7D',
            advertiser_name=strip_emojis(str(item.get('advertiser_name') or 'Kompetitor Riset'))[:150],
            brand_domain=strip_emojis(str(item.get('brand_domain') or ''))[:180],
            ad_title=strip_emojis(str(item.get('ad_title') or 'Kampanye Iklan Kompetitor'))[:255],
            product_name=strip_emojis(str(item.get('product_name') or ''))[:180],
            active_days=_int(item.get('active_days'), 18, 1, 180),
            creative_variations=_int(item.get('creative_variations'), 4, 1, 30),
            cta_count=_int(item.get('cta_count'), 2, 1, 10),
            engagement_score=_float(item.get('engagement_score'), 80.0, 10.0, 100.0),
            ai_hook=strip_emojis(str(item.get('ai_hook') or '')),
            ai_pain_point=strip_emojis(str(item.get('ai_pain_point') or '')),
            ai_desire=strip_emojis(str(item.get('ai_desire') or '')),
            ai_copywriting=strip_emojis(str(item.get('ai_copywriting') or '')),
            ai_marketing_angle=strip_emojis(str(item.get('ai_marketing_angle') or '')),
            ai_cta=strip_emojis(str(item.get('ai_cta') or ''))[:255],
            ai_creative_strategy=strip_emojis(str(item.get('ai_creative_strategy') or '')),
            ai_landing_page_analysis=strip_emojis(str(item.get('ai_landing_page_analysis') or '')),
            ai_similar_ad_concept=strip_emojis(str(item.get('ai_similar_ad_concept') or '')),
            analysis_source='AUTO_AI',
            is_published_to_client=True,
            first_seen_date=today,
            analyzed_by=user if (user and getattr(user, 'is_authenticated', False)) else None,
        )
        if not ad.ai_similar_ad_concept:
            ad.ai_similar_ad_concept = generate_similar_ad_concept(ad, tenant)
        ad.product_opportunity_score = ad.compute_opportunity_score()
        ad.save()
        created_ids.append(ad.id)

    if progress:
        progress('STEP3', 'done', 100)

    logger.info(
        "Generated competitor research for %s: total=%d (AI=%d, fallback=%d)",
        tenant.company_name, len(created_ids), ai_count, fallback_count,
    )
    return {
        'total_created': len(created_ids),
        'ai_generated': ai_count,
        'fallback_generated': fallback_count,
        'created_ids': created_ids,
    }
