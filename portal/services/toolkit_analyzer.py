"""
Services for The Ultimate Content Toolkit & All-in-One Ads Intelligence Dashboard (AdSpy AI):
- Otomatisasi analisis AI (Gemini/OpenAI jika API key tersedia, atau deterministic fallback berbasis Brand DNA)
- Mendukung kurasi/override manual Admin SPOC dan publikasi ke dashboard klien berlangganan
- Perhitungan Product Opportunity Score & Performance Tracker Verdict otomatis
"""
import json
import os
import urllib.request
from django.utils import timezone

from portal.models import AdSpyItem, ContentToolkitProfile, Tenant, ToolkitContentPlan
from portal.services.ai_gateway import generate_gemini_json
from portal.services.socify_strategist import strip_emojis


def _try_llm_json(prompt: str) -> dict | None:
    """Panggil Gemini (multi-key failover) atau OpenAI jika API key tersedia; aman fallback None di lokal."""
    gemini_result = generate_gemini_json(prompt)
    if gemini_result:
        return gemini_result

    api_key = (os.environ.get('OPENAI_API_KEY') or '').strip()
    if not api_key:
        return None
    try:
        req = urllib.request.Request(
            'https://api.openai.com/v1/chat/completions',
            data=json.dumps({
                'model': os.environ.get('OPENAI_MODEL', 'gpt-4o-mini'),
                'messages': [
                    {'role': 'system', 'content': 'Respond ONLY with valid JSON object without markdown.'},
                    {'role': 'user', 'content': prompt},
                ],
                'temperature': 0.4,
            }).encode('utf-8'),
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            },
            method='POST',
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            body = json.loads(resp.read().decode('utf-8'))
            raw = body['choices'][0]['message']['content']
            return json.loads(raw)
    except Exception:
        return None


def auto_analyze_toolkit_profile(tenant: Tenant, user=None, use_llm: bool = True) -> ContentToolkitProfile:
    """
    Menganalisis & mengisi otomatis Ikigai 4 Kuadran, Niche & Value Statement,
    serta Audience Profile (ICP) berdasarkan Business & Marketing DNA milik Tenant.
    """
    profile, _ = ContentToolkitProfile.objects.get_or_create(tenant=tenant)
    industry = strip_emojis(tenant.industry_type or 'Klinik & Bisnis Jasa')
    desc = strip_emojis(tenant.business_description or f'Layanan unggulan {tenant.company_name}')
    aud = strip_emojis(tenant.target_audience or 'Pemilik bisnis & pelanggan potensial usia 23-40 tahun')
    voice = strip_emojis(tenant.brand_voice or 'Profesional, Edukatif & Empatik')
    strategy = strip_emojis(tenant.marketing_strategy or 'Konversi prospek ke WhatsApp dalam < 2 menit')

    llm_data = (
        _try_llm_json(
            f"Buat analisis Ikigai & Audience Profile JSON (keys: niche_final, core_value, bio_formula, "
            f"persona_name, age_range, pain_points, desires, persona_statement) untuk brand {tenant.company_name} "
            f"industri {industry}, deskripsi {desc}, audiens {aud}."
        )
        if use_llm
        else None
    )

    if llm_data and isinstance(llm_data, dict):
        profile.niche_final = strip_emojis(str(llm_data.get('niche_final') or profile.niche_final))[:255]
        profile.core_value = strip_emojis(str(llm_data.get('core_value') or profile.core_value))
        profile.bio_formula = strip_emojis(str(llm_data.get('bio_formula') or profile.bio_formula))
        profile.persona_name = strip_emojis(str(llm_data.get('persona_name') or 'Persona Utama'))[:120]
        profile.age_range = strip_emojis(str(llm_data.get('age_range') or '24 - 40 tahun'))[:60]
        profile.pain_points = strip_emojis(str(llm_data.get('pain_points') or ''))
        profile.desires = strip_emojis(str(llm_data.get('desires') or ''))
        profile.persona_statement = strip_emojis(str(llm_data.get('persona_statement') or ''))
    else:
        profile.ikigai_love = [
            f"Edukasi pelanggan di sektor {industry}",
            'Berbagi studi kasus & hasil nyata layanan',
            'Membangun kepercayaan jangka panjang tanpa hard-sell agresif',
        ]
        profile.ikigai_skill = [
            f"Eksekusi operasional & layanan {tenant.company_name}",
            'Penanganan konsultasi cepat via WhatsApp & AI',
            'Penyusunan materi visual & penawaran terstruktur',
        ]
        profile.ikigai_world_needs = [
            'Informasi harga, jadwal, & solusi yang transparan tanpa menunggu lama',
            'Panduan praktis sebelum mengambil keputusan pembelian/booking',
        ]
        profile.ikigai_paid_for = [
            f"Paket layanan & retainer unggulan {tenant.company_name}",
            'Konsultasi privat & program bundling bernilai tinggi',
        ]
        profile.niche_final = f"{industry} — Solusi Terpercaya & Respon Cepat untuk {aud[:80]}"[:255]
        profile.core_value = (
            f"Membantu {aud} mendapatkan solusi terbaik dari {tenant.company_name} "
            f"secara transparan ({desc[:140]})."
        )
        profile.bio_formula = (
            f"{tenant.company_name} | {industry}\n"
            f"Respon Konsultasi <2 Menit · {voice}\n"
            f"Klik link di bio untuk klaim penawaran & jadwal konsultasi."
        )
        profile.persona_name = 'Sinta (Prospek Ideal)'
        profile.age_range = '24 - 40 tahun'
        profile.gender_focus = 'Mayoritas Wanita & Pengambil Keputusan Keluarga (70% / 30%)'
        profile.location_focus = 'Kalimantan Timur & Kota Besar Indonesia'
        profile.occupation = 'Profesional, Pemilik Bisnis, & Karyawan Swasta'
        profile.income_range = 'Rp 6 - 20 juta / bulan'
        profile.primary_platforms = 'Instagram Reels + TikTok + WhatsApp'
        profile.active_hours = 'Pagi 07.00-08.30 · Malam 19.30-23.00 WITA'
        profile.pain_points = f"Bingung memilih penyedia {industry} yang terpercaya, takut salah harga, dan sering tidak dibalas saat chat malam."
        profile.desires = 'Mendapat hasil nyata yang terukur, penjelasan jujur, dan proses booking cepat tanpa ribet.'
        profile.fears = 'Takut kecewa dengan kualitas layanan atau biaya tersembunyi.'
        profile.language_style = voice
        profile.buying_triggers = strategy
        profile.persona_statement = (
            f"{profile.persona_name}, usia {profile.age_range}, aktif di Instagram & TikTok pada malam hari. "
            f"Membutuhkan layanan {industry} yang responsif (<2 menit di WhatsApp), transparan soal hasil, dan didukung bukti nyata."
        )

    profile.analysis_mode = 'AUTO'
    profile.is_published_to_client = True
    profile.last_analyzed_at = timezone.now()
    if user and getattr(user, 'is_authenticated', False):
        profile.last_analyzed_by = user
    profile.save()
    return profile


def auto_analyze_ad_spy_item(ad_item: AdSpyItem, tenant: Tenant, user=None, use_llm: bool = True) -> AdSpyItem:
    """
    Membedah iklan kompetitor (AI Ad Analyzer): Hook, Pain Point, Desire, Copywriting,
    Marketing Angle, CTA, Creative Strategy, Landing Page, & Generate Similar Ad.
    """
    brand_name = strip_emojis(tenant.company_name)
    brand_voice = strip_emojis(tenant.brand_voice or 'Profesional & Edukatif')
    ad_title = strip_emojis(ad_item.ad_title)
    niche = strip_emojis(ad_item.niche or tenant.industry_type)
    product = strip_emojis(ad_item.product_name or ad_title)

    llm_data = (
        _try_llm_json(
            f"Analisis iklan kompetitor berikut untuk brand {brand_name} ({niche}). "
            f"Judul iklan: {ad_title}, Advertiser: {ad_item.advertiser_name}, Platform: {ad_item.platform}. "
            f"Kembalikan JSON dengan keys: ai_hook, ai_pain_point, ai_desire, ai_copywriting, "
            f"ai_marketing_angle, ai_cta, ai_creative_strategy, ai_landing_page_analysis, ai_similar_ad_concept."
        )
        if use_llm
        else None
    )

    if llm_data and isinstance(llm_data, dict):
        for field in (
            'ai_hook', 'ai_pain_point', 'ai_desire', 'ai_copywriting',
            'ai_marketing_angle', 'ai_cta', 'ai_creative_strategy',
            'ai_landing_page_analysis', 'ai_similar_ad_concept',
        ):
            if llm_data.get(field):
                setattr(ad_item, field, strip_emojis(str(llm_data[field])))
    else:
        ad_item.ai_hook = (
            f"Pola Hook 3 Detik ({ad_item.get_ad_format_display()}): Memanggil masalah spesifik audiens {niche} "
            f"di kalimat pertama sebelum menawarkan '{product}'."
        )
        ad_item.ai_pain_point = (
            f"Audiens {niche} lelah mencoba solusi yang hasilnya lambat, mahal, atau tidak transparan di awal."
        )
        ad_item.ai_desire = (
            f"Ingin hasil terlihat nyata dalam waktu terukur dengan panduan ahli dan konsultasi cepat."
        )
        ad_item.ai_copywriting = (
            f"Struktur Problem-Agitation-Solution (PAS): dibuka dengan pertanyaan relatable, "
            f"diperkuat social proof ({ad_item.active_days} hari aktif, {ad_item.creative_variations} variasi kreatif), lalu diarahkan ke penawaran."
        )
        ad_item.ai_marketing_angle = (
            f"Direct-Response Authority Angle ({ad_item.get_platform_display()}): Menggabungkan edukasi singkat + bukti hasil sebelum CTA."
        )
        ad_item.ai_cta = f"Klik untuk konsultasi & klaim promo {product} via WhatsApp ({ad_item.cta_count} variasi CTA)."
        ad_item.ai_creative_strategy = (
            f"Visual pembuka kontras tinggi dengan subtitle besar di 3 detik pertama, "
            f"didukung {ad_item.creative_variations} iterasi kreatif untuk mencegah ad fatigue."
        )
        ad_item.ai_landing_page_analysis = (
            f"Landing page ({ad_item.landing_page_url or 'Direct WA Funnel'}) memfokuskan 1 penawaran utama "
            f"dengan tombol konversi di atas fold untuk memangkas drop-off."
        )
        ad_item.ai_similar_ad_concept = generate_similar_ad_concept(ad_item, tenant)

    ad_item.product_opportunity_score = ad_item.compute_opportunity_score()
    ad_item.analysis_source = 'AUTO_AI'
    if user and getattr(user, 'is_authenticated', False):
        ad_item.analyzed_by = user
    ad_item.save()
    return ad_item


def generate_similar_ad_concept(ad_item: AdSpyItem, tenant: Tenant) -> str:
    """Menghasilkan konsep iklan original milik Tenant berdasarkan pola strategi iklan referensi."""
    brand = strip_emojis(tenant.company_name)
    voice = strip_emojis(tenant.brand_voice or 'Profesional & Empatik')
    usp = strip_emojis(tenant.business_description or f'layanan unggulan {brand}')[:160]
    return (
        f"[KONSEP ORIGINAL UNTUK {brand.upper()}]\n"
        f"- Tone: {voice}\n"
        f"- Hook 3 Detik: \"Masih ragu soal {ad_item.niche}? Ini alasan klien {brand} bisa dapat hasil lebih terukur tanpa coba-coba.\"\n"
        f"- Body (Tension & Payoff): Tampilkan bukti nyata & keunggulan {brand} ({usp}).\n"
        f"- CTA/CTV: \"Balas 'KONSULTASI' via WhatsApp sekarang — tim AI & SPOC kami respon < 2 menit 24/7.\""
    )


def recompute_tracker_verdicts(tenant: Tenant) -> dict:
    """
    Logika Verdict Otomatis Performance Tracker (mengacu pada The Ultimate Content Toolkit):
    - WINNING: Views > rata-rata brand DAN Save Rate > 5%
    - GOOD: Views > rata-rata brand
    - STOP: Views < 50% rata-rata brand
    - OPTIMASI: Di bawah rata-rata namun >= 50% rata-rata
    """
    plans = list(ToolkitContentPlan.objects.filter(tenant=tenant))
    posted_views = [p.views for p in plans if p.views > 0]
    avg_views = (sum(posted_views) / len(posted_views)) if posted_views else 0.0

    counts = {'WINNING': 0, 'GOOD': 0, 'OPTIMASI': 0, 'STOP': 0}
    now_dt = timezone.now()

    for plan in plans:
        save_rate = round((plan.saves / plan.views) * 100.0, 2) if plan.views > 0 else 0.0
        plan.save_rate_pct = save_rate
        if not plan.verdict_override and plan.views > 0 and avg_views > 0:
            if plan.views > avg_views and save_rate > 5.0:
                plan.verdict = 'WINNING'
            elif plan.views > avg_views:
                plan.verdict = 'GOOD'
            elif plan.views < (0.5 * avg_views):
                plan.verdict = 'STOP'
            else:
                plan.verdict = 'OPTIMASI'
            plan.evaluated_at = now_dt
        plan.save()
        counts[plan.verdict] = counts.get(plan.verdict, 0) + 1

    return {
        'total_plans': len(plans),
        'avg_views': round(avg_views, 1),
        'counts': counts,
    }
