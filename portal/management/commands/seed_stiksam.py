"""
Seeder tenant PRODUKSI resmi pertama PT MDT: STIKSAM
(Sekolah Tinggi Ilmu Kesehatan Samarinda) — Paid Pilot 14 Hari PMB 2026/2027.

Idempotent (get_or_create / update_or_create): aman dijalankan berulang kali
tanpa membuat data ganda. Password akun diambil dari environment variable:
  - STIKSAM_OWNER_PASSWORD  (role OWNER, username `pmb_stiksam`)
  - MDT_SPOC_PASSWORD       (role SPOC_ADMIN, `fauzan_mdt` & `fitri_spoc_prod`)

Wajib dijalankan di environment dengan DJANGO_DEBUG=False (production).
Di DEBUG=True ditolak agar data produksi tidak tercampur tenant demo.
"""
import os
from pathlib import Path

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from portal.models import (
    KnowledgeBaseEmbedding,
    OmnichannelCSConfig,
    Tenant,
    UsageQuota,
    UserProfile,
    WhatsAppLead,
)
from portal.seed_data_packages import seed_subscription_packages

TENANT_SLUG = 'stiksam'
TENANT_NAME = 'STIKSAM - Sekolah Tinggi Ilmu Kesehatan Samarinda'

ASAL_WILAYAH_CHOICES = [
    'BONTANG', 'SANGATTA_KUTIM', 'MAHULU', 'KUTAI_BARAT', 'TENGGARONG_KUKAR',
    'KOTIM', 'SAMARINDA', 'KALTARA', 'LAINNYA',
]

# Knowledge Base RAG resmi STIKSAM (dokumen/chunk)
STIKSAM_KNOWLEDGE_BASE = [
    # 1. Program Studi & Gratispol per semester
    {
        'category': 'Program Studi & Gratispol Kaltim 2026',
        'question_pattern': 'Berapa Gratispol untuk D3 Farmasi?',
        'approved_answer': (
            'D3 Farmasi (A.Md.Farm.) — Akreditasi Unggul, 6–10 semester (110 SKS). '
            'Gratispol Kaltim: Rp 7.500.000 per semester. Usia maksimal 25 tahun. '
            'Hanya berlaku untuk Kelas Reguler.'
        ),
    },
    {
        'category': 'Program Studi & Gratispol Kaltim 2026',
        'question_pattern': 'Berapa Gratispol untuk S1 Farmasi?',
        'approved_answer': (
            'S1 Farmasi (S.Farm.) — Akreditasi Baik Sekali, 8–14 semester '
            '(136 SKS wajib + 11 SKS pilihan), jalur Reguler/PMDP/RPL. '
            'Gratispol Kaltim: Rp 7.500.000 per semester. Usia maksimal 25 tahun.'
        ),
    },
    {
        'category': 'Program Studi & Gratispol Kaltim 2026',
        'question_pattern': 'Berapa Gratispol untuk S1 Gizi?',
        'approved_answer': (
            'S1 Gizi (S.Gz.) — Akreditasi Unggul, 8–14 semester (136 SKS wajib + 11 SKS pilihan). '
            'Gratispol Kaltim: Rp 5.500.000 per semester. Usia maksimal 25 tahun.'
        ),
    },
    {
        'category': 'Program Studi & Gratispol Kaltim 2026',
        'question_pattern': 'Berapa Gratispol untuk Pendidikan Profesi Apoteker (PSPPA)?',
        'approved_answer': (
            'Pendidikan Profesi Apoteker / PSPPA (apt.) — Akreditasi Pertama, 2–4 semester '
            '(minimal 36 SKS). Gratispol Kaltim: Rp 9.000.000 per semester. '
            'Usia maksimal 35 tahun.'
        ),
    },
    # 2. Pagar hukum / guardrail Gratispol & Kaltara
    {
        'category': 'Pagar Hukum Gratispol & Ekspansi Kaltara',
        'question_pattern': 'Apa syarat Gratispol Kaltim?',
        'approved_answer': (
            'Gratispol Kaltim WAJIB: KTP & KK Kaltim minimal 3 tahun, sesuai batas usia, '
            'dan HANYA berlaku untuk Kelas Reguler. TIDAK berlaku untuk Kelas Karyawan, '
            'Malam, Eksekutif, atau RPL non-reguler.'
        ),
    },
    {
        'category': 'Pagar Hukum Gratispol & Ekspansi Kaltara',
        'question_pattern': 'Saya dari Kalimantan Utara, apakah bisa dapat Gratispol Kaltim atau Beasiswa Kaltara Unggul?',
        'approved_answer': (
            'Khusus pendaftar asal Kalimantan Utara (Kaltara): DILARANG menjanjikan Gratispol Kaltim '
            'maupun Beasiswa Kaltara Unggul 2026 (terbatas 6 kampus mitra). Arahkan ke '
            'KIP Prestasi STIKSAM, beasiswa kabupaten terkait, atau jalur reguler/promo Gelombang I. '
            'Jika ragu, eskalasi ke Admin PMB (Human Handoff).'
        ),
    },
    {
        'category': 'Pagar Hukum Gratispol & Ekspansi Kaltara',
        'question_pattern': 'Berapa UKT/DPP atau konversi SKS RPL saya?',
        'approved_answer': (
            'DILARANG mengarang nominal UKT/DPP atau konversi SKS RPL. '
            'Pertanyaan ini wajib dieskalasi ke Admin PMB (Human Handoff / PERLU_DI_UP).'
        ),
    },
    # 3. Pendaftaran & Ujian Masuk
    {
        'category': 'Pendaftaran & Ujian Masuk 2026/2027',
        'question_pattern': 'Bagaimana cara mendaftar dan berapa biaya pendaftarannya?',
        'approved_answer': (
            'Pendaftaran via portal resmi https://pmb.stiksam.ac.id/ (Kode Referensi: MDT-2026). '
            'Biaya pendaftaran Rp 250.000, dibayar 100% langsung ke Rekening Resmi STIKSAM: '
            'Bank Mandiri 148-00-1874414-7 atau BSI 927 032 01 95.'
        ),
    },
    {
        'category': 'Pendaftaran & Ujian Masuk 2026/2027',
        'question_pattern': 'Kapan jadwal ujian masuk?',
        'approved_answer': (
            'Jadwal Ujian Masuk rutin setiap hari Selasa pukul 09.00–12.00 WITA. '
            'Promo Gelombang I: diskon DPP hingga 70% jalur PMDP & cashback Rp 100.000 '
            'biaya pendaftaran (S&K berlaku).'
        ),
    },
    {
        'category': 'Pendaftaran & Ujian Masuk 2026/2027',
        'question_pattern': 'Apa alur daftar ulang setelah lulus ujian?',
        'approved_answer': (
            'Setelah lulus ujian, pendampingan kelengkapan berkas ±1 minggu, '
            'termasuk surat keterangan kesehatan, hingga proses daftar ulang selesai.'
        ),
    },
    # 4. Lima Pilar Bukti Keunggulan
    {
        'category': 'Bukti Keunggulan STIKSAM',
        'question_pattern': 'Apa bukti keunggulan dan fasilitas STIKSAM?',
        'approved_answer': (
            '78,1% mahasiswa aktif (653 dari 836) terbantu Beasiswa Gratispol (+7 jalur beasiswa). '
            '61% lulusan langsung bekerja dalam 1 bulan (D3 Farmasi 71%), 97% terserap kerja <=3 bulan. '
            '84% alumni dilibatkan riset dosen; 91% menilai magang wajib bermanfaat besar. '
            'Fasilitas: Apotek Pendidikan Pharmacare, 4 klaster laboratorium, ruang kuliah ber-AC, '
            'perpustakaan modern, 74 mitra praktik (RSUD AWS, Kanujoso, Siloam, Kimia Farma, Guardian). '
            'Eksposur global: Share Learning & Study Tour ke Malaysia–Singapura (MSU & UCSI).'
        ),
    },
]


class Command(BaseCommand):
    help = (
        'Seed tenant PRODUKSI STIKSAM (Sekolah Tinggi Ilmu Kesehatan Samarinda) — '
        'idempotent, aman dijalankan berulang. Wajib di production (DEBUG=False).'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--owner-password', default=None,
            help='Password akun OWNER `pmb_stiksam` (default: env STIKSAM_OWNER_PASSWORD).',
        )
        parser.add_argument(
            '--spoc-password', default=None,
            help='Password akun SPOC_ADMIN MDT (default: env MDT_SPOC_PASSWORD).',
        )

    def handle(self, *args, **options):
        # Production-only guard
        from django.conf import settings
        from portal.seed_data import is_demo_mode

        if is_demo_mode():
            raise CommandError(
                'seed_stiksam ditolak: perintah ini khusus PRODUCTION (DEBUG=False / IS_DEMO_MODE=False). '
                f'Saat ini DJANGO_DEBUG={settings.DEBUG}, IS_DEMO_MODE={getattr(settings, "IS_DEMO_MODE", settings.DEBUG)}.'
            )

        owner_password = options.get('owner_password') or os.environ.get('STIKSAM_OWNER_PASSWORD')
        spoc_password = options.get('spoc_password') or os.environ.get('MDT_SPOC_PASSWORD')

        if not owner_password or len(owner_password) < 8:
            raise CommandError(
                'Password OWNER `pmb_stiksam` wajib diisi via env STIKSAM_OWNER_PASSWORD '
                '(minimal 8 karakter) atau --owner-password. Jangan gunakan password lemah/demo.'
            )
        if not spoc_password or len(spoc_password) < 8:
            raise CommandError(
                'Password SPOC MDT wajib diisi via env MDT_SPOC_PASSWORD '
                '(minimal 8 karakter) atau --spoc-password.'
            )

        with transaction.atomic():
            # 1. Paket (idempotent) — STIKSAM pakai paid pilot
            packages = seed_subscription_packages()
            pilot_pkg = packages['PILOT']

            # 2. Tenant STIKSAM (get_or_create: jangan timpa data yang sudah diedit di produksi)
            tenant, created = Tenant.objects.get_or_create(
                slug=TENANT_SLUG,
                defaults={
                    'company_name': TENANT_NAME,
                    'industry_type': 'Perguruan Tinggi Kesehatan (Akademik)',
                    'nib_or_reg_number': 'Yayasan KAGAMA Kaltim',
                    'whatsapp_business_number': '+6285651245677',
                    'package': pilot_pkg,
                    'spoc_name': 'Fauzan MDT',
                    'spoc_role': 'SPOC Admin & Operations PT MDT',
                    'batch_calendar_status': 'PENDING',
                    'batch_calendar_month': 'Desember 2026',
                    'evolution_stage': 5,
                    'business_description': (
                        'STIKSAM (Sekolah Tinggi Ilmu Kesehatan Samarinda) diselenggarakan oleh '
                        'Yayasan KAGAMA Kaltim (Keluarga Alumni Gadjah Mada Kalimantan Timur). '
                        'Beralamat di Jl. A.W. Sjahranie No. 226, Air Putih, Kota Samarinda, Kalimantan Timur. '
                        'Tahun berdiri 2001 (cikal bakal Akademi Farmasi Samarinda 1982; perubahan bentuk '
                        'STIKSAM 31 Desember 2018). Akreditasi Institusi: Baik Sekali (BAN-PT). '
                        'Program studi: D3 Farmasi, S1 Farmasi, S1 Gizi, dan Pendidikan Profesi Apoteker (PSPPA).'
                    ),
                    'target_audience': (
                        'Lulusan SMA/SMK dan segmen Gap-Year (termasuk spillover penolakan SNBT). '
                        'Wilayah prioritas: Bontang, Sangatta (Kutai Timur), Mahakam Ulu (Mahulu), '
                        'Kutai Barat, Tenggarong (Kutai Kartanegara), Kotim, Samarinda (selektif), '
                        'dan ekspansi Kalimantan Utara (Kaltara).'
                    ),
                    'brand_voice': (
                        'Informatif, solutif, empatik (khususnya ke segmen gap-year), persuasif namun '
                        'tidak memaksa, singkat dalam berbicara, kuat dalam data, dan patuh aturan hukum.'
                    ),
                    'marketing_strategy': (
                        'Positioning: "Bukan sekadar tempat mendapatkan gelar S.Farm., S.Gz., atau apt. — '
                        'STIKSAM menawarkan pengalaman pendidikan dan peta jalan pengembangan kompetensi '
                        'menuju dunia kerja." Fokus PMB 2026/2027 via portal pmb.stiksam.ac.id (Kode MDT-2026).'
                    ),
                    'content_guidelines': (
                        'Patuhi guardrail: jangan menjanjikan Gratispol Kaltim kepada pendaftar Kaltara; '
                        'jangan mengarang nominal UKT/DPP atau konversi SKS RPL (wajib eskalasi ke Admin PMB). '
                        'Gunakan data 5 pilar bukti keunggulan sebagai materi edukasi.'
                    ),
                    'visual_identity_notes': (
                        'Palet: Primary #154C9B (STIKSAM Royal Blue), Secondary/Dark #0B1F3A (Deep Navy), '
                        'Background #FFFFFF (Clean White) & #F4F7FB (Soft Clinical Neutral), '
                        'Accent #FACC15 (Warm Yellow).'
                    ),
                    'is_onboarding_completed': True,
                    'is_active': True,
                },
            )
            self.stdout.write(self.style.SUCCESS(
                f'[{"dibuat" if created else "sudah ada, tidak ditimpa"}] Tenant: {tenant.company_name}'
            ))

            # 3. Kuota Pilot 14 Hari (satu current quota, update_or_create)
            UsageQuota.objects.update_or_create(
                tenant=tenant,
                is_current=True,
                defaults={
                    'period_month': 'Desember 2026',
                    'poster_total': 2,
                    'poster_used': 0,
                    'video_total': 2,
                    'video_used': 0,
                    'automation_total': 1,
                    'automation_used': 0,
                    'wa_response_avg_minutes': 2.0,
                    'wa_uptime_percent': 99.9,
                    'wa_monthly_chats_handled': 0,
                    'wa_ai_resolved_percent': 0.0,
                    'max_revisions_per_item': 2,
                    'total_minor_revisions_used': 0,
                    'change_order_count': 0,
                },
            )
            self.stdout.write('  - Kuota Paid Pilot 14 Hari (2 video reels, 2 poster, 1 website PMB).')

            # 4. Akun OWNER (pmb_stiksam)
            owner_username = 'pmb_stiksam'
            owner_email = os.environ.get('STIKSAM_OWNER_EMAIL', 'pmb@stiksam.ac.id')
            owner_user, _ = User.objects.get_or_create(
                username=owner_username,
                defaults={'email': owner_email, 'first_name': 'Admin', 'last_name': 'PMB STIKSAM'},
            )
            owner_user.email = owner_email
            owner_user.is_staff = False
            owner_user.set_password(owner_password)
            owner_user.save()
            UserProfile.objects.update_or_create(
                user=owner_user,
                defaults={
                    'tenant': tenant,
                    'role': 'OWNER',
                    'job_title': 'Admin PMB STIKSAM',
                    'phone_whatsapp': '+6285651245677',
                },
            )
            self.stdout.write(f'  - Akun OWNER `{owner_username}` terikat tenant {TENANT_SLUG}.')

            # 5. Akun SPOC_ADMIN MDT (fauzan_mdt & fitri_spoc_prod)
            for spoc_username, full_name in [
                ('fauzan_mdt', 'Fauzan MDT'),
                ('fitri_spoc_prod', 'Fitri Nur Andriyani'),
            ]:
                spoc_user, _ = User.objects.get_or_create(
                    username=spoc_username,
                    defaults={'email': f'{spoc_username}@mustdhiya.com'},
                )
                spoc_user.first_name = full_name
                spoc_user.is_staff = True
                spoc_user.set_password(spoc_password)
                spoc_user.save()
                UserProfile.objects.update_or_create(
                    user=spoc_user,
                    defaults={
                        'tenant': None,
                        'role': 'SPOC_ADMIN',
                        'job_title': 'Admin SPOC & Operasional PT MDT',
                        'phone_whatsapp': '+6281549511628',
                    },
                )
                self.stdout.write(f'  - Akun SPOC_ADMIN `{spoc_username}` (lintas tenant).')

            # 6. Konfigurasi Omnichannel CS WA Dual-WA + Web Widget
            cs_defaults = {
                'is_enabled': True,
                'auto_reply_mode': 'HYBRID_DRAFT',
                'use_business_dna': True,
                'confidence_threshold': 0.85,
                'sla_target_minutes': 2.0,
                'follow_up_keywords': 'harga,ukt,dpp,gratispol,beasiswa,rpl,daftar,biaya,kaltara',
                'escalation_target': 'Admin PMB STIKSAM (+6285651245677)',
                'fallback_message': (
                    'Terima kasih sudah menghubungi STIKSAM. Pertanyaan Anda kami teruskan ke '
                    'Admin PMB agar dijawab lebih tepat.'
                ),
            }
            prompt_file = Path(__file__).resolve().parents[2] / 'prompts' / 'stiksam_system_prompt.md'
            stiksam_prompt = (
                prompt_file.read_text(encoding='utf-8').strip()
                if prompt_file.exists()
                else (
                    'Anda adalah CS AI PMB STIKSAM 2026/2027. Informatif, solutif, empatik '
                    'khususnya ke segmen gap-year. Patuhi guardrail Gratispol (hanya Kaltim, '
                    'KTP & KK min 3 tahun, batas usia, hanya Kelas Reguler) dan DILARANG '
                    'mengarang UKT/DPP/RPL — eskalasi ke Admin PMB.'
                )
            )
            whatsapp_cfg, _ = OmnichannelCSConfig.objects.update_or_create(
                tenant=tenant,
                channel='WHATSAPP',
                defaults={
                    **cs_defaults,
                    'channel_identifier': 'Dual-WA: Admin MDT + Kampus +6285651245677',
                    'ai_persona_prompt': stiksam_prompt,
                    'greeting_message': (
                        'Halo, Kak! Selamat datang di PMB STIKSAM. '
                        'Kakak lulusan tahun berapa dan tertarik dengan program studi apa?'
                    ),
                },
            )
            self.stdout.write(
                f'  - Omnichannel WHATSAPP aktif (confidence_threshold={whatsapp_cfg.confidence_threshold}).'
            )

            OmnichannelCSConfig.objects.update_or_create(
                tenant=tenant,
                channel='WEB_WIDGET',
                defaults={
                    **cs_defaults,
                    'channel_identifier': 'Widget PMB — pmb.stiksam.ac.id',
                    'ai_persona_prompt': whatsapp_cfg.ai_persona_prompt,
                    'greeting_message': whatsapp_cfg.greeting_message,
                },
            )
            self.stdout.write('  - Omnichannel WEB_WIDGET aktif.')

            # 7. Knowledge Base RAG
            kb_created = 0
            for chunk in STIKSAM_KNOWLEDGE_BASE:
                _, was_created = KnowledgeBaseEmbedding.objects.update_or_create(
                    tenant=tenant,
                    question_pattern=chunk['question_pattern'],
                    defaults={
                        'category': chunk['category'],
                        'approved_answer': chunk['approved_answer'],
                        'is_synced_to_flowise': False,
                        'vector_preview': [],
                    },
                )
                kb_created += 1 if was_created else 0
            self.stdout.write(
                f'  - Knowledge Base RAG: {len(STIKSAM_KNOWLEDGE_BASE)} chunk '
                f'({kb_created} baru, sisanya diperbarui).'
            )

            # 8. Daftar opsi asal_wilayah disimpan sebagai metadata lead kanonik tenant
            canonical_lead, _ = WhatsAppLead.objects.update_or_create(
                tenant=tenant,
                phone_number='6285651245677',
                defaults={
                    'display_name': 'STIKSAM PMB Official (Data Kanonik)',
                    'source_channel': 'ORGANIC',
                    'funnel_status': 'MENJAWAB',
                    'handoff_status': 'AI_HANDLED',
                    'lead_metadata': {
                        'asal_wilayah_options': ASAL_WILAYAH_CHOICES,
                        'portal': 'https://pmb.stiksam.ac.id/',
                        'ref_code': 'MDT-2026',
                    },
                },
            )
            self.stdout.write(f'  - Data kanonik & opsi asal_wilayah ({len(ASAL_WILAYAH_CHOICES)} wilayah).')

        self.stdout.write(self.style.SUCCESS(
            f'Seed STIKSAM selesai & idempotent. Tenant slug=`{TENANT_SLUG}`, '
            f'akun OWNER=`pmb_stiksam`, SPOC=`fauzan_mdt`, `fitri_spoc_prod`.'
        ))
