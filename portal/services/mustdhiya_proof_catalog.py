"""
Katalog terverifikasi untuk Rekam Jejak Pendapatan, Portofolio Proyek,
Bukti Transfer Bank, Mitra Ekosistem, dan Sertifikat Prestasi
PT Mustdhiya Teknologi Indonesia (MDT).
"""

from pathlib import Path
from django.conf import settings


MEDIA_PROOF_ROOT = Path(settings.BASE_DIR) / 'portal' / 'static' / 'portal' / 'media_proof'


def _format_idr(amount: int) -> str:
    """Format nominal Rupiah dengan pemisah titik gaya Indonesia."""
    return f"Rp {amount:,.0f}".replace(',', '.')


# ---------------------------------------------------------------------------
# 1. VERIFIED PROJECT TRANSFER LEDGER (Audited directly from PDF & Receipts)
# ---------------------------------------------------------------------------
VERIFIED_PROJECT_TRANSFERS = [
    {
        'id': 'pt-bmg-t1-pdf',
        'title': 'Invoice & Transfer Resmi PT Berkarya Maju Gemilang (Termin 1)',
        'client': 'PT Berkarya Maju Gemilang',
        'project': 'bmg.co.id & Sistem Korporat',
        'date_label': '20 Agu 2025',
        'date_iso': '2025-08-20',
        'month_label': 'Agu 2025',
        'year': '2025',
        'channel': 'BCA BI-FAST -> BRI',
        'ref_code': '25082002186740',
        'amount': 14625000,
        'amount_display': 'Rp 14.625.000',
        'flow_type': 'income',
        'file_type': 'pdf',
        'static_path': 'portal/media_proof/invoice/proyek/MUSTDHIYA TECHNOLOGY (20.08.25).pdf',
        'notes': 'Dokumen resmi status transaksi BCA ke rekening Muhammad Fauzan Nur Ilham (BRI Samarinda).',
    },
    {
        'id': 'pt-bmg-t1-brimo',
        'title': 'Notifikasi BRImo Masuk — PT Berkarya Maju Gemilang',
        'client': 'PT Berkarya Maju Gemilang',
        'project': 'bmg.co.id (Konfirmasi App BRImo)',
        'date_label': '20 Agu 2025',
        'date_iso': '2025-08-20',
        'month_label': 'Agu 2025',
        'year': '2025',
        'channel': 'BRImo Push Notification',
        'ref_code': 'BFST456601002849503',
        'amount': 0,  # Konfirmasi untuk transaksi pt-bmg-t1-pdf (tidak dihitung ganda)
        'display_nominal': 'Rp 14.625.000',
        'amount_display': 'Rp 14.625.000 (Konfirmasi)',
        'flow_type': 'confirmation',
        'file_type': 'image',
        'static_path': 'portal/media_proof/invoice/proyek/WhatsApp Image 2026-04-16 at 10.53.07.jpeg',
        'notes': 'Notifikasi aplikasi BRImo atas dana masuk PT Berkarya Maju Gemilang.',
    },
    {
        'id': 'pt-bmg-t1-sms',
        'title': 'SMS & BRImo Verifikasi Ganda — PT Berkarya Maju Gemilang',
        'client': 'PT Berkarya Maju Gemilang',
        'project': 'bmg.co.id (Verifikasi SMS BRI-NOTIF)',
        'date_label': '20 Agu 2025',
        'date_iso': '2025-08-20',
        'month_label': 'Agu 2025',
        'year': '2025',
        'channel': 'SMS BRI-NOTIF & BRImo',
        'ref_code': '4566***9503',
        'amount': 0,  # Verifikasi sekunder untuk transaksi pt-bmg-t1-pdf (tidak dihitung ganda)
        'display_nominal': 'Rp 14.625.000',
        'amount_display': 'Rp 14.625.000 (SMS Notif)',
        'flow_type': 'confirmation',
        'file_type': 'image',
        'static_path': 'portal/media_proof/invoice/proyek/WhatsApp Image 2026-04-16 at 10.53.08.jpeg',
        'notes': 'Log ganda SMS BRI-NOTIF dan BRImo untuk audit transfer Termin 1 PT BMG.',
    },
    {
        'id': 'rahmawati-app',
        'title': 'Pelunasan Pembuatan Aplikasi — Rahmawati Pratiwi',
        'client': 'Rahmawati Pratiwi',
        'project': 'Pembuatan Aplikasi Kustom',
        'date_label': '20 Agu 2025',
        'date_iso': '2025-08-20',
        'month_label': 'Agu 2025',
        'year': '2025',
        'channel': 'Bank Muamalat BI-FAST -> BPD Kaltim',
        'ref_code': '000023304983',
        'amount': 1500000,
        'amount_display': 'Rp 1.500.000',
        'flow_type': 'income',
        'file_type': 'image',
        'static_path': 'portal/media_proof/invoice/proyek/WhatsApp Image 2026-04-16 at 10.55.18.jpeg',
        'notes': 'Berita transfer: Pelunasan Pembuatan Aplikasi ke BPD Kaltim.',
    },
    {
        'id': 'arbansyah-project',
        'title': 'Transfer Pengembangan Sistem — Arbansyah',
        'client': 'Arbansyah',
        'project': 'Sistem Web & Infrastruktur Digital',
        'date_label': '12 Des 2025',
        'date_iso': '2025-12-12',
        'month_label': 'Des 2025',
        'year': '2025',
        'channel': 'BI-FAST -> BRImo',
        'ref_code': 'SYNAIDJ1',
        'amount': 19015978,
        'amount_display': 'Rp 19.015.978',
        'flow_type': 'income',
        'file_type': 'image',
        'static_path': 'portal/media_proof/invoice/proyek/WhatsApp Image 2026-04-16 at 10.54.26.jpeg',
        'notes': 'Dana masuk BI-FAST sebesar Rp 19.015.978 ke rekening BRI.',
    },
    {
        'id': 'pt-bmg-t2-and-addon',
        'title': 'Transfer Termin 2 PT BMG + Layanan Tambahan (24 Des 2025)',
        'client': 'PT Berkarya Maju Gemilang & Klien',
        'project': 'bmg.co.id Retainer / Pengembangan Lanjutan',
        'date_label': '24 Des 2025',
        'date_iso': '2025-12-24',
        'month_label': 'Des 2025',
        'year': '2025',
        'channel': 'BRI-NOTIF BI-FAST',
        'ref_code': '4566***9503',
        'amount': 14905000,  # Rp 14.625.000 + Rp 280.000 yang tampil pada SMS BRI-NOTIF
        'amount_display': 'Rp 14.625.000 + Rp 280.000',
        'flow_type': 'income',
        'file_type': 'image',
        'static_path': 'portal/media_proof/invoice/proyek/WhatsApp Image 2026-04-16 at 10.55.20.jpeg',
        'notes': 'Tangkapan layar SMS BRI-NOTIF 24 Des 2025: Rp 14.625.000 (BERKARYA MAJ) dan Rp 280.000.',
    },
    {
        'id': 'psylab-dp-jan26',
        'title': 'DP Website Laboratorium Psikologi — Desti Purnamasari',
        'client': 'Laboratorium Psikologi UMKT',
        'project': 'psylab-umkt.my.id (Termin DP)',
        'date_label': '20 Jan 2026',
        'date_iso': '2026-01-20',
        'month_label': 'Jan 2026',
        'year': '2026',
        'channel': 'OCTO CIMB Niaga BI-FAST -> BSI',
        'ref_code': '7340718048',
        'amount': 2000000,
        'amount_display': 'Rp 2.000.000',
        'flow_type': 'income',
        'file_type': 'image',
        'static_path': 'portal/media_proof/invoice/proyek/WhatsApp Image 2026-04-16 at 10.55.19.jpeg',
        'notes': 'Pesan transfer: DP website laboratorium psi.',
    },
    {
        'id': 'psylab-fitur-feb26',
        'title': 'Tambahan Fitur Website Lab Psikologi — Desti Purnamasari',
        'client': 'Laboratorium Psikologi UMKT',
        'project': 'psylab-umkt.my.id (Ekspansi Fitur)',
        'date_label': '25 Feb 2026',
        'date_iso': '2026-02-25',
        'month_label': 'Feb 2026',
        'year': '2026',
        'channel': 'OCTO CIMB Niaga BI-FAST -> BSI',
        'ref_code': '7340718048',
        'amount': 2500000,
        'amount_display': 'Rp 2.500.000',
        'flow_type': 'income',
        'file_type': 'image',
        'static_path': 'portal/media_proof/invoice/proyek/WhatsApp Image 2026-04-16 at 10.55.19 (1).jpeg',
        'notes': 'Pesan transfer: tambahan fitur website lab.',
    },
    {
        'id': 'psylab-server-mar26',
        'title': 'Pembelian Infrastruktur Server Proyek — Rumahweb Indonesia',
        'client': 'Laboratorium Psikologi UMKT',
        'project': 'psylab-umkt.my.id (Cloud Server)',
        'date_label': '03 Mar 2026',
        'date_iso': '2026-03-03',
        'month_label': 'Mar 2026',
        'year': '2026',
        'channel': 'OCTO CIMB Niaga -> Rumahweb Indonesia',
        'ref_code': '0190117505005',
        'amount': 7506641,
        'amount_display': 'Rp 7.506.641',
        'flow_type': 'infrastructure',
        'file_type': 'image',
        'static_path': 'portal/media_proof/invoice/proyek/WhatsApp Image 2026-04-16 at 11.22.55.jpeg',
        'notes': 'Transaksi server website Rumahweb Indonesia (dicatat sebagai outlay infrastruktur proyek, terpisah dari kas jasa bersih).',
    },
    {
        'id': 'psylab-webdev-mar26',
        'title': 'Pembayaran Web Development — Desti Purnamasari',
        'client': 'Laboratorium Psikologi UMKT',
        'project': 'psylab-umkt.my.id (Web Development)',
        'date_label': '05 Mar 2026',
        'date_iso': '2026-03-05',
        'month_label': 'Mar 2026',
        'year': '2026',
        'channel': 'OCTO CIMB Niaga BI-FAST -> BSI',
        'ref_code': '7340718048',
        'amount': 1000000,
        'amount_display': 'Rp 1.000.000',
        'flow_type': 'income',
        'file_type': 'image',
        'static_path': 'portal/media_proof/invoice/proyek/WhatsApp Image 2026-04-16 at 10.55.20 (1).jpeg',
        'notes': 'Pesan transfer: web development.',
    },
]


# ---------------------------------------------------------------------------
# 2. PORTFOLIO PROYEK KLIEN & PRODUK DIGITAL
# ---------------------------------------------------------------------------
PORTFOLIO_PROJECTS = [
    {
        'slug': 'bmg',
        'domain': 'bmg.co.id',
        'title': 'PT Berkarya Maju Gemilang — Portal Korporat Enterprise',
        'category': 'Corporate & Enterprise Web',
        'year': '2025',
        'client': 'PT Berkarya Maju Gemilang',
        'verified_value': 'Rp 29.250.000',
        'url': 'https://bmg.co.id',
        'logo_path': 'portal/media_proof/logos/LOGO PT BMG..png',
        'preview_path': 'portal/media_proof/thumb/Tumhub2.png',
        'tags': ['Enterprise Company Profile', 'Lead Inquiry', 'Kontrak Multi-Termin'],
        'summary': 'Website korporat resmi perusahaan jasa & konstruksi dengan katalog layanan terstruktur, kredensial legalitas, dan CTA WhatsApp direct-response.',
    },
    {
        'slug': 'psylab-umkt',
        'domain': 'psylab-umkt.my.id',
        'title': 'Laboratorium Psikologi UMKT — Sistem Manajemen Lab & Psikotes',
        'category': 'Academic & Lab Web System',
        'year': '2026',
        'client': 'Fakultas Psikologi UMKT',
        'verified_value': 'Rp 5.500.000 + Server Rp 7,5 Jt',
        'url': 'https://psylab-umkt.my.id',
        'logo_path': 'portal/media_proof/logos/psyumkt.png',
        'preview_path': 'portal/media_proof/thumb/Tumhub4.png',
        'tags': ['Jadwal Praktikum', 'Alat Tes Psikologi', 'Server Dedicated'],
        'summary': 'Sistem informasi laboratorium psikologi kampus meliputi reservasi alat tes, penjadwalan praktikum, arsip asesmen, dan infrastruktur server terdedikasi.',
    },
    {
        'slug': 'etamkawin',
        'domain': 'etamkawin.com',
        'title': 'EtamKawin — Platform Ekosistem & Direktori Wedding Kaltim',
        'category': 'Digital Marketplace',
        'year': '2025',
        'client': 'EtamKawin / Inovasi Digital Kaltim',
        'verified_value': 'Produksi & Komersialisasi',
        'url': 'https://etamkawin.com',
        'logo_path': 'portal/media_proof/logos/etamkawin.png',
        'preview_path': 'portal/media_proof/thumb/Tumhub1.png',
        'tags': ['Vendor Directory', 'Booking Consultation', 'Full-Stack Web'],
        'summary': 'Platform layanan pernikahan terintegrasi untuk pasangan dan vendor di Kalimantan Timur dengan galeri paket, profil vendor, dan alur pemesanan.',
    },
    {
        'slug': 'prestisia',
        'domain': 'prestisia.com',
        'title': 'Prestisia — Platform Asesmen & Layanan Psikologi Digital',
        'category': 'SaaS & Assessment Platform',
        'year': '2025',
        'client': 'Prestisia Psikologi UMKT',
        'verified_value': 'Produksi Aktif',
        'url': 'https://prestisia.com',
        'logo_path': 'portal/media_proof/logos/prestisia.png',
        'preview_path': 'portal/media_proof/thumb/Tumhub3.png',
        'tags': ['Psikotes Online', 'Evaluasi Karier', 'UI/UX Responsif'],
        'summary': 'Web aplikasi konsultasi dan asesmen psikologi modern untuk individu maupun instansi dengan alur registrasi serta pelaporan hasil yang rapi.',
    },
    {
        'slug': 'drill-brida',
        'domain': 'BRIDA x MDT',
        'title': 'Drilling Management & Riset Inovasi Daerah Kaltim',
        'category': 'GovTech & Engineering System',
        'year': '2024–2025',
        'client': 'Binaan BRIDA Provinsi Kalimantan Timur',
        'verified_value': 'Inkubasi & Implementasi',
        'url': '',
        'logo_path': 'portal/media_proof/logos/drillbrida.png',
        'preview_path': 'portal/media_proof/prestations/ucapan/drill.png',
        'tags': ['BRIDA Kaltim', 'Dashboard Monitoring', 'Data Engineering'],
        'summary': 'Sistem monitoring proyek dan visualisasi data rekayasa sebagai bagian dari kolaborasi hilirisasi teknologi bersama BRIDA Provinsi Kalimantan Timur.',
    },
    {
        'slug': 'unica',
        'domain': 'unica.com',
        'title': 'Unica — Portal Profil Bisnis & Katalog Layanan Digital',
        'category': 'Brand Identity & Web',
        'year': '2025',
        'client': 'Unica Brand Partner',
        'verified_value': 'Produksi Aktif',
        'url': 'https://unica.com',
        'logo_path': 'portal/media_proof/logos/president.png',
        'preview_path': 'portal/media_proof/prestations/ucapan/igfauzan.jpg',
        'tags': ['Landing Page Konversi', 'SEO Ready', 'WhatsApp Funnel'],
        'summary': 'Pengembangan identitas web komersial berfokus pada kecepatan akses, estetika modern, dan integrasi corong konversi WhatsApp bisnis.',
    },
]


PARTNER_LOGOS = [
    {'name': 'BRIDA Provinsi Kalimantan Timur', 'role': 'Pembina Inovasi Daerah', 'logo': 'portal/media_proof/logos/brida.png'},
    {'name': 'UMKT (Univ. Muhammadiyah Kaltim)', 'role': 'Inkubasi Bisnis FST', 'logo': 'portal/media_proof/logos/umkt.png'},
    {'name': 'PT Berkarya Maju Gemilang', 'role': 'Klien Enterprise', 'logo': 'portal/media_proof/logos/LOGO PT BMG..png'},
    {'name': 'Laboratorium Psikologi UMKT', 'role': 'Klien Sistem Akademik', 'logo': 'portal/media_proof/logos/psyumkt.png'},
    {'name': 'EtamKawin', 'role': 'Platform Partner', 'logo': 'portal/media_proof/logos/etamkawin.png'},
    {'name': 'Prestisia Psikologi', 'role': 'Klien Asesmen Digital', 'logo': 'portal/media_proof/logos/prestisia.png'},
    {'name': 'APSI', 'role': 'Asosiasi & Mitra Riset', 'logo': 'portal/media_proof/logos/apsi.png'},
    {'name': 'Nusa Cerdas', 'role': 'Mitra Edukasi', 'logo': 'portal/media_proof/logos/nusacerdas.png'},
    {'name': 'Semesta Setara', 'role': 'Mitra Sosial & Komunitas', 'logo': 'portal/media_proof/logos/semestasetara.png'},
    {'name': 'Drill BRIDA', 'role': 'Riset & Rekayasa', 'logo': 'portal/media_proof/logos/drillbrida.png'},
]


MEDIA_AND_COMPETITION_HIGHLIGHTS = [
    {
        'title': 'Surat Rekomendasi Resmi BRIDA Kaltim — RIIM Startup BRIN 2026',
        'category': 'Rekomendasi Resmi Pemerintah · TTE BSrE/BSSN',
        'static_path': 'portal/media_proof/prestations/sertif/surat_rekomendasi_brida_kaltim_riim_2026.png',
    },
    {
        'title': 'Juri Hackathon Nasional / Regional 2023',
        'category': 'Dewan Juri & Kepemimpinan',
        'static_path': 'portal/media_proof/prestations/ucapan/JuriHackathon2023.png',
    },
    {
        'title': 'Presentasi Sistem Manajemen Drilling (BRIDA)',
        'category': 'Riset & Rekayasa',
        'static_path': 'portal/media_proof/prestations/ucapan/drill.png',
    },
    {
        'title': 'Kunjungan & Kolaborasi Kampus',
        'category': 'Kemitraan Akademik',
        'static_path': 'portal/media_proof/prestations/ucapan/kunjungan.png',
    },
    {
        'title': 'Publikasi Inovator Teknologi Muda',
        'category': 'Liputan Media',
        'static_path': 'portal/media_proof/prestations/ucapan/igFauzan2.png',
    },
    {
        'title': 'Finalis & Juara Kompetisi Hackathon',
        'category': 'Kompetisi Teknologi',
        'static_path': 'portal/media_proof/prestations/competition/lh1.jpeg',
    },
    {
        'title': 'Kompetisi Inovasi & Pengembangan Web',
        'category': 'Kompetisi Teknologi',
        'static_path': 'portal/media_proof/prestations/competition/lh5.jpg',
    },
    {
        'title': 'Kompetisi IoT, Arduino & Robotika',
        'category': 'Hardware & Embedded',
        'static_path': 'portal/media_proof/prestations/competition/loaduri.jpeg',
    },
    {
        'title': 'Juara Poster Seminar Nasional Oral (PDF)',
        'category': 'Publikasi Ilmiah',
        'static_path': 'portal/media_proof/prestations/sertif/juaraposterssminarNasionalOral.pdf',
        'is_pdf': True,
    },
]


STUDENT_PORTFOLIO_SHOWCASE = [
    {
        'name': 'Aisha Hannah Heriawan',
        'role': 'Design Illustrator · Lulusan Bimbel Python',
        'avatar_path': 'portal/media_proof/persons/aish.jpeg',
        'porto_path': 'portal/media_proof/prestations/student/portoAish.jpeg',
        'quote': 'Memahami konsep dasar Python secara bertahap hingga berhasil membangun proyek mandiri bersama mentor yang sabar.',
    },
    {
        'name': 'Andi Reza',
        'role': 'Web3 Full Stack Developer · Lulusan Bimbel',
        'avatar_path': 'portal/media_proof/persons/reza.jpeg',
        'porto_path': 'portal/media_proof/prestations/student/portoReza.jpeg',
        'quote': 'Diajarkan dari nol hingga mengerti penuh dengan interaksi langsung bersama pengajar dan jadwal yang fleksibel.',
    },
    {
        'name': 'Novka Wadiansah',
        'role': 'Full Stack Web Developer · Lulusan Bimbel',
        'avatar_path': 'portal/media_proof/persons/novka.jpeg',
        'porto_path': 'portal/media_proof/prestations/student/portoNovka.jpeg',
        'quote': 'Lingkungan belajar yang suportif dan roadmap praktik pengembangan web yang aplikatif dari awal.',
    },
]


def _scan_bimbel_proofs(subfolder: str, year_label: str) -> list[dict]:
    """Mengambil seluruh file bukti transfer bimbel (2024/2025) yang tersedia di static."""
    directory = MEDIA_PROOF_ROOT / 'invoice' / subfolder
    if not directory.exists():
        return []

    image_exts = {'.jpg', '.jpeg', '.png', '.webp'}
    items = []
    for idx, file_path in enumerate(sorted(directory.iterdir(), key=lambda p: p.name.lower()), start=1):
        if not file_path.is_file() or file_path.suffix.lower() not in image_exts:
            continue
        raw_stem = file_path.stem
        # Nama peserta sering tercantum setelah tanda ' - ' pada bukti 2024
        participant = ''
        if ' - ' in raw_stem:
            participant = raw_stem.split(' - ', 1)[1].strip()
        items.append({
            'id': f'{subfolder}-{idx}',
            'title': f'Bukti Transfer Bimbel {year_label} #{idx}' + (f' — {participant}' if participant else ''),
            'participant': participant or f'Peserta Bimbel Angkatan {year_label}',
            'year': year_label,
            'batch': subfolder,
            'static_path': f'portal/media_proof/invoice/{subfolder}/{file_path.name}',
            'filename': file_path.name,
        })
    return items


BRIDA_RECOMMENDATION = {
    'title': 'Surat Rekomendasi Resmi RIIM Startup BRIDA — BRIN 2026',
    'letter_number': '000.9.2/2010/II/Litbang/2026',
    'date_label': '24 November 2026',
    'issuer': 'BRIDA / Balitbangda Provinsi Kalimantan Timur',
    'signatory': 'Dr.M. Ir. H. Fitriansyah, S.T., M.M. (Kepala Badan · Pembina Utama Madya)',
    'signature_verify': 'TTE Sertifikat Elektronik BSrE · BSSN',
    'startup_name': 'PT MUSTDHIYA TEKNOLOGI INDONESIA',
    'product_name': 'Digital Department as a Service (DDaaS) & AI Operating Platform',
    'program_name': 'Skema Pendanaan RIIM Startup kategori RIIM Startup BRIDA — BRIN TA 2026',
    'static_path': 'portal/media_proof/prestations/sertif/surat_rekomendasi_brida_kaltim_riim_2026.png',
    'privacy_note': (
        'NIK dan nomor kontak pribadi disamarkan untuk keamanan privasi publik; '
        'dokumen PDF TTE BSrE/BSSN asli tersedia untuk verifikasi mitra & investor.'
    ),
}


def _scan_certificates() -> list[dict]:
    """Mengambil daftar sertifikat keahlian dan penghargaan yang tersedia di static."""
    directory = MEDIA_PROOF_ROOT / 'prestations' / 'sertif'
    if not directory.exists():
        return []
    items = []
    for file_path in sorted(directory.iterdir(), key=lambda p: p.name.lower()):
        if not file_path.is_file():
            continue
        is_pdf = file_path.suffix.lower() == '.pdf'
        if not is_pdf and file_path.suffix.lower() not in {'.png', '.jpg', '.jpeg'}:
            continue
        if file_path.stem == 'surat_rekomendasi_brida_kaltim_riim_2026':
            clean_title = 'Surat Rekomendasi BRIDA Kaltim (RIIM BRIN 2026)'
            priority = 0
        else:
            clean_title = file_path.stem.replace('serti', 'Sertifikat Kompetensi #')
            priority = 1
        items.append({
            'title': clean_title,
            'is_pdf': is_pdf,
            'static_path': f'portal/media_proof/prestations/sertif/{file_path.name}',
            '_priority': priority,
        })
    items.sort(key=lambda row: (row['_priority'], row['title']))
    for row in items:
        row.pop('_priority', None)
    return items


def get_proof_and_revenue_context(active_tenants=None) -> dict:
    """
    Menyusun ringkasan penghasilan terverifikasi + seluruh galeri portofolio & bukti transfer.
    Menghitung kas masuk bersih dari bukti struk proyek secara presisi tanpa double counting,
    memisahkan belanja infrastruktur pihak ketiga, serta menggabungkan statistik bimbel & DDaaS aktif.
    """
    project_income_rows = [row for row in VERIFIED_PROJECT_TRANSFERS if row['flow_type'] == 'income']
    project_infra_rows = [row for row in VERIFIED_PROJECT_TRANSFERS if row['flow_type'] == 'infrastructure']

    verified_project_cash_in = sum(row['amount'] for row in project_income_rows)
    verified_infra_outlay = sum(row['amount'] for row in project_infra_rows)
    verified_gross_project_flow = verified_project_cash_in + verified_infra_outlay

    bimbel_2025 = _scan_bimbel_proofs('bimbel_2025', '2025')
    bimbel_2024 = _scan_bimbel_proofs('bimbel_2024', '2024')
    total_bimbel_proofs = len(bimbel_2025) + len(bimbel_2024)

    certificates = _scan_certificates()

    # Retainer DDaaS aktif dari database (opsional jika Tenant queryset dikirim)
    active_ddaas_mrr = 0
    active_tenant_count = 0
    if active_tenants is not None:
        for tenant in active_tenants:
            active_tenant_count += 1
            if getattr(tenant, 'package', None):
                active_ddaas_mrr += int(tenant.package.monthly_price or 0)

    # Breakdown kontribusi per klien utama untuk bar chart visual
    bmg_total = 14625000 + 14625000
    arbansyah_total = 19015978
    # Nilai kontrak proyek Arbansyah (Rp 60 Jt) vs kas terverifikasi masuk (Rp 19.015.978).
    # Keduanya ditampilkan terpisah agar tidak menyesatkan: kontrak ≠ kas terverifikasi.
    arbansyah_contract_value = 60000000
    psylab_total = 2000000 + 2500000 + 1000000
    rahmawati_total = 1500000
    addon_total = 280000

    revenue_breakdown = [
        {
            'label': 'PT Berkarya Maju Gemilang (2 Termin Enterprise)',
            'amount': bmg_total,
            'amount_display': _format_idr(bmg_total),
            'share_pct': round((bmg_total / verified_project_cash_in) * 100, 1) if verified_project_cash_in else 0,
            'badge': 'B2B Enterprise',
        },
        {
            'label': 'Arbansyah — Sistem Web & Infrastruktur Digital',
            'amount': arbansyah_total,
            'amount_display': _format_idr(arbansyah_total),
            'share_pct': round((arbansyah_total / verified_project_cash_in) * 100, 1) if verified_project_cash_in else 0,
            'badge': 'Custom System',
            'contract_value': arbansyah_contract_value,
            'contract_value_display': _format_idr(arbansyah_contract_value),
        },
        {
            'label': 'Laboratorium Psikologi UMKT (3 Termin Jasa Web)',
            'amount': psylab_total,
            'amount_display': _format_idr(psylab_total),
            'share_pct': round((psylab_total / verified_project_cash_in) * 100, 1) if verified_project_cash_in else 0,
            'badge': 'Academic System',
        },
        {
            'label': 'Rahmawati Pratiwi & Layanan Aplikasi Tambahan',
            'amount': rahmawati_total + addon_total,
            'amount_display': _format_idr(rahmawati_total + addon_total),
            'share_pct': round(((rahmawati_total + addon_total) / verified_project_cash_in) * 100, 1) if verified_project_cash_in else 0,
            'badge': 'App Delivery',
        },
    ]

    summary = {
        'arbansyah_contract_value': arbansyah_contract_value,
        'arbansyah_contract_value_display': _format_idr(arbansyah_contract_value),
        'arbansyah_verified_amount_display': _format_idr(arbansyah_total),
        'verified_project_cash_in': verified_project_cash_in,
        'verified_project_cash_in_display': _format_idr(verified_project_cash_in),
        'verified_infra_outlay': verified_infra_outlay,
        'verified_infra_outlay_display': _format_idr(verified_infra_outlay),
        'verified_gross_project_flow': verified_gross_project_flow,
        'verified_gross_project_flow_display': _format_idr(verified_gross_project_flow),
        'historical_revenue_headline': 'Rp 60.000.000+',
        'historical_revenue_sub': 'Rekam jejak pendapatan historis (proyek terdokumentasi + program edukasi bimbel 2024–2025)',
        'verified_project_receipt_count': len(VERIFIED_PROJECT_TRANSFERS),
        'verified_unique_income_count': len(project_income_rows),
        'bimbel_2025_count': len(bimbel_2025),
        'bimbel_2024_count': len(bimbel_2024),
        'total_bimbel_proofs': total_bimbel_proofs,
        'total_proof_files': len(VERIFIED_PROJECT_TRANSFERS) + total_bimbel_proofs,
        'portfolio_count': len(PORTFOLIO_PROJECTS),
        'certificate_count': len(certificates),
        'active_ddaas_mrr': active_ddaas_mrr,
        'active_ddaas_mrr_display': _format_idr(active_ddaas_mrr),
        'active_tenant_count': active_tenant_count,
    }

    return {
        'revenue_summary': summary,
        'revenue_breakdown': revenue_breakdown,
        'project_transfers': VERIFIED_PROJECT_TRANSFERS,
        'project_income_rows': project_income_rows,
        'bimbel_2025_proofs': bimbel_2025,
        'bimbel_2024_proofs': bimbel_2024,
        'portfolio_projects': PORTFOLIO_PROJECTS,
        'partner_logos': PARTNER_LOGOS,
        'media_highlights': MEDIA_AND_COMPETITION_HIGHLIGHTS,
        'student_portfolios': STUDENT_PORTFOLIO_SHOWCASE,
        'certificates': certificates,
        'brida_recommendation': BRIDA_RECOMMENDATION,
    }


def get_historical_finance_ledger(year_filter: str = 'all') -> dict:
    """
    Menyusun buku kas historis terverifikasi dari katalog landing page lengkap dengan
    tanggal ISO, ringkasan tahunan (2025 & 2026 + arsip bimbel 2024–2025), serta deret
    bulanan kronologis tanpa double-counting bukti konfirmasi.
    """
    normalized_year = str(year_filter or 'all').strip().lower()
    available_years = sorted({str(row['year']) for row in VERIFIED_PROJECT_TRANSFERS})
    if normalized_year not in available_years:
        normalized_year = 'all'

    bimbel_2025 = _scan_bimbel_proofs('bimbel_2025', '2025')
    bimbel_2024 = _scan_bimbel_proofs('bimbel_2024', '2024')
    total_bimbel_proofs = len(bimbel_2025) + len(bimbel_2024)

    # Susun seluruh entri dengan urutan kronologis terbaru lebih dulu
    indexed_rows = list(enumerate(VERIFIED_PROJECT_TRANSFERS))
    indexed_rows.sort(key=lambda pair: (pair[1].get('date_iso', ''), -pair[0]), reverse=True)
    all_entries = [dict(row) for _, row in indexed_rows]

    if normalized_year == 'all':
        entries = all_entries
    else:
        entries = [row for row in all_entries if str(row['year']) == normalized_year]

    # Ringkasan per tahun (terurut menaik 2025, 2026)
    bimbel_counts_by_year = {'2025': len(bimbel_2025), '2026': 0}
    yearly_summary = []
    for yr in available_years:
        yr_rows = [row for row in VERIFIED_PROJECT_TRANSFERS if str(row['year']) == yr]
        income_rows = [r for r in yr_rows if r['flow_type'] == 'income']
        infra_rows = [r for r in yr_rows if r['flow_type'] == 'infrastructure']
        confirm_rows = [r for r in yr_rows if r['flow_type'] == 'confirmation']
        income_total = sum(int(r['amount']) for r in income_rows)
        infra_total = sum(int(r['amount']) for r in infra_rows)
        gross_total = income_total + infra_total
        yearly_summary.append({
            'year': yr,
            'income_total': income_total,
            'income_display': _format_idr(income_total),
            'infra_total': infra_total,
            'infra_display': _format_idr(infra_total),
            'gross_total': gross_total,
            'gross_display': _format_idr(gross_total),
            'income_count': len(income_rows),
            'infra_count': len(infra_rows),
            'confirmation_count': len(confirm_rows),
            'tx_count': len(income_rows) + len(infra_rows),
            'bimbel_proof_count': bimbel_counts_by_year.get(yr, 0),
        })

    # Deret bulanan kronologis menaik (YYYY-MM) tanpa double-counting confirmation
    month_buckets: dict[str, dict] = {}
    for row in VERIFIED_PROJECT_TRANSFERS:
        date_iso = row.get('date_iso', '')
        month_key = date_iso[:7] if len(date_iso) >= 7 else ''
        if not month_key:
            continue
        if month_key not in month_buckets:
            month_buckets[month_key] = {
                'label': row.get('month_label', month_key),
                'project_income': 0,
                'infra_outlay': 0,
            }
        if row['flow_type'] == 'income':
            month_buckets[month_key]['project_income'] += int(row['amount'])
        elif row['flow_type'] == 'infrastructure':
            month_buckets[month_key]['infra_outlay'] += int(row['amount'])

    ordered_keys = sorted(month_buckets.keys())
    monthly_series = {
        'month_keys': ordered_keys,
        'labels': [month_buckets[k]['label'] for k in ordered_keys],
        'project_income': [month_buckets[k]['project_income'] for k in ordered_keys],
        'infra_outlay': [month_buckets[k]['infra_outlay'] for k in ordered_keys],
    }

    # Subtotal terfilter & total all-time
    filt_income = sum(int(r['amount']) for r in entries if r['flow_type'] == 'income')
    filt_infra = sum(int(r['amount']) for r in entries if r['flow_type'] == 'infrastructure')
    filt_confirm = sum(1 for r in entries if r['flow_type'] == 'confirmation')

    all_income = sum(int(r['amount']) for r in VERIFIED_PROJECT_TRANSFERS if r['flow_type'] == 'income')
    all_infra = sum(int(r['amount']) for r in VERIFIED_PROJECT_TRANSFERS if r['flow_type'] == 'infrastructure')

    return {
        'year_filter': normalized_year,
        'available_years': available_years,
        'entries': entries,
        'entries_no_confirm': [r for r in entries if r['flow_type'] != 'confirmation'],
        'yearly_summary': yearly_summary,
        'monthly_series': monthly_series,
        'filtered_totals': {
            'income': filt_income,
            'income_display': _format_idr(filt_income),
            'infra': filt_infra,
            'infra_display': _format_idr(filt_infra),
            'gross': filt_income + filt_infra,
            'gross_display': _format_idr(filt_income + filt_infra),
            'count': len(entries),
            'confirmation_count': filt_confirm,
        },
        'totals': {
            'verified_project_cash_in': all_income,
            'verified_project_cash_in_display': _format_idr(all_income),
            'verified_infra_outlay': all_infra,
            'verified_infra_outlay_display': _format_idr(all_infra),
            'verified_gross_flow': all_income + all_infra,
            'verified_gross_flow_display': _format_idr(all_income + all_infra),
            'bimbel_2024_count': len(bimbel_2024),
            'bimbel_2025_count': len(bimbel_2025),
            'total_bimbel_proofs': total_bimbel_proofs,
            'total_proof_files': len(VERIFIED_PROJECT_TRANSFERS) + total_bimbel_proofs,
            'available_years': available_years,
        },
    }
