"""
Perintah `purge_demo_data` — menghapus bersih seluruh data demo PT MDT
(2 tenant dummy, 5 user demo, tiket, kuota, laporan, chat, knowledge base,
CS WA leads, konten toolkit, AdSpy, ContentItem, dsb.) bila data dummy
pernah masuk ke database produksi atau untuk reset environment.

Aman dijalankan berulang kali (idempotent). Menghentikan sebelum menghapus
jika tidak ada data demo yang terdeteksi. Tidak menyentuh data tenant
produksi lain (mis. STIKSAM) karena filter via `slug` & `username`.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from django.contrib.auth.models import User

from portal.models import AuditLeadRequest, Tenant
from portal.seed_data import DEMO_TENANT_SLUGS, DEMO_USERNAMES


class Command(BaseCommand):
    help = (
        'Hapus seluruh data demo PT MDT (tenant dummy, user demo, tiket, kuota, chat, '
        'knowledge base, konten, dsb.). Idempotent & aman dijalankan di production.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            '--yes', action='store_true',
            help='Lanjutkan tanpa konfirmasi (untuk script/CI).',
        )

    def handle(self, *args, **options):
        demo_tenant_qs = Tenant.objects.filter(slug__in=DEMO_TENANT_SLUGS)
        demo_user_qs = User.objects.filter(username__in=DEMO_USERNAMES)

        demo_user_count = demo_user_qs.count()
        demo_tenant_count = demo_tenant_qs.count()

        if demo_user_count == 0 and demo_tenant_count == 0:
            self.stdout.write(self.style.WARNING(
                'Tidak ada data demo untuk dihapus (tenant & user demo tidak ditemukan). '
                'Perintah selesai tanpa tindakan.'
            ))
            return

        if not options.get('yes'):
            confirm = input(
                f'Hapus {demo_user_count} user demo & {demo_tenant_count} tenant demo '
                f'+ seluruh data turunannya (tiket, kuota, chat, konten)? [y/N] '
            ).strip().lower()
            if confirm not in ('y', 'yes'):
                self.stdout.write(self.style.WARNING('Dibatalkan. Tidak ada data yang dihapus.'))
                return

        # Kumpulkan nama bisnis demo & audit lead terkait SEBELUM tenant dihapus.
        demo_business = list(demo_tenant_qs.values_list('company_name', flat=True))

        with transaction.atomic():
            # 1. User demo (cascade ke profile, tiket created_by, verifikasi closing, dsb.)
            users, _ = User.objects.filter(username__in=DEMO_USERNAMES).delete()
            self.stdout.write(f'  - Menghapus {users} user demo (dr_hendra, drg_maya, fitri_spoc, creative_lead, tech_lead).')

            # 2. Tenant dummy (cascade ke quota, report, ticket, chat, knowledge, konten, adspy, toolkit, feed studio, wa leads, dsb.)
            deleted_counts, _ = demo_tenant_qs.delete()
            self.stdout.write(
                f'  - Menghapus {demo_tenant_count} tenant demo (klinik-estetika-borneo, borneo-dental-multi-branch) '
                f'dan {deleted_counts} baris turunannya.'
            )

            # 3. Bersih audit lead yang mengacu ke demo (tanpa FK, hanya filter business_name)
            leads_removed, _ = AuditLeadRequest.objects.filter(
                business_name__in=demo_business
            ).delete()
            self.stdout.write(f'  - Menghapus {leads_removed} audit lead demo.')

        self.stdout.write(self.style.SUCCESS('Purge demo data selesai. Data produksi (mis. STIKSAM) tidak tersentuh.'))
