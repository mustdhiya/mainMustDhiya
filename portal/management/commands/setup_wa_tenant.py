"""
Management Command: setup_wa_tenant <tenant_slug>

Otomatis memanggil API WAHA (`https://wa.mustdhiya.com/api/sessions/start`) untuk:
1. Membuat / memulai sesi WhatsApp `wa_session_name` untuk tenant terkait.
2. Mendaftarkan Production Webhook URL n8n (`https://n8n.mustdhiya.com/webhook/wa-<tenant.slug>`)
   pada event `message`.
3. Menampilkan instruksi singkat & link QR Code WAHA yang tinggal di-scan oleh PIC
   (mis. PIC PMB STIKSAM dari HP nomor 081549511628) melalui Linked Devices.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from django.core.management.base import BaseCommand, CommandError

from portal.models import Tenant, WhatsAppChannelConfig, normalize_wa_e164


DEFAULT_WAHA_API_URL = 'https://wa.mustdhiya.com'
DEFAULT_N8N_BASE_URL = 'https://n8n.mustdhiya.com'


def register_waha_session(
    waha_url: str,
    waha_api_key: str,
    session_name: str,
    webhook_url: str,
    timeout: int = 20,
) -> dict:
    """
    Memanggil WAHA API (`POST /api/sessions/start`) untuk memulai sesi dan mendaftarkan
    webhook n8n pada event `message`.
    """
    endpoint = f'{waha_url.rstrip("/")}/api/sessions/start'
    payload = {
        'name': session_name,
        'config': {
            'webhooks': [
                {
                    'url': webhook_url,
                    'events': ['message'],
                }
            ],
        },
    }
    raw_data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    }
    if waha_api_key:
        headers['X-Api-Key'] = waha_api_key

    req = urllib.request.Request(
        endpoint,
        data=raw_data,
        method='POST',
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode('utf-8', errors='replace')
            return json.loads(body) if body else {'status': resp.status, 'name': session_name}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode('utf-8', errors='replace')[:400]
        raise CommandError(
            f'WAHA API gagal memulai sesi `{session_name}` (HTTP {exc.code}): {err_body}'
        ) from exc
    except urllib.error.URLError as exc:
        raise CommandError(
            f'Gagal menghubungi WAHA API di {endpoint}: {exc.reason}'
        ) from exc


class Command(BaseCommand):
    help = (
        'Setup sesi WhatsApp WAHA & daftarkan webhook n8n (`message`) secara otomatis '
        'untuk tenant tertentu, lalu tampilkan link QR Code Linked Device.'
    )

    def add_arguments(self, parser):
        parser.add_argument(
            'tenant_slug',
            type=str,
            help='Slug tenant di database (contoh: stiksam).',
        )
        parser.add_argument(
            '--waha-url',
            default=None,
            help='Base URL WAHA API (default: env WAHA_API_URL atau https://wa.mustdhiya.com).',
        )
        parser.add_argument(
            '--waha-api-key',
            default=None,
            help='API Key WAHA (default: env WAHA_API_KEY).',
        )
        parser.add_argument(
            '--n8n-base-url',
            default=None,
            help='Base URL n8n (default: env N8N_BASE_URL atau https://n8n.mustdhiya.com).',
        )
        parser.add_argument(
            '--whatsapp-number',
            default=None,
            help='Opsional: simpan/perbarui nomor WA CS tenant (contoh: 081549511628).',
        )
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Tampilkan payload & URL yang akan dikirim tanpa memanggil API WAHA.',
        )

    def handle(self, *args, **options):
        slug = (options['tenant_slug'] or '').strip()
        tenant = Tenant.objects.filter(slug=slug, is_active=True).first()
        if tenant is None:
            raise CommandError(f'Tenant aktif dengan slug `{slug}` tidak ditemukan di database.')

        waha_url = (
            options.get('waha_url')
            or os.environ.get('WAHA_API_URL')
            or DEFAULT_WAHA_API_URL
        ).strip().rstrip('/')
        waha_api_key = (
            options.get('waha_api_key')
            or os.environ.get('WAHA_API_KEY')
            or ''
        ).strip()
        n8n_base_url = (
            options.get('n8n_base_url')
            or os.environ.get('N8N_BASE_URL')
            or os.environ.get('N8N_API_URL')
            or DEFAULT_N8N_BASE_URL
        ).strip().rstrip('/')

        wa_cfg, _ = WhatsAppChannelConfig.objects.get_or_create(
            tenant=tenant,
            defaults={
                'wa_gateway_provider': 'WAHA',
                'wa_session_name': tenant.slug,
                'is_ai_active': True,
            },
        )
        if options.get('whatsapp_number'):
            wa_cfg.whatsapp_number = normalize_wa_e164(options['whatsapp_number'])
        if not (wa_cfg.wa_session_name or '').strip():
            wa_cfg.wa_session_name = tenant.slug
        wa_cfg.save()

        session_name = wa_cfg.wa_session_name
        webhook_url = f'{n8n_base_url}/webhook/wa-{tenant.slug}'
        qr_image_url = f'{waha_url}/api/{session_name}/auth/qr?format=image'
        dashboard_url = f'{waha_url}/dashboard'
        wa_number_display = wa_cfg.whatsapp_number or '081549511628'

        self.stdout.write(f'Tenant          : {tenant.company_name} ({tenant.slug})')
        self.stdout.write(f'Sesi WAHA       : {session_name}')
        self.stdout.write(f'WAHA API        : {waha_url}/api/sessions/start')
        self.stdout.write(f'Webhook n8n     : {webhook_url} (event: message)')

        if options.get('dry_run'):
            self.stdout.write(self.style.WARNING('[DRY-RUN] Tidak memanggil WAHA API.'))
        else:
            if not waha_api_key:
                raise CommandError(
                    'WAHA_API_KEY belum diisi. Set env WAHA_API_KEY atau gunakan --waha-api-key.'
                )
            resp = register_waha_session(
                waha_url=waha_url,
                waha_api_key=waha_api_key,
                session_name=session_name,
                webhook_url=webhook_url,
            )
            status_label = resp.get('status') or 'STARTED'
            self.stdout.write(self.style.SUCCESS(
                f'Sesi WAHA `{session_name}` berhasil dibuat/dimulai (status: {status_label}) '
                f'dan webhook n8n terdaftar.'
            ))

        self.stdout.write('')
        self.stdout.write(self.style.SUCCESS('=== INSTRUKSI SCAN QR LINKED DEVICE ==='))
        self.stdout.write(f'1. Buka Dashboard WAHA : {dashboard_url}')
        self.stdout.write(f'   Atau link QR langsung: {qr_image_url}')
        self.stdout.write(
            f'2. Di HP PIC ({wa_number_display}), buka WhatsApp -> titik tiga -> '
            'Perangkat Tertaut (Linked Devices) -> Tautkan Perangkat.'
        )
        self.stdout.write('3. Scan QR Code pada sesi `' + session_name + '` — HP PIC tetap bisa dipakai normal.')
