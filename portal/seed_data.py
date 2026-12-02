from datetime import date, timedelta
from django.conf import settings
from django.contrib.auth.models import User
from django.db import transaction
from django.utils import timezone
from .models import (
    SubscriptionPackage,
    Tenant,
    UserProfile,
    UsageQuota,
    InstructionTicket,
    RevisionLog,
    ReportDocument,
    KnowledgeBaseEmbedding,
    AuditLeadRequest,
    OmnichannelCSConfig,
    OmnichannelChatSession,
    WhatsAppLead,
    WhatsAppMessageLog,
    ContentToolkitProfile,
    AdSpyItem,
    ToolkitContentPlan,
)


# Tenant & user yang dibuat HANYA oleh seeder demo (DEBUG/IS_DEMO_MODE=True).
# Dipakai oleh purge_demo_data untuk membersihkan sisa seeder dari database produksi.
DEMO_TENANT_SLUGS = [
    'klinik-estetika-borneo',
    'borneo-dental-multi-branch',
    'inactive-clinic',
]
DEMO_USERNAMES = [
    'dr_hendra', 'drg_maya', 'fitri_spoc', 'creative_lead', 'tech_lead',
    'probe_inactive_owner', 'probe_unbound',
]


def is_demo_mode() -> bool:
    """
    True = mode development (UI + seeder demo aktif).
    Mengacu pada settings.IS_DEMO_MODE (default = DEBUG, bisa di-override via env
    IS_DEMO_MODE). Tidak bergantung langsung pada settings.DEBUG karena Django
    test runner memaksa DEBUG=False.
    """
    return bool(getattr(settings, 'IS_DEMO_MODE', settings.DEBUG))


def ensure_seed_data():
    """
    Memastikan database memiliki data awal lengkap PT Mustdhiya Teknologi Indonesia (MDT)
    jika belum ada SubscriptionPackage. Aman dipanggil berulang kali (idempotent).

    Di PRODUCTION (DEBUG=False) data dummy TIDAK di-create otomatis karena semua view
    yang memanggil fungsi ini sudah di-gate di `portal.demo_guard`. Data tenant produksi
    (mis. STIKSAM) di-seed eksplisit lewat `python manage.py seed_stiksam`.
    """
    if not is_demo_mode():
        # Di production jangan pernah seed data dummy (tenant, user, tiket, chat, konten).
        # Hanya seeder paket layanan resmi PT MDT (non-demo) yang boleh di-create.
        from .seed_data_packages import seed_subscription_packages
        seed_subscription_packages()
        return

    # Idempoten: lewati hanya kalau tenant demo UNGGULAN sudah ada (jangan andalkan
    # SubscriptionPackage/Tenant generik, karena tenant produksi (mis. STIKSAM) bisa saja
    # sudah di-seed dan membuat shortcut tidak akurat).
    demo_tenant_exists = Tenant.objects.filter(slug__in=DEMO_TENANT_SLUGS).exists()
    if demo_tenant_exists:
        ensure_omnichannel_seed_data()
        return

    with transaction.atomic():
        # 1. Buat 4 Paket Penawaran Resmi PT MDT
        pilot_pkg, _ = SubscriptionPackage.objects.update_or_create(
            code='PILOT',
            defaults={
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
        )

        starter_pkg, _ = SubscriptionPackage.objects.update_or_create(
            code='STARTER',
            defaults={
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
        )

        growth_pkg, _ = SubscriptionPackage.objects.update_or_create(
            code='GROWTH',
            defaults={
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
        )

        business_pkg, _ = SubscriptionPackage.objects.update_or_create(
            code='BUSINESS',
            defaults={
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
        )

        # 2. Buat Tenants (Klien Multi-Tenant Terisolasi)
        tenant_estetika, _ = Tenant.objects.update_or_create(
            slug='klinik-estetika-borneo',
            defaults={
                'company_name': 'Klinik Estetika & Derma Borneo Utama',
                'industry_type': 'Klinik Kecantikan & Dermatologi (Samarinda)',
                'nib_or_reg_number': '9120300492817',
                'whatsapp_business_number': '+62 811-5800-221',
                'package': growth_pkg,
                'spoc_name': 'Fitri Nur Andriyani',
                'spoc_role': 'Dedicated SPOC & Operations Lead PT MDT',
                'batch_calendar_status': 'APPROVED',
                'batch_calendar_month': 'November 2026',
                'evolution_stage': 5,
                'business_description': (
                    'Klinik dermatologi & estetika medis berizin resmi di Samarinda yang dipimpin langsung oleh '
                    'dokter spesialis Sp.DVE. Layanan unggulan meliputi Laser Rejuvenation Pico, Skin Barrier Repair, '
                    'Acne Scar Revision, dan perawatan anti-aging terstandar medis BPOM.'
                ),
                'target_audience': 'Wanita & Pria usia 22-48 tahun di Kalimantan Timur (profesional, ibu muda, eksekutif) yang mencari perawatan kulit medis aman tanpa krim merkuri.',
                'brand_voice': 'Profesional Medis, Edukatif, Empatik & Mewah (Tanpa Klaim Berlebihan / Overclaim)',
                'marketing_strategy': (
                    'Fokus edukasi bahaya skincare abal-abal & bukti klinis tindakan dokter Sp.DVE. '
                    'Semua konten diarahkan ke CTA Konsultasi & Reservasi WhatsApp AI (<1,2 menit SLA) serta promo bundling perawatan akhir bulan.'
                ),
                'content_guidelines': (
                    '1. Reels (30-45 detik): Gunakan struktur Hook Masalah Kulit (3 detik awal) -> Penjelasan Medis Singkat dr. Hendra -> CTA Booking WA.\n'
                    '2. Carousel/Poster (5-7 slide): Tipografi bersih mudah dibaca, sertakan fakta medis & perbandingan Before-After yang etis.\n'
                    '3. Pantangan (Don\'ts): Dilarang menjanjikan hasil instan 1 hari putih atau menggunakan foto stok yang tidak natural.'
                ),
                'visual_identity_notes': 'Palet Warm Beige, Champagne Gold, Emerald Medical, & Clean Off-White (Font: Plus Jakarta Sans)',
                'is_onboarding_completed': False,
                'contract_start_date': date(2026, 8, 1),
                'is_active': True,
            },
        )

        tenant_dental, _ = Tenant.objects.update_or_create(
            slug='borneo-dental-multi-branch',
            defaults={
                'company_name': 'Borneo Dental & Orthodontic Center (3 Cabang)',
                'industry_type': 'Jaringan Klinik Gigi Multi-Cabang (Kaltim)',
                'nib_or_reg_number': '8120019283741',
                'whatsapp_business_number': '+62 812-5500-990',
                'package': business_pkg,
                'spoc_name': 'Fitri Nur Andriyani',
                'spoc_role': 'Dedicated SPOC & Operations Lead PT MDT',
                'batch_calendar_status': 'IN_REVIEW',
                'batch_calendar_month': 'November 2026',
                'evolution_stage': 5,
                'business_description': (
                    'Jaringan klinik gigi & ortodonti modern dengan 3 cabang di Samarinda, Balikpapan, dan Bontang. '
                    'Layanan utama: Clear Aligner, Behel Ortodonti Spesialis Sp.Ort, Veneer Porselen, Scaling Painless, & Dental Anak.'
                ),
                'target_audience': 'Keluarga muda, profesional, dan remaja/dewasa usia 17-45 tahun di Kalimantan Timur yang mengutamakan kenyamanan perawatan gigi bebas nyeri.',
                'brand_voice': 'Ramah Keluarga, Modern, Informatif & Menenangkan (Zero Dental Anxiety)',
                'marketing_strategy': (
                    'Kampanye rutin pemeriksaan gigi 6 bulan sekali, edukasi perbandingan Clear Aligner vs Behel Konvensional, '
                    'dan routing booking otomatis ke 3 cabang via WhatsApp AI.'
                ),
                'content_guidelines': (
                    '1. Video Reels: Tunjukkan suasana klinik yang nyaman, testimoni pasien senyum percaya diri, & edukasi drg. Maya.\n'
                    '2. Poster/Carousel: Infografis perawatan ortodonti & promo cicilan 0%.\n'
                    '3. Pantangan (Don\'ts): Hindari visual tindakan medis berdarah/ekstrem yang membuat calon pasien takut ke dokter gigi.'
                ),
                'visual_identity_notes': 'Palet Soft Mint, Clean White, Warm Sand, & Deep Charcoal',
                'is_onboarding_completed': False,
                'contract_start_date': date(2026, 6, 15),
                'is_active': True,
            },
        )

        # 3. Buat Users & Role Profiles
        # A. Owner Klinik Estetika (Default Client Demo)
        owner1, created = User.objects.get_or_create(
            username='dr_hendra',
            defaults={
                'first_name': 'dr. Hendra',
                'last_name': 'Wijaya, Sp.DVE',
                'email': 'dr.hendra@klinikestetika.id',
            },
        )
        if created:
            owner1.set_password('mdt2026')
            owner1.save()
        UserProfile.objects.update_or_create(
            user=owner1,
            defaults={
                'tenant': tenant_estetika,
                'role': 'OWNER',
                'job_title': 'Managing Director & Owner Klinik',
                'phone_whatsapp': '+62 811-5800-221',
            },
        )

        # B. Owner Dental Multi-Branch
        owner2, created = User.objects.get_or_create(
            username='drg_maya',
            defaults={
                'first_name': 'drg. Maya',
                'last_name': 'Kusuma, Sp.Ort',
                'email': 'owner@dentalcarekaltim.id',
            },
        )
        if created:
            owner2.set_password('mdt2026')
            owner2.save()
        UserProfile.objects.update_or_create(
            user=owner2,
            defaults={
                'tenant': tenant_dental,
                'role': 'OWNER',
                'job_title': 'Founder Borneo Dental Group',
                'phone_whatsapp': '+62 812-5500-990',
            },
        )

        # C. Admin / SPOC Internal PT MDT (Fitri Nur Andriyani)
        spoc_user, created = User.objects.get_or_create(
            username='fitri_spoc',
            defaults={
                'first_name': 'Fitri Nur',
                'last_name': 'Andriyani',
                'email': 'fitri@mustdhiya.com',
                'is_staff': True,
                'is_superuser': True,
            },
        )
        if created:
            spoc_user.set_password('mdt2026')
            spoc_user.save()
        UserProfile.objects.update_or_create(
            user=spoc_user,
            defaults={
                'tenant': None,
                'role': 'SPOC_ADMIN',
                'job_title': 'Admin / SPOC & Operations Lead PT MDT',
                'phone_whatsapp': '+62 811-555-0100',
            },
        )

        # D. Creative Lead & Tech Lead Internal PT MDT
        creative_user, created = User.objects.get_or_create(
            username='creative_lead',
            defaults={
                'first_name': 'Raka',
                'last_name': 'Pratama',
                'email': 'creative@mustdhiya.com',
                'is_staff': True,
            },
        )
        if created:
            creative_user.set_password('mdt2026')
            creative_user.save()
        UserProfile.objects.update_or_create(
            user=creative_user,
            defaults={
                'tenant': None,
                'role': 'CREATIVE_LEAD',
                'job_title': 'Head of Media & HTPC Content PT MDT',
                'phone_whatsapp': '+62 811-555-0102',
            },
        )

        tech_user, created = User.objects.get_or_create(
            username='tech_lead',
            defaults={
                'first_name': 'Dhiya',
                'last_name': 'Mustofa',
                'email': 'tech@mustdhiya.com',
                'is_staff': True,
            },
        )
        if created:
            tech_user.set_password('mdt2026')
            tech_user.save()
        UserProfile.objects.update_or_create(
            user=tech_user,
            defaults={
                'tenant': None,
                'role': 'TECH_LEAD',
                'job_title': 'Chief AI & Workflow Architect PT MDT',
                'phone_whatsapp': '+62 811-555-0103',
            },
        )

        # 4. Buat UsageQuota sesuai contoh spesifikasi di prompt:
        # Poster: Sisa 12 dari 20 (Total 20, Terpakai 8)
        # Video: Sisa 4 dari 8 (Total 8, Terpakai 4)
        # SLA Response Time Average: 1,2 Menit | Uptime 99.9%
        UsageQuota.objects.update_or_create(
            tenant=tenant_estetika,
            period_month='November 2026',
            defaults={
                'is_current': True,
                'poster_total': 20,
                'poster_used': 8,
                'video_total': 8,
                'video_used': 4,
                'automation_total': 6,
                'automation_used': 2,
                'wa_response_avg_minutes': 1.2,
                'wa_uptime_percent': 99.9,
                'wa_monthly_chats_handled': 1480,
                'wa_ai_resolved_percent': 94.8,
                'max_revisions_per_item': 2,
                'total_minor_revisions_used': 4,
                'change_order_count': 1,
            },
        )

        UsageQuota.objects.update_or_create(
            tenant=tenant_dental,
            period_month='November 2026',
            defaults={
                'is_current': True,
                'poster_total': 40,
                'poster_used': 14,
                'video_total': 16,
                'video_used': 6,
                'automation_total': 12,
                'automation_used': 4,
                'wa_response_avg_minutes': 1.1,
                'wa_uptime_percent': 99.95,
                'wa_monthly_chats_handled': 3120,
                'wa_ai_resolved_percent': 96.2,
                'max_revisions_per_item': 2,
                'total_minor_revisions_used': 3,
                'change_order_count': 0,
            },
        )

        # 5. Buat InstructionTicket awal (dengan quota_deducted=True untuk tiket DONE agar kuota awal tetap 12/20 & 4/8)
        t1, _ = InstructionTicket.objects.update_or_create(
            ticket_number='MDT-2611-A101',
            defaults={
                'tenant': tenant_estetika,
                'created_by': owner1,
                'assigned_spoc': 'Fitri Nur Andriyani (SPOC MDT)',
                'division': 'CS_AI',
                'quota_category': 'NONE',
                'title': 'Update Knowledge Base RAG: Promo Bundling Pico Laser & Skin Booster November',
                'description': (
                    'Mohon tambahkan SOP jawaban CS WA AI untuk paket bundling Pico Laser + DNA Salmon Rp 1.850.000. '
                    'Jika pasien bertanya di atas jam 19.30 malam, arahkan langsung ke slot reservasi dokter besok pagi.'
                ),
                'attachment_reference_name': 'Pricelist_Promo_November_2026.pdf',
                'priority': 'URGENT',
                'status': 'CLIENT_APPROVAL',
                'revision_count': 1,
                'max_allowed_revisions': 2,
                'is_change_order': False,
                'quota_deducted': False,
            },
        )

        t2, _ = InstructionTicket.objects.update_or_create(
            ticket_number='MDT-2611-B204',
            defaults={
                'tenant': tenant_estetika,
                'created_by': owner1,
                'assigned_spoc': 'Fitri Nur Andriyani (SPOC MDT)',
                'division': 'MEDIA_CONTENT',
                'quota_category': 'POSTER',
                'title': 'Carousel Edukasi 7 Slide: Bahaya Krim Merkuri vs Terapi Medis Dokter Sp.DVE',
                'description': (
                    'Buatkan desain carousel 7 slide warna Navy & Emerald elegan untuk Instagram. '
                    'Slide terakhir gunakan CTA keyword "AUDIT" atau "CHECK" langsung ke WhatsApp AI Klinik.'
                ),
                'attachment_reference_name': 'Referensi_BeforeAfter_Pasien_Derma.jpg',
                'priority': 'NORMAL',
                'status': 'INTERNAL_REVIEW',
                'revision_count': 2,
                'max_allowed_revisions': 2,
                'is_change_order': False,
                'quota_deducted': False,
            },
        )

        t3, _ = InstructionTicket.objects.update_or_create(
            ticket_number='MDT-2611-C309',
            defaults={
                'tenant': tenant_estetika,
                'created_by': owner1,
                'assigned_spoc': 'Fitri Nur Andriyani (SPOC MDT)',
                'division': 'MEDIA_CONTENT',
                'quota_category': 'VIDEO',
                'title': 'Reels HTPC 45 Detik: Kenapa Pasien Batal Treatment Hanya Karena Admin Balas 40 Menit?',
                'description': (
                    'Brief video Reels pendek bersama dr. Hendra. Gunakan hook 3 detik pertama yang kuat, '
                    'subtitle dinamis, dan ajakan konsultasi otomatis via WA.'
                ),
                'attachment_reference_name': 'Raw_Footage_DrHendra_04.mp4',
                'priority': 'URGENT',
                'status': 'IN_PROGRESS',
                'revision_count': 3,
                'max_allowed_revisions': 2,
                'is_change_order': True,
                'quota_deducted': False,
            },
        )

        t4, _ = InstructionTicket.objects.update_or_create(
            ticket_number='MDT-2611-D412',
            defaults={
                'tenant': tenant_estetika,
                'created_by': owner1,
                'assigned_spoc': 'Fitri Nur Andriyani (SPOC MDT)',
                'division': 'WORKFLOW_AUTO',
                'quota_category': 'AUTOMATION',
                'title': 'Integrasi Webhook n8n: Reminder H-1 Jadwal Kontrol Pasien ke Google Calendar & WA',
                'description': (
                    'Setiap kali pasien deal booking di CS AI, otomatis catat ke Google Sheets Rekam Reservasi '
                    'dan kirim pesan pengingat otomatis H-1 pukul 16.00 WITA.'
                ),
                'attachment_reference_name': 'Schema_CRM_Klinik_Borneo.xlsx',
                'priority': 'NORMAL',
                'status': 'DONE',
                'revision_count': 1,
                'max_allowed_revisions': 2,
                'is_change_order': False,
                'quota_deducted': True,  # Sudah terhitung dalam kuota terpakai awal
            },
        )

        t5, _ = InstructionTicket.objects.update_or_create(
            ticket_number='MDT-2611-E501',
            defaults={
                'tenant': tenant_estetika,
                'created_by': owner1,
                'assigned_spoc': 'Fitri Nur Andriyani (SPOC MDT)',
                'division': 'WEB_SEO',
                'quota_category': 'AUTOMATION',
                'title': 'Optimasi Landing Page Layanan Laser & Widget Kalkulator Estimasi Sesi Terapi',
                'description': (
                    'Tambahkan halaman khusus layanan Pico Laser di website klinik lengkap dengan tombol CTA '
                    'langsung ke WhatsApp AI dengan pre-filled text.'
                ),
                'attachment_reference_name': 'Copywriting_LandingPage_Laser.docx',
                'priority': 'NORMAL',
                'status': 'SUBMITTED',
                'revision_count': 0,
                'max_allowed_revisions': 2,
                'is_change_order': False,
                'quota_deducted': False,
            },
        )

        InstructionTicket.objects.update_or_create(
            ticket_number='MDT-2611-D418',
            defaults={
                'tenant': tenant_estetika,
                'created_by': owner1,
                'assigned_spoc': 'Fitri Nur Andriyani (SPOC MDT)',
                'division': 'WORKFLOW_AUTO',
                'quota_category': 'AUTOMATION',
                'title': 'Sinkronisasi Webhook n8n: Auto-Tagging Pasien VIP & Riwayat Treatment ke CRM',
                'description': (
                    'Setiap pasien yang sudah menyelesaikan minimal 3x sesi Laser Pico otomatis diberi tag VIP '
                    'di Google Sheets CRM dan mendapat notifikasi voucher prioritas via WhatsApp AI.'
                ),
                'attachment_reference_name': 'Flowchart_AutoTag_VIP_n8n.json',
                'priority': 'NORMAL',
                'status': 'IN_PROGRESS',
                'revision_count': 0,
                'max_allowed_revisions': 2,
                'is_change_order': False,
                'quota_deducted': False,
            },
        )

        # Tiket lengkap lintas 4 divisi untuk Tenant ke-2 (Borneo Dental - drg_maya)
        InstructionTicket.objects.update_or_create(
            ticket_number='MDT-2611-F602',
            defaults={
                'tenant': tenant_dental,
                'created_by': owner2,
                'assigned_spoc': 'Fitri Nur Andriyani (SPOC MDT)',
                'division': 'WORKFLOW_AUTO',
                'quota_category': 'AUTOMATION',
                'title': 'Routing Otomatis Chat WA Pasien Orthodontic ke 3 Cabang (Samarinda, Balikpapan, Bontang)',
                'description': 'Arahkan jadwal dokter spesialis ortodonti sesuai domisili pasien secara otomatis via Flowise + n8n.',
                'attachment_reference_name': 'Jadwal_Praktek_3_Cabang.pdf',
                'priority': 'URGENT',
                'status': 'IN_PROGRESS',
                'revision_count': 1,
                'max_allowed_revisions': 2,
                'is_change_order': False,
                'quota_deducted': False,
            },
        )

        InstructionTicket.objects.update_or_create(
            ticket_number='MDT-2611-F603',
            defaults={
                'tenant': tenant_dental,
                'created_by': owner2,
                'assigned_spoc': 'Fitri Nur Andriyani (SPOC MDT)',
                'division': 'CS_AI',
                'quota_category': 'NONE',
                'title': 'Update SOP CS AI: Simulasi Cicilan 0% Clear Aligner & Behel Ceramic Sp.Ort',
                'description': 'Tambahkan tabel simulasi cicilan 3, 6, dan 12 bulan untuk layanan Clear Aligner di ketiga cabang.',
                'attachment_reference_name': 'Tabel_Cicilan_Aligner_2026.pdf',
                'priority': 'NORMAL',
                'status': 'CLIENT_APPROVAL',
                'revision_count': 0,
                'max_allowed_revisions': 2,
                'is_change_order': False,
                'quota_deducted': False,
            },
        )

        InstructionTicket.objects.update_or_create(
            ticket_number='MDT-2611-F604',
            defaults={
                'tenant': tenant_dental,
                'created_by': owner2,
                'assigned_spoc': 'Fitri Nur Andriyani (SPOC MDT)',
                'division': 'MEDIA_CONTENT',
                'quota_category': 'VIDEO',
                'title': 'Reels Edukasi 45 Detik: Perbandingan Clear Aligner vs Behel Metal Bersama drg. Maya',
                'description': 'Video edukasi santai bebas cemas ke dokter gigi, tutup dengan CTA reservasi cabang terdekat.',
                'attachment_reference_name': 'Footage_ClearAligner_Demo.mp4',
                'priority': 'URGENT',
                'status': 'INTERNAL_REVIEW',
                'revision_count': 1,
                'max_allowed_revisions': 2,
                'is_change_order': False,
                'quota_deducted': False,
            },
        )

        InstructionTicket.objects.update_or_create(
            ticket_number='MDT-2611-F605',
            defaults={
                'tenant': tenant_dental,
                'created_by': owner2,
                'assigned_spoc': 'Fitri Nur Andriyani (SPOC MDT)',
                'division': 'WEB_SEO',
                'quota_category': 'AUTOMATION',
                'title': 'Optimasi Local SEO Google Business Profile & Landing Page 3 Cabang Kaltim',
                'description': 'Optimasi kata kunci "Dokter Gigi Orthodontist Samarinda Balikpapan Bontang" beserta peta interaktif.',
                'attachment_reference_name': 'Audit_Local_SEO_Dental.xlsx',
                'priority': 'NORMAL',
                'status': 'DONE',
                'revision_count': 0,
                'max_allowed_revisions': 2,
                'is_change_order': False,
                'quota_deducted': True,
            },
        )

        # Buat RevisionLog tanpa memicu duplikasi jika sudah ada
        if not t2.revisions.exists():
            RevisionLog.objects.bulk_create([
                RevisionLog(
                    ticket=t2,
                    requested_by=owner1,
                    revision_number=1,
                    notes='Tolong perbesar kontras font pada slide 2 dan tambahkan nomor izin kemenkes alat.',
                    triggered_change_order=False,
                ),
                RevisionLog(
                    ticket=t2,
                    requested_by=owner1,
                    revision_number=2,
                    notes='Ganti foto ilustrasi slide 5 dengan foto ruang tindakan klinik kita.',
                    triggered_change_order=False,
                ),
            ])

        if not t3.revisions.exists():
            RevisionLog.objects.bulk_create([
                RevisionLog(
                    ticket=t3,
                    requested_by=owner1,
                    revision_number=1,
                    notes='Ubah musik latar agar lebih profesional B2B/medis.',
                    triggered_change_order=False,
                ),
                RevisionLog(
                    ticket=t3,
                    requested_by=owner1,
                    revision_number=2,
                    notes='Tambahkan teks highlight "Respon < 1,2 Menit" di detik ke-10.',
                    triggered_change_order=False,
                ),
                RevisionLog(
                    ticket=t3,
                    requested_by=owner1,
                    revision_number=3,
                    notes='Ganti konsep naskah outro dan tambah durasi 20 detik (Melebihi 2x Revisi Minor -> Change Order).',
                    triggered_change_order=True,
                ),
            ])

        # 6. Buat ReportDocument (Modul 2: Weekly, Monthly Executive TCO Summary, & Official Invoice)
        ReportDocument.objects.update_or_create(
            tenant=tenant_estetika,
            document_number='RPT-WK/MDT/2026/XI/01',
            defaults={
                'report_type': 'WEEKLY',
                'title': 'Weekly Performance Report — Minggu ke-1 November 2026',
                'period_label': '01 Nov – 07 Nov 2026',
                'wa_chats_total': 412,
                'sales_conversions_count': 78,
                'conversion_rate_percent': 18.9,
                'published_contents_count': 7,
                'traffic_growth_percent': 29.5,
                'internal_team_estimated_cost': 16500000,
                'mdt_retainer_cost': 11500000,
                'tco_savings_amount': 5000000,
                'tco_savings_percent': 42.5,
                'executive_summary': (
                    'Selama minggu pertama November 2026, CS WhatsApp AI Hybrid MDT menangani 412 percakapan masuk '
                    '(termasuk 164 chat di luar jam kerja pukul 19.00–23.30 WITA) dengan rata-rata waktu respon 1,2 menit. '
                    'Tercatat 78 reservasi tindakan berhasil dikonversi tanpa keterlibatan manual dr. Hendra.'
                ),
                'next_month_strategy': (
                    'Memperkuat konten Reels HTPC dengan keyword CTV "AUDIT" dan mengaktifkan follow-up otomatis H+3 '
                    'bagi calon pasien yang belum menyelesaikan DP reservasi.'
                ),
                'highlights_json': [
                    '412 Total Chat WA Masuk (0% Chat Terlewat di Malam Hari)',
                    '78 Konversi Booking Tindakan Medis (Conversion Rate 18,9%)',
                    '5 Poster/Carousel + 2 Video Reels Terbit Tepat Jadwal Batch',
                    'Response Time Average: 1,2 Menit (SLA Uptime 99,9%)',
                ],
                'published_at': date(2026, 11, 2),
            },
        )

        ReportDocument.objects.update_or_create(
            tenant=tenant_estetika,
            document_number='RPT-MO/MDT/2026/X/01',
            defaults={
                'report_type': 'MONTHLY',
                'title': 'Monthly Executive Summary & TCO Efficiency Report — Oktober 2026',
                'period_label': 'Oktober 2026 (Full Month)',
                'wa_chats_total': 1480,
                'sales_conversions_count': 284,
                'conversion_rate_percent': 19.2,
                'published_contents_count': 28,
                'traffic_growth_percent': 46.8,
                'internal_team_estimated_cost': 16500000,
                'mdt_retainer_cost': 9500000,
                'tco_savings_amount': 7000000,
                'tco_savings_percent': 42.4,
                'executive_summary': (
                    'Implementasi penuh kerangka 5 Tahap MDT (Serve -> Understand -> Systemize -> Automate -> AI) '
                    'berhasil memangkas Total Cost of Ownership (TCO) operasional digital sebesar 42,4% dibanding '
                    'mempekerjakan 4 staf internal terpisah (Estimasi Rp 16,5 Juta/bln termasuk BPJS, THR & perangkat). '
                    'Klinik kini beroperasi 100% System-Dependent tanpa beban pengawasan harian Owner.'
                ),
                'next_month_strategy': (
                    'Ekspansi Knowledge Base pgvector untuk layanan Anti-Aging & integrasi pengingat kontrol ulang '
                    'otomatis setiap 28 hari melalui workflow n8n.'
                ),
                'highlights_json': [
                    'Efisiensi TCO >42% vs Gaji Tim Internal (Hemat Rp 84 Juta / Tahun)',
                    'Pertumbuhan Traffic Organik & Inbound WA +46,8% MoM',
                    'Zero Turnover Risk & 100% Kalender Konten Terbit Tepat Waktu',
                    'AI RAG Zero-Hallucination Accuracy: 99,4% Sesuai SOP Medis Klinik',
                ],
                'published_at': date(2026, 11, 1),
            },
        )

        ReportDocument.objects.update_or_create(
            tenant=tenant_estetika,
            document_number='INV/MDT/2026/XI/108',
            defaults={
                'report_type': 'INVOICE',
                'title': 'Official Retainer Invoice & DDaaS Factsheet — November 2026',
                'period_label': 'Periode Retainer: 01 – 30 November 2026',
                'wa_chats_total': 1480,
                'sales_conversions_count': 284,
                'conversion_rate_percent': 19.2,
                'published_contents_count': 28,
                'traffic_growth_percent': 46.8,
                'internal_team_estimated_cost': 16500000,
                'mdt_retainer_cost': 11500000,
                'tco_savings_amount': 5000000,
                'tco_savings_percent': 42.4,
                'executive_summary': (
                    'Tagihan Retainer Bulanan Growth Package DDaaS PT Mustdhiya Teknologi Indonesia (NIB: 1609260063203). '
                    'Mencakup seluruh operasional Divisi CS WhatsApp AI 24/7, Divisi Media & Konten (20 Poster + 8 Reels), '
                    'Divisi Web Application & SEO, serta Divisi Workflow Automation (n8n + Flowise + pgvector).'
                ),
                'next_month_strategy': 'Status Pembayaran: LUNAS (PAID) — Dijamin SLA Uptime 99,9% & Garansi Anti-Vacancy.',
                'highlights_json': [
                    'PT MUSTDHIYA TEKNOLOGI INDONESIA — NIB OSS: 1609260063203',
                    'Binaan BRIDA Provinsi Kaltim & FST UMKT | TOP 3.000 Founders Arena 2026',
                    'Paket Aktif: Growth Package DDaaS (Rp 11.500.000 / bulan)',
                    'Dedicated SPOC: Fitri Nur Andriyani',
                ],
                'published_at': date(2026, 11, 1),
            },
        )

        # 7. Buat KnowledgeBaseEmbedding (pgvector RAG simulation data)
        if not tenant_estetika.knowledge_chunks.exists():
            KnowledgeBaseEmbedding.objects.bulk_create([
                KnowledgeBaseEmbedding(
                    tenant=tenant_estetika,
                    category='SOP Harga & Tindakan Medis',
                    question_pattern='Berapa biaya Pico Laser dan apakah ada downtime kemerahan?',
                    approved_answer=(
                        'Biaya Pico Laser Glow di Klinik Estetika Borneo mulai Rp 950.000/sesi (atau Paket Bundling '
                        'Pico + Skin Booster Rp 1.850.000). Downtime sangat minimal (hanya kemerahan ringan 2-4 jam). '
                        'Apakah Kakak ingin kami cekkan jadwal konsultasi dr. Hendra besok pagi atau sore?'
                    ),
                    embedding_model='text-embedding-3-small (PostgreSQL pgvector 1536d)',
                    vector_preview=[0.0241, -0.0189, 0.0442, 0.0812, -0.0315, 0.0194],
                    is_synced_to_flowise=True,
                ),
                KnowledgeBaseEmbedding(
                    tenant=tenant_estetika,
                    category='SOP Penanganan Jam Malam (After-Hours)',
                    question_pattern='Chat masuk pukul 19.30 - 06.00 WITA menanyakan slot booking mendadak',
                    approved_answer=(
                        'Halo Kak! Terima kasih telah menghubungi Klinik Estetika Borneo. Saat ini klinik sudah tutup '
                        'namun Asisten AI Resmi kami siap membantu mengunci jadwal reservasi Kakak malam ini agar tidak '
                        'kehabisan kuota besok pagi. Boleh infokan nama lengkap & keluhan kulit utamanya?'
                    ),
                    embedding_model='text-embedding-3-small (PostgreSQL pgvector 1536d)',
                    vector_preview=[-0.0112, 0.0531, -0.0094, 0.0623, 0.0178, -0.0411],
                    is_synced_to_flowise=True,
                ),
                KnowledgeBaseEmbedding(
                    tenant=tenant_estetika,
                    category='Objection Handling (Keberatan Harga)',
                    question_pattern='Pasien membandingkan harga dengan krim racikan online tanpa izin BPOM',
                    approved_answer=(
                        'Kami sangat memahami pertimbangan Kakak. Seluruh tindakan di Klinik Estetika Borneo diawasi '
                        'langsung oleh Dokter Spesialis (Sp.DVE) dengan alat berizin Kemenkes resmi sehingga aman '
                        'jangka panjang tanpa risiko okronosis/ketergantungan merkuri.'
                    ),
                    embedding_model='text-embedding-3-small (PostgreSQL pgvector 1536d)',
                    vector_preview=[0.0391, 0.0124, -0.0287, 0.0459, -0.0192, 0.0338],
                    is_synced_to_flowise=True,
                ),
            ])

        # 8. Buat contoh Lead Audit CS WA
        if not AuditLeadRequest.objects.exists():
            AuditLeadRequest.objects.create(
                request_type='FREE_AUDIT',
                owner_name='dr. Farhan Akbar',
                business_name='Klinik Utama Sehat Mandiri Balikpapan',
                industry='Klinik Pratama & Laboratorium',
                whatsapp_number='+62 813-4700-8811',
                target_cs_whatsapp='+62 813-4700-9900',
                selected_package_code='PILOT',
                ctv_keyword='AUDIT',
                notes='Ingin di-mystery shopping pada jam 19.30 malam karena banyak komplain pasien chat baru dibalas besok siang.',
            )

    ensure_omnichannel_seed_data()


def ensure_omnichannel_seed_data():
    """
    Menyiapkan 6 konfigurasi channel AI CS per tenant (WhatsApp, Telegram, Instagram,
    Shopee, Tokopedia, TikTok) serta sampel sesi percakapan audit (Sedang Berlangsung,
    Sudah Berlangsung, dan Perlu Di-Up) secara idempoten tanpa menyentuh kuota/tiket eksisting.
    """
    if OmnichannelCSConfig.objects.exists():
        return

    seeded_tenants = list(
        Tenant.objects.filter(slug__in=['klinik-estetika-borneo', 'borneo-dental-multi-branch'])
    )
    if not seeded_tenants:
        return

    now_dt = timezone.now()

    with transaction.atomic():
        tenant_configs_map = {}

        for tenant in seeded_tenants:
            is_estetika = tenant.slug == 'klinik-estetika-borneo'
            sla_val = 1.2 if is_estetika else 1.1

            channel_specs = [
                (
                    'WHATSAPP',
                    tenant.whatsapp_business_number or ('+62 811-5550-8899' if is_estetika else '+62 812-5400-1122'),
                    'AI_AUTO',
                    (
                        'Ramah, empatik, dan fokus edukasi perawatan resmi dokter spesialis '
                        'serta mengarahkan reservasi jadwal konsultasi.'
                    ),
                    (
                        f"Halo Kak! Selamat datang di {tenant.company_name}. "
                        f"Ada informasi layanan atau reservasi jadwal yang bisa AI CS bantu hari ini?"
                    ),
                    (
                        f"Baik Kak, permintaan prioritas ini langsung kami teruskan ke "
                        f"{tenant.spoc_name} untuk tindak lanjut cepat."
                    ),
                    'harga,promo,booking,daftar,cicilan,konsultasi,komplain,refund,laser,aligner',
                ),
                (
                    'TELEGRAM',
                    '@KlinikEstetikaBorneoBot' if is_estetika else '@BorneoDentalCSBot',
                    'AI_AUTO',
                    'Informatif, ringkas, dan responsif untuk FAQ jam operasional, lokasi cabang, dan pricelist dasar.',
                    (
                        f"Halo dari bot resmi {tenant.company_name}. "
                        f"Silakan ketik pertanyaan seputar jam praktik, lokasi, atau layanan."
                    ),
                    (
                        f"Pertanyaan Kakak telah kami catat dan eskalasikan ke tim admin {tenant.company_name}."
                    ),
                    'booking,jadwal,dokter,cabang,pricelist,komplain',
                ),
                (
                    'INSTAGRAM',
                    '@klinikestetika.borneo' if is_estetika else '@borneodental.id',
                    'HYBRID_DRAFT',
                    'Hangat, komunikatif untuk DM Reels/Story CTV, mengarahkan prospek ke reservasi atau follow-up SPOC.',
                    (
                        f"Halo Kak! Terima kasih sudah DM {tenant.company_name}. "
                        f"Kami siap bantu info promo resmi dan ketersediaan slot dokter."
                    ),
                    (
                        f"Terima kasih Kak, admin {tenant.company_name} akan segera mengirim detail slot yang tersedia."
                    ),
                    'promo,cicilan,slot,dokter,daftar,audit,konsultasi',
                ),
                (
                    'SHOPEE',
                    'Estetika Borneo Official Shop' if is_estetika else 'Borneo Dental Care Official',
                    'HYBRID_DRAFT',
                    'Cepat, solutif untuk tanya stok skincare/perawatan, status pengiriman resi, dan keluhan paket.',
                    (
                        f"Halo Kak, terima kasih telah menghubungi toko resmi {tenant.company_name} di Shopee. "
                        f"Ada produk atau pesanan yang ingin ditanyakan?"
                    ),
                    (
                        f"Mohon maaf atas ketidaknyamanannya Kak, pesanan ini langsung kami eskalasikan ke CS Admin untuk cek resi."
                    ),
                    'komplain,resi,terlambat,refund,rusak,stok,voucher',
                ),
                (
                    'TOKOPEDIA',
                    'Klinik Estetika Derma Store' if is_estetika else 'Borneo Dental Store',
                    'AI_AUTO',
                    'Profesional dan akurat untuk transaksi B2C, detail produk BPOM, serta permintaan faktur/nota.',
                    (
                        f"Selamat datang di {tenant.company_name} Tokopedia. "
                        f"Silakan tanyakan detail produk atau kelengkapan transaksi Kakak."
                    ),
                    (
                        f"Permintaan dokumen/transaksi Kakak sedang kami teruskan ke tim keuangan & SPOC."
                    ),
                    'faktur,invoice,komplain,retur,grosir,paket',
                ),
                (
                    'TIKTOK',
                    '@klinikestetikaborneo' if is_estetika else '@borneodental.kaltim',
                    'AI_AUTO',
                    'Antusias, ringkas, melayani komentar & DM TikTok dari konten edukasi serta keyword CTV.',
                    (
                        f"Halo Kak dari TikTok {tenant.company_name}! "
                        f"Mau cek layanan yang lagi ramai dibahas di video tadi?"
                    ),
                    (
                        f"Sip Kak, tim konsultan kami akan lanjutkan follow-up detailnya ya."
                    ),
                    'harga,promo,link,daftar,booking,lokasi',
                ),
            ]

            tenant_configs_map[tenant.slug] = {}
            for channel_code, identifier, mode, persona, greeting, fallback, keywords in channel_specs:
                cfg, _ = OmnichannelCSConfig.objects.update_or_create(
                    tenant=tenant,
                    channel=channel_code,
                    defaults={
                        'is_enabled': True,
                        'auto_reply_mode': mode,
                        'channel_identifier': identifier[:120],
                        'ai_persona_prompt': persona,
                        'use_business_dna': True,
                        'greeting_message': greeting,
                        'fallback_message': fallback,
                        'follow_up_keywords': keywords,
                        'escalation_target': f"{tenant.spoc_name} (SPOC MDT)"[:120],
                        'sla_target_minutes': sla_val,
                    },
                )
                tenant_configs_map[tenant.slug][channel_code] = cfg

        if not OmnichannelChatSession.objects.exists():
            estetika = next((t for t in seeded_tenants if t.slug == 'klinik-estetika-borneo'), None)
            if estetika:
                est_cfgs = tenant_configs_map.get(estetika.slug, {})
                estetika_sessions = [
                    {
                        'channel': 'WHATSAPP',
                        'external_session_id': 'WA-EST-2611-01',
                        'customer_name': 'Rina Permata',
                        'customer_handle': '+62 813-4500-2211',
                        'status': 'ONGOING',
                        'needs_follow_up': True,
                        'follow_up_resolved': False,
                        'follow_up_reason': 'Minta jadwal konsultasi Pico Laser + harga paket bundling malam ini',
                        'last_message_preview': 'Baik Kak Rina, slot konsultasi dr. Sp.DVE malam ini sedang kami konfirmasi dengan SPOC.',
                        'ai_summary': 'Prospek high-intent paket Pico Laser bundling; butuh konfirmasi slot dokter jam 19.30 WITA.',
                        'ai_handled': True,
                        'source': 'WEBHOOK',
                        'started_at': now_dt - timedelta(minutes=28),
                        'last_message_at': now_dt - timedelta(minutes=4),
                        'ended_at': None,
                        'transcript_json': [
                            {
                                'role': 'CUSTOMER',
                                'sender': 'Rina Permata',
                                'text': 'Halo min, kalau ambil paket Pico Laser 3x sesi malam ini masih ada slot dokter?',
                                'timestamp': (now_dt - timedelta(minutes=28)).isoformat(),
                                'ai_generated': False,
                            },
                            {
                                'role': 'AI',
                                'sender': 'AI CS WhatsApp',
                                'text': 'Halo Kak Rina! Terima kasih telah menghubungi Klinik Estetika Borneo. Untuk paket Pico Laser ditangani langsung oleh dokter Sp.DVE. Boleh dibantu preferensi cabang Samarinda atau jam kedatangan?',
                                'timestamp': (now_dt - timedelta(minutes=27)).isoformat(),
                                'ai_generated': True,
                            },
                            {
                                'role': 'CUSTOMER',
                                'sender': 'Rina Permata',
                                'text': 'Saya maunya jam 19.30 malam ini ya, sekalian tanya total harga paket bundling + krim post-laser.',
                                'timestamp': (now_dt - timedelta(minutes=4)).isoformat(),
                                'ai_generated': False,
                            },
                        ],
                    },
                    {
                        'channel': 'INSTAGRAM',
                        'external_session_id': 'IG-EST-2611-02',
                        'customer_name': 'Nadia Kusuma',
                        'customer_handle': '@nadiakusuma_smd',
                        'status': 'ONGOING',
                        'needs_follow_up': True,
                        'follow_up_resolved': False,
                        'follow_up_reason': 'Tanya ketersediaan slot dokter Sp.DVE Sabtu & cicilan treatment',
                        'last_message_preview': 'Apakah promo skin barrier Sabtu besok bisa cicilan 0% atau DP dulu?',
                        'ai_summary': 'Lead DM Instagram dari Reels edukasi; menanyakan skema cicilan & slot Sabtu.',
                        'ai_handled': True,
                        'source': 'WEBHOOK',
                        'started_at': now_dt - timedelta(minutes=45),
                        'last_message_at': now_dt - timedelta(minutes=11),
                        'ended_at': None,
                        'transcript_json': [
                            {
                                'role': 'CUSTOMER',
                                'sender': 'Nadia Kusuma',
                                'text': 'Halo kak, lihat Reels barusan. Apakah promo skin barrier Sabtu besok bisa cicilan 0% atau DP dulu?',
                                'timestamp': (now_dt - timedelta(minutes=45)).isoformat(),
                                'ai_generated': False,
                            },
                            {
                                'role': 'AI',
                                'sender': 'AI CS Instagram',
                                'text': 'Halo Kak Nadia! Terima kasih sudah DM Klinik Estetika Borneo. Kami siapkan opsi DP reservasi & skema pembayaran resmi klinik, sebentar kami sambungkan ke SPOC agar dikirim rinciannya.',
                                'timestamp': (now_dt - timedelta(minutes=11)).isoformat(),
                                'ai_generated': True,
                            },
                        ],
                    },
                    {
                        'channel': 'SHOPEE',
                        'external_session_id': 'SHP-EST-2611-03',
                        'customer_name': 'Budi Santoso',
                        'customer_handle': 'shopee_budi88',
                        'status': 'COMPLETED',
                        'needs_follow_up': True,
                        'follow_up_resolved': False,
                        'follow_up_reason': 'Komplain pengiriman serum post-laser terlambat 1 hari, butuh konfirmasi resi',
                        'last_message_preview': 'AI sudah catat nomor pesanan #SHP99201, menunggu admin kirim update resi ekspedisi.',
                        'ai_summary': 'Sesi chat selesai di AI namun wajib di-up admin untuk verifikasi resi keterlambatan kurir.',
                        'ai_handled': True,
                        'source': 'WEBHOOK',
                        'started_at': now_dt - timedelta(hours=3),
                        'last_message_at': now_dt - timedelta(hours=2, minutes=40),
                        'ended_at': now_dt - timedelta(hours=2, minutes=40),
                        'transcript_json': [
                            {
                                'role': 'CUSTOMER',
                                'sender': 'Budi Santoso',
                                'text': 'Min, orderan serum post-laser saya #SHP99201 statusnya kok belum bergerak dari kemarin?',
                                'timestamp': (now_dt - timedelta(hours=3)).isoformat(),
                                'ai_generated': False,
                            },
                            {
                                'role': 'AI',
                                'sender': 'AI CS Shopee',
                                'text': 'Mohon maaf atas keterlambatannya Kak Budi. Pesanan #SHP99201 telah kami tandai prioritas untuk dicek resi ekspedisinya oleh admin kami.',
                                'timestamp': (now_dt - timedelta(hours=2, minutes=58)).isoformat(),
                                'ai_generated': True,
                            },
                            {
                                'role': 'CUSTOMER',
                                'sender': 'Budi Santoso',
                                'text': 'Oke tolong di-up ya min biar hari ini bisa sampai Samarinda.',
                                'timestamp': (now_dt - timedelta(hours=2, minutes=40)).isoformat(),
                                'ai_generated': False,
                            },
                        ],
                    },
                    {
                        'channel': 'TELEGRAM',
                        'external_session_id': 'TG-EST-2611-04',
                        'customer_name': 'Dewi Anggraini',
                        'customer_handle': '@dewi_anggraini',
                        'status': 'COMPLETED',
                        'needs_follow_up': False,
                        'follow_up_resolved': False,
                        'follow_up_reason': '',
                        'last_message_preview': 'Klinik buka Senin-Minggu pukul 09.00-20.00 WITA di Jl. Ahmad Yani Samarinda.',
                        'ai_summary': 'FAQ jam operasional dan alamat klinik terjawab tuntas oleh AI CS tanpa perlu eskalasi.',
                        'ai_handled': True,
                        'source': 'WEBHOOK',
                        'started_at': now_dt - timedelta(hours=5),
                        'last_message_at': now_dt - timedelta(hours=4, minutes=55),
                        'ended_at': now_dt - timedelta(hours=4, minutes=55),
                        'transcript_json': [
                            {
                                'role': 'CUSTOMER',
                                'sender': 'Dewi Anggraini',
                                'text': 'Jam buka Klinik Estetika Borneo hari Minggu jam berapa dan alamat lengkapnya?',
                                'timestamp': (now_dt - timedelta(hours=5)).isoformat(),
                                'ai_generated': False,
                            },
                            {
                                'role': 'AI',
                                'sender': 'AI CS Telegram',
                                'text': 'Klinik buka Senin-Minggu pukul 09.00-20.00 WITA di Jl. Ahmad Yani Samarinda. Terima kasih telah menghubungi kami!',
                                'timestamp': (now_dt - timedelta(hours=4, minutes=55)).isoformat(),
                                'ai_generated': True,
                            },
                        ],
                    },
                    {
                        'channel': 'TOKOPEDIA',
                        'external_session_id': 'TPD-EST-2611-05',
                        'customer_name': 'Hendro Wijoyo',
                        'customer_handle': 'tokped_hendro',
                        'status': 'COMPLETED',
                        'needs_follow_up': True,
                        'follow_up_resolved': True,
                        'follow_up_reason': 'Permintaan faktur pajak pembelian paket skincare klinik',
                        'last_message_preview': 'Faktur pajak PDF sudah dikirimkan oleh tim SPOC melalui pesan Tokopedia.',
                        'ai_summary': 'Permintaan faktur pajak telah ditangani dan ditandai Sudah Di-Up oleh SPOC.',
                        'ai_handled': False,
                        'source': 'WEBHOOK',
                        'started_at': now_dt - timedelta(days=1, hours=2),
                        'last_message_at': now_dt - timedelta(days=1, hours=1),
                        'ended_at': now_dt - timedelta(days=1, hours=1),
                        'transcript_json': [
                            {
                                'role': 'CUSTOMER',
                                'sender': 'Hendro Wijoyo',
                                'text': 'Halo, saya butuh faktur pajak untuk pembelian 5 paket skincare klinik kemarin.',
                                'timestamp': (now_dt - timedelta(days=1, hours=2)).isoformat(),
                                'ai_generated': False,
                            },
                            {
                                'role': 'AI',
                                'sender': 'AI CS Tokopedia',
                                'text': 'Baik Pak Hendro, permintaan faktur pajak kami teruskan ke tim keuangan & SPOC kami.',
                                'timestamp': (now_dt - timedelta(days=1, hours=1, minutes=55)).isoformat(),
                                'ai_generated': True,
                            },
                            {
                                'role': 'STAFF',
                                'sender': 'Fitri Nur Andriyani',
                                'text': 'Faktur pajak PDF sudah dikirimkan oleh tim SPOC melalui pesan Tokopedia.',
                                'timestamp': (now_dt - timedelta(days=1, hours=1)).isoformat(),
                                'ai_generated': False,
                            },
                        ],
                    },
                    {
                        'channel': 'TIKTOK',
                        'external_session_id': 'TT-EST-2611-06',
                        'customer_name': 'Sinta Maharani',
                        'customer_handle': '@sintamaharani.id',
                        'status': 'ONGOING',
                        'needs_follow_up': False,
                        'follow_up_resolved': False,
                        'follow_up_reason': '',
                        'last_message_preview': 'Betul Kak Sinta, keyword AUDIT untuk konsultasi skin barrier bisa langsung klaim di bio kami.',
                        'ai_summary': 'Interaksi aktif DM TikTok dari konten edukasi skin barrier (belum memerlukan eskalasi).',
                        'ai_handled': True,
                        'source': 'WEBHOOK',
                        'started_at': now_dt - timedelta(minutes=18),
                        'last_message_at': now_dt - timedelta(minutes=6),
                        'ended_at': None,
                        'transcript_json': [
                            {
                                'role': 'CUSTOMER',
                                'sender': 'Sinta Maharani',
                                'text': 'Kak saya ketik AUDIT dari video TikTok tadi, cara cek kondisi skin barrier gimana ya?',
                                'timestamp': (now_dt - timedelta(minutes=18)).isoformat(),
                                'ai_generated': False,
                            },
                            {
                                'role': 'AI',
                                'sender': 'AI CS TikTok',
                                'text': 'Betul Kak Sinta, keyword AUDIT untuk konsultasi skin barrier bisa langsung klaim di bio kami atau isi jenis kulit Kakak di sini agar AI bantu rangkumkan.',
                                'timestamp': (now_dt - timedelta(minutes=6)).isoformat(),
                                'ai_generated': True,
                            },
                        ],
                    },
                ]
                for item in estetika_sessions:
                    OmnichannelChatSession.objects.update_or_create(
                        tenant=estetika,
                        channel=item['channel'],
                        external_session_id=item['external_session_id'],
                        defaults={
                            'config': est_cfgs.get(item['channel']),
                            'customer_name': item['customer_name'],
                            'customer_handle': item['customer_handle'],
                            'status': item['status'],
                            'needs_follow_up': item['needs_follow_up'],
                            'follow_up_resolved': item['follow_up_resolved'],
                            'follow_up_reason': item['follow_up_reason'],
                            'last_message_preview': item['last_message_preview'],
                            'ai_summary': item['ai_summary'],
                            'transcript_json': item['transcript_json'],
                            'message_count': len(item['transcript_json']),
                            'ai_handled': item['ai_handled'],
                            'source': item['source'],
                            'started_at': item['started_at'],
                            'last_message_at': item['last_message_at'],
                            'ended_at': item['ended_at'],
                        },
                    )

            dental = next((t for t in seeded_tenants if t.slug == 'borneo-dental-multi-branch'), None)
            if dental:
                dnt_cfgs = tenant_configs_map.get(dental.slug, {})
                dental_sessions = [
                    {
                        'channel': 'WHATSAPP',
                        'external_session_id': 'WA-DNT-2611-01',
                        'customer_name': 'Andi Pratama',
                        'customer_handle': '+62 812-8800-3344',
                        'status': 'ONGOING',
                        'needs_follow_up': True,
                        'follow_up_resolved': False,
                        'follow_up_reason': 'Minta simulasi cicilan 0% Clear Aligner cabang Balikpapan',
                        'last_message_preview': 'Boleh dibantu simulasi cicilan 12 bulan untuk Clear Aligner cabang Balikpapan?',
                        'ai_summary': 'Prospek ortodonti Balikpapan meminta simulasi cicilan Clear Aligner.',
                        'ai_handled': True,
                        'source': 'WEBHOOK',
                        'started_at': now_dt - timedelta(minutes=35),
                        'last_message_at': now_dt - timedelta(minutes=8),
                        'ended_at': None,
                        'transcript_json': [
                            {
                                'role': 'CUSTOMER',
                                'sender': 'Andi Pratama',
                                'text': 'Boleh dibantu simulasi cicilan 12 bulan untuk Clear Aligner cabang Balikpapan?',
                                'timestamp': (now_dt - timedelta(minutes=35)).isoformat(),
                                'ai_generated': False,
                            },
                            {
                                'role': 'AI',
                                'sender': 'AI CS WhatsApp',
                                'text': 'Halo Pak Andi! Untuk Clear Aligner cabang Balikpapan tersedia opsi cicilan 0%. Admin SPOC kami akan segera kirimkan rinciannya.',
                                'timestamp': (now_dt - timedelta(minutes=8)).isoformat(),
                                'ai_generated': True,
                            },
                        ],
                    },
                    {
                        'channel': 'INSTAGRAM',
                        'external_session_id': 'IG-DNT-2611-02',
                        'customer_name': 'Putri Lestari',
                        'customer_handle': '@putrilestari_bpn',
                        'status': 'COMPLETED',
                        'needs_follow_up': False,
                        'follow_up_resolved': False,
                        'follow_up_reason': '',
                        'last_message_preview': 'Jadwal scaling gigi tersedia setiap hari mulai pukul 10.00 WITA.',
                        'ai_summary': 'Informasi jadwal scaling gigi terjawab otomatis oleh AI CS.',
                        'ai_handled': True,
                        'source': 'WEBHOOK',
                        'started_at': now_dt - timedelta(hours=4),
                        'last_message_at': now_dt - timedelta(hours=3, minutes=50),
                        'ended_at': now_dt - timedelta(hours=3, minutes=50),
                        'transcript_json': [
                            {
                                'role': 'CUSTOMER',
                                'sender': 'Putri Lestari',
                                'text': 'Halo kak, jadwal scaling gigi hari kerja buka jam berapa?',
                                'timestamp': (now_dt - timedelta(hours=4)).isoformat(),
                                'ai_generated': False,
                            },
                            {
                                'role': 'AI',
                                'sender': 'AI CS Instagram',
                                'text': 'Jadwal scaling gigi tersedia setiap hari mulai pukul 10.00 WITA.',
                                'timestamp': (now_dt - timedelta(hours=3, minutes=50)).isoformat(),
                                'ai_generated': True,
                            },
                        ],
                    },
                ]
                for item in dental_sessions:
                    OmnichannelChatSession.objects.update_or_create(
                        tenant=dental,
                        channel=item['channel'],
                        external_session_id=item['external_session_id'],
                        defaults={
                            'config': dnt_cfgs.get(item['channel']),
                            'customer_name': item['customer_name'],
                            'customer_handle': item['customer_handle'],
                            'status': item['status'],
                            'needs_follow_up': item['needs_follow_up'],
                            'follow_up_resolved': item['follow_up_resolved'],
                            'follow_up_reason': item['follow_up_reason'],
                            'last_message_preview': item['last_message_preview'],
                            'ai_summary': item['ai_summary'],
                            'transcript_json': item['transcript_json'],
                            'message_count': len(item['transcript_json']),
                            'ai_handled': item['ai_handled'],
                            'source': item['source'],
                            'started_at': item['started_at'],
                            'last_message_at': item['last_message_at'],
                            'ended_at': item['ended_at'],
                        },
                    )

    ensure_cs_wa_funnel_seed_data()


def ensure_cs_wa_funnel_seed_data():
    """
    Seed idempotent data CS WA Lead Funnel (4-Stage Funnel) & WhatsAppMessageLog
    untuk demo tracking prospek n8n + Flowise RAG.
    """
    estetika = Tenant.objects.filter(slug='klinik-estetika-borneo').first()
    if estetika and not WhatsAppLead.objects.filter(tenant=estetika).exists():
        now_dt = timezone.localtime(timezone.now())
        night_21 = now_dt.replace(hour=21, minute=15, second=0, microsecond=0)
        night_23 = now_dt.replace(hour=23, minute=40, second=0, microsecond=0)
        day_10 = now_dt.replace(hour=10, minute=20, second=0, microsecond=0)
        day_14 = now_dt.replace(hour=14, minute=5, second=0, microsecond=0)

        samples = [
            {
                'phone_number': '6281255001122',
                'display_name': 'Nadia Kusuma',
                'funnel_status': 'CLOSING',
                'handoff_status': 'RESOLVED',
                'confidence_score': 0.96,
                'first_response_time_sec': 34,
                'source_channel': 'META_ADS',
                'lead_metadata': {'segmen': 'pasien_baru', 'layanan': 'Pico Laser + Skin Booster', 'kota': 'Samarinda'},
                'ts': night_21,
                'user_msg': 'Malam kak, mau booking Pico Laser + Skin Booster besok jam 10 sama dr. Hendra.',
                'ai_msg': 'Selamat malam Kak Nadia! Slot jam 10.00 WITA besok tersedia. Paket bundling Rp 1.850.000 sudah kami kunci.',
            },
            {
                'phone_number': '6281344889900',
                'display_name': 'Rani Maharani',
                'funnel_status': 'SANGAT_TERTARIK',
                'handoff_status': 'PERLU_DI_UP',
                'confidence_score': 0.78,
                'first_response_time_sec': 48,
                'source_channel': 'OUTREACH_APOTEK',
                'lead_metadata': {'segmen': 'kulit_sensitif', 'layanan': 'Konsultasi Dokter Sp.DVE', 'kota': 'Balikpapan'},
                'ts': night_23,
                'user_msg': 'Kak saya lagi hamil 5 bulan, aman gak ya pakai treatment pencerah & berapa biaya cicilan?',
                'ai_msg': 'Terima kasih Kak Rani. Untuk kondisi kehamilan, tim SPOC/Dokter kami akan mengonfirmasi protokol aman secara langsung.',
            },
            {
                'phone_number': '6282199887766',
                'display_name': 'Dina Anggraini',
                'funnel_status': 'TERTARIK',
                'handoff_status': 'AI_HANDLED',
                'confidence_score': 0.92,
                'first_response_time_sec': 29,
                'source_channel': 'REFERRAL_MHS',
                'lead_metadata': {'segmen': 'mahasiswa', 'layanan': 'Acne Peeling Basic', 'kota': 'Samarinda'},
                'ts': day_10,
                'user_msg': 'Kak kalau perawatan jerawat mahasiswa ada paket apa aja?',
                'ai_msg': 'Halo Kak Dina! Kami ada paket Acne Peeling Basic mulai Rp 350.000 dengan konsultasi dokter.',
            },
            {
                'phone_number': '6285211223344',
                'display_name': 'Budi Santoso',
                'funnel_status': 'MENJAWAB',
                'handoff_status': 'AI_HANDLED',
                'confidence_score': 0.90,
                'first_response_time_sec': 41,
                'source_channel': 'ORGANIC',
                'lead_metadata': {'segmen': 'umum', 'layanan': 'Informasi Jam Buka', 'kota': 'Samarinda'},
                'ts': day_14,
                'user_msg': 'Halo klinik buka hari Minggu gak?',
                'ai_msg': 'Halo Kak Budi, Klinik Estetika Borneo buka Senin–Minggu pukul 09.00–20.00 WITA.',
            },
        ]
        for s in samples:
            lead = WhatsAppLead.objects.create(
                tenant=estetika,
                phone_number=s['phone_number'],
                display_name=s['display_name'],
                funnel_status=s['funnel_status'],
                handoff_status=s['handoff_status'],
                confidence_score=s['confidence_score'],
                first_response_time_sec=s['first_response_time_sec'],
                source_channel=s['source_channel'],
                lead_metadata=s['lead_metadata'],
            )
            WhatsAppMessageLog.objects.create(
                lead=lead,
                sender='USER',
                message_text=s['user_msg'],
                n8n_execution_id='seed-n8n-001',
                timestamp=s['ts'],
            )
            WhatsAppMessageLog.objects.create(
                lead=lead,
                sender='AI_FLOWISE',
                message_text=s['ai_msg'],
                n8n_execution_id='seed-n8n-001',
                timestamp=s['ts'] + timedelta(seconds=s['first_response_time_sec']),
            )

    dental = Tenant.objects.filter(slug='borneo-dental-multi-branch').first()
    if dental and not WhatsAppLead.objects.filter(tenant=dental).exists():
        d_lead = WhatsAppLead.objects.create(
            tenant=dental,
            phone_number='6281177889900',
            display_name='Sinta Permata',
            funnel_status='TERTARIK',
            handoff_status='AI_HANDLED',
            confidence_score=0.93,
            first_response_time_sec=38,
            source_channel='META_ADS',
            lead_metadata={'layanan': 'Scaling & Bleaching', 'cabang': 'Samarinda Kota'},
        )
        WhatsAppMessageLog.objects.create(
            lead=d_lead,
            sender='USER',
            message_text='Halo, promo scaling gigi bulan ini berapa?',
            n8n_execution_id='seed-n8n-dental-001',
        )

    ensure_toolkit_adspy_seed_data()


def ensure_toolkit_adspy_seed_data():
    """Seed idempotent data awal The Ultimate Content Toolkit & AdSpy Intelligence per Tenant."""
    from .services.toolkit_analyzer import (
        auto_analyze_ad_spy_item,
        auto_analyze_toolkit_profile,
        recompute_tracker_verdicts,
    )

    estetika = Tenant.objects.filter(slug='klinik-estetika-borneo').first()
    if estetika:
        if not ContentToolkitProfile.objects.filter(tenant=estetika).exists():
            auto_analyze_toolkit_profile(estetika, use_llm=False)

        if not AdSpyItem.objects.filter(tenant=estetika).exists():
            ad1 = AdSpyItem.objects.create(
                tenant=estetika,
                platform='META',
                country='Indonesia',
                niche='Beauty & Clinic',
                ad_format='VIDEO',
                status='ACTIVE',
                is_trending=True,
                period_bucket='7D',
                advertiser_name='GlowDerma Jakarta',
                brand_domain='glowderma.id',
                ad_title='Skincare Brightening & Pico Laser 1x Sesi Terlihat Hasilnya',
                product_name='Bundling Pico Laser + Skin Booster',
                landing_page_url='https://glowderma.id/pico-laser',
                active_days=24,
                creative_variations=6,
                cta_count=3,
                engagement_score=88.0,
                is_saved_collection=True,
            )
            auto_analyze_ad_spy_item(ad1, estetika, use_llm=False)

            ad2 = AdSpyItem.objects.create(
                tenant=estetika,
                platform='TIKTOK',
                country='Indonesia',
                niche='Health',
                ad_format='VIDEO',
                status='ACTIVE',
                is_trending=True,
                period_bucket='24H',
                advertiser_name='Aesthetic Lab Borneo',
                brand_domain='aestheticlab.co.id',
                ad_title='Stop Pakai Krim Abal-Abal! Cek Kondisi Kulit Gratis Dokter Sp.DVE',
                product_name='Konsultasi & Acne Peeling',
                landing_page_url='https://aestheticlab.co.id/acne',
                active_days=16,
                creative_variations=4,
                cta_count=2,
                engagement_score=82.0,
            )
            auto_analyze_ad_spy_item(ad2, estetika, use_llm=False)

        if not ToolkitContentPlan.objects.filter(tenant=estetika).exists():
            ToolkitContentPlan.objects.create(
                tenant=estetika,
                funnel_layer='AUTHORITY',
                topic='Mitos Pico Laser Bikin Kulit Tipis — Penjelasan dr. Hendra Sp.DVE',
                platform='IG + TikTok',
                format_type='Reels',
                status='POSTED',
                hook_text='Banyak yang takut laser bikin kulit tipis — ini fakta medisnya.',
                views=68000,
                likes=4100,
                comments=280,
                shares=490,
                saves=4200,
                learning_notes='Save rate >6% — replikasi pola debunk mitos medis.',
            )
            ToolkitContentPlan.objects.create(
                tenant=estetika,
                funnel_layer='ENGAGEMENT',
                topic='POV Pasien Pertama Kali Konsultasi Kulit Sensitif',
                platform='TikTok',
                format_type='Reels',
                status='POSTED',
                hook_text='POV: lo udah gonta-ganti skincare tapi flek masih bandel.',
                views=24000,
                likes=1200,
                comments=95,
                shares=110,
                saves=620,
                learning_notes='Engagement stabil; tingkatkan CTA ke booking WA.',
            )
            recompute_tracker_verdicts(estetika)

