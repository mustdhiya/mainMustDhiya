from django.core.management.base import BaseCommand
from portal.seed_data import ensure_seed_data


class Command(BaseCommand):
    help = 'Seed data awal PT Mustdhiya Teknologi Indonesia (MDT) DDaaS & Client Portal'

    def handle(self, *args, **options):
        ensure_seed_data()
        self.stdout.write(self.style.SUCCESS('Data awal PT MDT (Packages, Tenants, Quotas, Tickets, Reports) berhasil di-seed!'))
