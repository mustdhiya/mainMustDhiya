"""
Seeder katalog paket layanan resmi PT MDT — bagian NON-DEMO yang aman di
PRODUCTION (DEBUG=False). Tidak membuat tenant/user/tiket/chat dummy.
Idempotent: `update_or_create` per kode paket.
"""

from .models import SubscriptionPackage


SUBSCRIPTION_PACKAGES = [
    {
        'code': 'PILOT',
        'defaults': {
            'name': 'Paid Pilot 14-Hari',
            'tagline': 'Uji coba penetrasi awal & audit kebocoran CS (Potong 100% ke Setup Fee Retainer)',
            'monthly_price': 2000000,
            'monthly_price_display': 'Rp 1.500.000 - Rp 2.500.000',
            'setup_fee': 0,
            'setup_fee_display': '100% Dipotong ke Setup Fee Retainer',
            'estimated_internal_team_cost': 14000000,
            'poster_quota': 5,
            'video_quota': 2,
            'automation_quota': 2,
            'guaranteed_sla_minutes': 1.5,
            'max_minor_revisions': 2,
            'is_popular': False,
            'sort_order': 1,
            'features_json': [
                'Mystery Shopping CS Audit & Penanganan Kebocoran WA',
                'Implementasi Awal CS WhatsApp AI Hybrid (< 1,5 Menit)',
                'Setup Awal Knowledge Base FAQ Layanan & Harga',
                '5 Konten Poster/Carousel + 2 Short Video Reels',
                'Laporan Evaluasi Konversi 14 Hari Pertama',
                'Biaya Pilot Dipotong 100% dari Setup Fee jika Lanjut Retainer',
            ],
        },
    },
    {
        'code': 'STARTER',
        'defaults': {
            'name': 'Starter Package',
            'tagline': 'CS WA AI <2m + Konten Harian + Basic Web untuk Growing SMB & Klinik Pratama',
            'monthly_price': 5500000,
            'monthly_price_display': 'Rp 5.500.000 / bln',
            'setup_fee': 3500000,
            'setup_fee_display': 'Setup Rp 3.500.000',
            'estimated_internal_team_cost': 14000000,
            'poster_quota': 15,
            'video_quota': 6,
            'automation_quota': 3,
            'guaranteed_sla_minutes': 1.5,
            'max_minor_revisions': 2,
            'is_popular': False,
            'sort_order': 2,
            'features_json': [
                'CS WhatsApp AI Copilot 24/7 (SLA Respon < 1,5 - 2 Menit)',
                '15 Slot Konten Poster / Carousel Edukasi & Direct Response',
                '6 Slot Short Video / Reels / TikTok (Metode HTPC)',
                'Landing Page / Basic Web Application & Optimasi SEO Dasar',
                'SOP Batch Approval 1 Bulan & Maks. 2x Revisi Minor/Item',
                'Dedicated SPOC (Single Point of Contact) PT MDT',
            ],
        },
    },
    {
        'code': 'GROWTH',
        'defaults': {
            'name': 'Growth Package',
            'tagline': 'Full DDaaS + Custom Workflow Automasi (Menggantikan 4-5 Staf Internal Penuh)',
            'monthly_price': 11500000,
            'monthly_price_display': 'Rp 11.500.000 / bln',
            'setup_fee': 6500000,
            'setup_fee_display': 'Setup Rp 6.500.000',
            'estimated_internal_team_cost': 16500000,
            'poster_quota': 20,
            'video_quota': 8,
            'automation_quota': 6,
            'guaranteed_sla_minutes': 1.2,
            'max_minor_revisions': 2,
            'is_popular': True,
            'sort_order': 3,
            'features_json': [
                'Full Digital Department as a Service (CS WA + Media + Web + AI)',
                'Self-Hosted AI RAG Stack (n8n + Flowise + PostgreSQL pgvector)',
                '20 Slot Konten Poster / Carousel + 8 Short Video / Reels Bulanan',
                'Custom Workflow Automation (Booking Otomatis, Google Sheets & CRM)',
                'Laporan Mingguan & Monthly Executive TCO Summary',
                'Garansi Anti-Turnover & Bebas Ketergantungan Owner (EOS System)',
            ],
        },
    },
    {
        'code': 'BUSINESS',
        'defaults': {
            'name': 'Business Package',
            'tagline': 'Multi-branch Klinik / Enterprise OS dengan Integrasi Penuh & Prioritas Eksekusi',
            'monthly_price': 22000000,
            'monthly_price_display': 'Rp 22.000.000 / bln',
            'setup_fee': 12000000,
            'setup_fee_display': 'Setup Rp 12.000.000',
            'estimated_internal_team_cost': 36000000,
            'poster_quota': 40,
            'video_quota': 16,
            'automation_quota': 12,
            'guaranteed_sla_minutes': 1.0,
            'max_minor_revisions': 2,
            'is_popular': False,
            'sort_order': 4,
            'features_json': [
                'Multi-Branch Klinik / Enterprise OS Architecture',
                'Multi-Number WhatsApp AI Routing & Antrean Dokter/Cabang',
                '40 Slot Poster/Carousel + 16 Short Video Reels Lintas Cabang',
                'Custom ERP/Rekam Medis/CRM Webhook via n8n Dedicated Node',
                'Dedicated Creative Lead, Tech Lead & Priority SLA < 1 Menit',
                'Quarterly Business Systemization Audit (E-Myth & EOS Framework)',
            ],
        },
    },
]


def seed_subscription_packages() -> dict[str, SubscriptionPackage]:
    """Buat/perbarui 4 paket resmi PT MDT. Returns map {code: package}."""
    packages: dict[str, SubscriptionPackage] = {}
    for item in SUBSCRIPTION_PACKAGES:
        pkg, _ = SubscriptionPackage.objects.update_or_create(
            code=item['code'],
            defaults=item['defaults'],
        )
        packages[item['code']] = pkg
    return packages
