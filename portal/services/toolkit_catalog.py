"""
Curated Reference Catalogs for The Ultimate Content Creation Toolkit (Zero Emoji):
- Hook Bank (6 Kategori: Negativity, Curiosity, Controversy, List/Number, FOMO, Authority)
- Bank Ide Konten (Lintas Niche)
- Bank of CTA & CTV (Engagement, Authority, Sales)
- Kamus Istilah Sosmed
"""

HOOK_BANK_TEMPLATES = [
    {
        'category': 'NEGATIVITY',
        'template': 'Jangan [lakukan ini] kalau lo belum siap dengan [konsekuensinya]',
        'example': 'Jangan mulai promosi berbayar kalau admin WhatsApp masih balas di atas 15 menit.',
        'niche': 'Bisnis & Klinik',
    },
    {
        'category': 'NEGATIVITY',
        'template': '[Angka] kesalahan yang bikin [target] rugi [kerugian konkret]',
        'example': '5 kesalahan yang bikin klinik rugi puluhan juta dari iklan setiap bulan.',
        'niche': 'Edukasi',
    },
    {
        'category': 'CURIOSITY',
        'template': 'Gimana caranya [hasil luar biasa] tanpa [usaha besar yang umum]',
        'example': 'Gimana caranya tembus 100K views organik tanpa harus posting tiap hari.',
        'niche': 'Creator & UMKM',
    },
    {
        'category': 'CURIOSITY',
        'template': 'Part yang paling penting justru paling sering dilewatin',
        'example': 'Part yang paling penting di skincare brightening justru paling sering dilewatin.',
        'niche': 'Beauty & Health',
    },
    {
        'category': 'CONTROVERSY',
        'template': 'Unpopular opinion: [pendapat counter-intuitive]',
        'example': 'Unpopular opinion: viral tanpa funnel WhatsApp cuma buang waktu tim konten.',
        'niche': 'Strategi Bisnis',
    },
    {
        'category': 'CONTROVERSY',
        'template': 'Yang [industri] nggak mau lo tahu soal [topik]',
        'example': 'Yang agensi kreatif biasa nggak mau lo tahu soal biaya produksi konten.',
        'niche': 'Bisnis',
    },
    {
        'category': 'LIST_NUMBER',
        'template': '[Angka] tanda lo butuh [solusi] — cek satu per satu',
        'example': '5 tanda bisnis lo butuh sistem AI Customer Service 24/7 — cek satu per satu.',
        'niche': 'Edukasi',
    },
    {
        'category': 'LIST_NUMBER',
        'template': 'Step by step: cara [capai hasil] dalam [waktu]',
        'example': 'Step by step: cara rapikan pipeline konten 30 hari dalam 2 jam.',
        'niche': 'Produktivitas',
    },
    {
        'category': 'FOMO',
        'template': 'Kalau lo nggak mulai [tindakan] sekarang, kompetitor lo bakal [hasil]',
        'example': 'Kalau klinik lo belum pakai AI CS sekarang, prospek malam bakal lari ke sebelah.',
        'niche': 'Bisnis',
    },
    {
        'category': 'FOMO',
        'template': 'Slot [terbatas]: tersisa [angka] untuk periode ini',
        'example': 'Slot Paid Pilot 14-Hari tersisa 3 kuota bulan ini — klaim audit gratis sekarang.',
        'niche': 'Sales',
    },
    {
        'category': 'AUTHORITY',
        'template': 'Setelah analisis [angka] [item], gue nemuin pola ini',
        'example': 'Setelah analisis 500+ konten kompetitor & iklan aktif, kami nemuin 3 pola winning ini.',
        'niche': 'Case Study',
    },
    {
        'category': 'AUTHORITY',
        'template': 'Klien kami dapet [hasil] dalam [waktu] — ini sistemnya',
        'example': 'Klinik mitra kami pangkas respon WA ke 42 detik & naikkan booking 38% dalam 30 hari.',
        'niche': 'Case Study',
    },
]

IDEA_BANK_TEMPLATES = [
    {
        'niche': 'Bisnis & UMKM',
        'title': 'Behind the scenes proses layanan & standar kualitas tim',
        'funnel': 'ENGAGEMENT',
        'format': 'Reels',
        'example': 'Behind the scenes persiapan alat steril sebelum pasien pertama datang.',
    },
    {
        'niche': 'Bisnis & UMKM',
        'title': 'Testimoni & studi kasus transformasi klien nyata',
        'funnel': 'SALES',
        'format': 'Talking Head',
        'example': 'Studi kasus: dari 15% chat tidak terjawab menjadi 94% resolved otomatis.',
    },
    {
        'niche': 'Edukasi & Klinik',
        'title': 'Live debunk mitos populer di industri Anda',
        'funnel': 'AUTHORITY',
        'format': 'Talking Head',
        'example': 'Debunk mitos laser wajah bikin kulit tipis — fakta medisnya begini.',
    },
    {
        'niche': 'Edukasi & Klinik',
        'title': 'Perbandingan paket atau metode A vs B secara objektif',
        'funnel': 'AUTHORITY',
        'format': 'Carousel',
        'example': 'Pico Laser vs Chemical Peeling: mana yang tepat untuk flek membandel?',
    },
    {
        'niche': 'Personal Brand',
        'title': 'Kesalahan terbesar saat memulai & pelajaran pentingnya',
        'funnel': 'ENGAGEMENT',
        'format': 'Storytelling',
        'example': 'Kesalahan terbesar pemilik bisnis saat rekrut tim digital eceran.',
    },
    {
        'niche': 'Sales & Konversi',
        'title': '7 pertanyaan yang paling sering ditanyakan sebelum membeli/booking',
        'funnel': 'SALES',
        'format': 'Carousel',
        'example': '7 pertanyaan wajib sebelum Anda daftar paket treatment atau layanan kami.',
    },
]

CTA_CTV_TEMPLATES = [
    {'layer': 'ENGAGEMENT', 'type': 'CTV', 'template': 'Save ini buat dibaca lagi pas lo mau evaluasi konten bulanan.'},
    {'layer': 'ENGAGEMENT', 'type': 'CTA', 'template': 'Drop niche bisnis lo di kolom komentar — tim kami kasih 1 ide hook gratis.'},
    {'layer': 'AUTHORITY', 'type': 'CTV', 'template': 'DM kata "SYSTEM" atau klik link di bio untuk dapat checklist lengkapnya.'},
    {'layer': 'AUTHORITY', 'type': 'CTV', 'template': 'Share ke partner bisnis lo biar berhenti ngejar vanity metrics.'},
    {'layer': 'SALES', 'type': 'CTV', 'template': 'Klik link di bio untuk klaim Free Audit CS WhatsApp & slot Paid Pilot 14-Hari.'},
    {'layer': 'SALES', 'type': 'CTV', 'template': 'Balas "AUDIT" via WhatsApp untuk dapatkan laporan 1-halaman kecepatan respon bisnis Anda.'},
]

GLOSSARY_TERMS = [
    {'term': 'FLSR Framework', 'category': 'Strategi', 'meaning': 'Finding, Listing, Sorting, Recreating — metode riset referensi viral terukur sebelum produksi.'},
    {'term': 'HTPC Structure', 'category': 'Produksi', 'meaning': 'Hook (3 detik), Tension (perkuat masalah), Payoff (solusi bernilai), Call to Value (penutup).'},
    {'term': 'Save Rate', 'category': 'Metrik', 'meaning': 'Rasio jumlah Save dibanding Views; indikator utama konten Authority (>5% = Winning).'},
    {'term': 'CTV (Call to Value)', 'category': 'Monetisasi', 'meaning': 'Ajakan bertindak yang menawarkan nilai konkret (checklist, audit, template) alih-alih sekadar minta follow.'},
    {'term': 'Product Opportunity Score', 'category': 'Ads Spy', 'meaning': 'Skor 0-100 berbasis durasi iklan aktif, variasi kreatif, engagement, dan jumlah CTA terdeteksi.'},
    {'term': 'Vanity Metric', 'category': 'Metrik', 'meaning': 'Angka tinggi (views/likes) yang tidak berkontribusi langsung ke leads WhatsApp atau closing.'},
]


ROADMAP_PHASES = [
    {
        'index': 1, 'key': 'FASE1', 'name': 'Fondasi & Awareness', 'start_week': 1, 'end_week': 13,
        'theme': 'Membangun kehadiran, kepercayaan awal, dan jangkauan audiens ideal sesuai niche Ikigai.',
        'focus': 'Dominan Engagement: behind the scenes, storytelling, edukasi ringan, pertanyaan umum audiens.',
        'goal': 'Menemukan hook dan format yang paling menarik perhatian',
    },
    {
        'index': 2, 'key': 'FASE2', 'name': 'Authority & Edukasi', 'start_week': 14, 'end_week': 26,
        'theme': 'Menjadi rujukan terpercaya melalui bukti, studi kasus, data, dan edukasi mendalam.',
        'focus': 'Dominan Authority: studi kasus, debunk mitos, perbandingan objektif, konten yang layak di-save.',
        'goal': 'Menaikkan Save Rate di atas 5% dan membangun kepercayaan',
    },
    {
        'index': 3, 'key': 'FASE3', 'name': 'Konversi & Sales', 'start_week': 27, 'end_week': 39,
        'theme': 'Mengubah audiens yang sudah percaya menjadi prospek dan pelanggan.',
        'focus': 'Dominan Sales: penawaran, testimoni, FAQ sebelum membeli, CTV bernilai konkret (audit, konsultasi).',
        'goal': 'Menghasilkan leads dan konsultasi dari konten',
    },
    {
        'index': 4, 'key': 'FASE4', 'name': 'Optimasi & Scale', 'start_week': 40, 'end_week': 52,
        'theme': 'Mereplikasi pola konten pemenang dan menghentikan format yang tidak berjalan.',
        'focus': 'Variasi dari topik, hook, dan format yang terbukti Winning; evaluasi tahunan.',
        'goal': 'Menggandakan konten Winning dan menutup tahun dengan data yang jelas',
    },
]


def phase_for_week(week: int) -> dict:
    for ph in ROADMAP_PHASES:
        if ph['start_week'] <= int(week or 1) <= ph['end_week']:
            return ph
    return ROADMAP_PHASES[-1]


def build_roadmap(plans) -> list[dict]:
    """Summarise each roadmap phase from a list of ToolkitContentPlan objects."""
    result = []
    for ph in ROADMAP_PHASES:
        items = [p for p in plans if p.week_number and ph['start_week'] <= p.week_number <= ph['end_week']]
        posted = [p for p in items if p.views > 0]
        result.append({
            **ph,
            'total': len(items),
            'posted': len(posted),
            'winning': sum(1 for p in posted if p.verdict == 'WINNING'),
            'good': sum(1 for p in posted if p.verdict == 'GOOD'),
            'stop': sum(1 for p in posted if p.verdict == 'STOP'),
            'progress_pct': int(round(len(posted) / len(items) * 100)) if items else 0,
        })
    return result
