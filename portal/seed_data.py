from datetime import date, timedelta
from django.contrib.auth.models import User
from django.db import transaction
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
)


def ensure_seed_data():
    """
    Memastikan database memiliki data awal lengkap PT Mustdhiya Teknologi Indonesia (MDT)
    jika belum ada SubscriptionPackage. Aman dipanggil berulang kali (idempotent).
    """
    if SubscriptionPackage.objects.exists() and Tenant.objects.exists():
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

        # Tiket untuk Tenant ke-2 (Borneo Dental)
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
