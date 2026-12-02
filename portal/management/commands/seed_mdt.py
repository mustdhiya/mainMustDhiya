from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from portal.models import Tenant
from portal.seed_data import ensure_seed_data, is_demo_mode


class Command(BaseCommand):
    help = (
        'Seed data DEMO PT MDT (klinik dummy, dr_hendra, dsb.) — HANYA saat DEBUG=True. '
        'Di PRODUCTION (DEBUG=False) perintah ini DITOLAK agar data dummy tidak masuk ke database produksi.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--reset', action='store_true', help='Reset status tiket dan kuota demo ke nilai awal')

    def handle(self, *args, **options):
        if not is_demo_mode():
            raise CommandError(
                'seed_mdt ditolak: hanya dapat dijalankan saat DEBUG=True (development). '
                f'Saat ini DJANGO_DEBUG={settings.DEBUG}. '
                'Untuk tenant produksi, gunakan `python manage.py seed_stiksam`.'
            )
        if options.get('reset'):
            Tenant.objects.all().delete()
        ensure_seed_data()
        self.stdout.write(self.style.SUCCESS('Data awal demo PT MDT berhasil di-seed!'))
