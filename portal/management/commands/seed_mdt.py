from django.core.management.base import BaseCommand
from portal.models import Tenant
from portal.seed_data import ensure_seed_data


class Command(BaseCommand):
    help = 'Seed atau reset data awal PT Mustdhiya Teknologi Indonesia (MDT) DDaaS & Client Portal'

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true', help='Reset status tiket dan kuota demo ke nilai awal')

    def handle(self, *args, **options):
        if options.get('reset'):
            Tenant.objects.all().delete()
        ensure_seed_data()
        self.stdout.write(self.style.SUCCESS('Data awal PT MDT (Packages, Tenants, Quotas, Tickets, Reports) berhasil di-seed!'))
