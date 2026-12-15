"""
Unit tests untuk Paket 1, 2, dan 3:
- Paket 1: /healthz/, /robots.txt, /sitemap.xml, /kebijakan-privasi/, /syarat-ketentuan/,
  /login/ mode produksi (max-w-md), honeypot + notifikasi submit_audit_lead_view, zero emoji
- Paket 2: POST /api/v1/cs-wa/leads/<id>/send-reply/ (mock send_waha_text, HUMAN_AGENT log,
  auto pause AI, resolve handoff, dan isolasi RBAC lintas-tenant HTTP 403)
- Paket 3: Super Admin tambah Tenant+Owner, Billing & Cetak Invoice, dan Revoke/Aktifkan Token
  (RBAC HTTP 403 untuk OWNER & SPOC biasa)
"""

import json
import re
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import TestCase, override_settings

from portal.models import (
    ApiToken,
    AuditLeadRequest,
    Tenant,
    TenantBillingRecord,
    UsageQuota,
    UserProfile,
    WhatsAppChannelConfig,
    WhatsAppLead,
    WhatsAppMessageLog,
)
from portal.seed_data_packages import seed_subscription_packages

EMOJI_RE = re.compile(
    '[\U0001F300-\U0001FAFF\U00002702-\U000027B0\U000024C2-\U0001F251]+',
    flags=re.UNICODE,
)


def _setup_users_and_tenants():
    packages = seed_subscription_packages()
    tenant_a, _ = Tenant.objects.get_or_create(
        slug='klinik-upg-a',
        defaults={'company_name': 'Klinik Upgrade A', 'package': packages['PILOT']},
    )
    tenant_b, _ = Tenant.objects.get_or_create(
        slug='klinik-upg-b',
        defaults={'company_name': 'Klinik Upgrade B', 'package': packages['STARTER']},
    )
    sa, _ = User.objects.get_or_create(username='upg_superadmin', defaults={'email': 'sa_upg@mdt.id'})
    sa.is_superuser = True
    sa.is_staff = True
    sa.save()
    UserProfile.objects.update_or_create(user=sa, defaults={'role': 'SUPER_ADMIN', 'tenant': None})

    spoc_plain, _ = User.objects.get_or_create(username='upg_spoc_plain', defaults={'email': 'spoc_upg@mdt.id'})
    spoc_plain.is_staff = True
    spoc_plain.is_superuser = False
    spoc_plain.save()
    UserProfile.objects.update_or_create(user=spoc_plain, defaults={'role': 'SPOC_ADMIN', 'tenant': tenant_a})

    owner_a, _ = User.objects.get_or_create(username='upg_owner_a', defaults={'email': 'own_a@mdt.id'})
    UserProfile.objects.update_or_create(user=owner_a, defaults={'role': 'OWNER', 'tenant': tenant_a})

    owner_b, _ = User.objects.get_or_create(username='upg_owner_b', defaults={'email': 'own_b@mdt.id'})
    UserProfile.objects.update_or_create(user=owner_b, defaults={'role': 'OWNER', 'tenant': tenant_b})

    return tenant_a, tenant_b, sa, spoc_plain, owner_a, owner_b


class Paket1FoundationTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_healthz_robots_sitemap_and_legal_pages(self):
        resp_h = self.client.get('/healthz/')
        self.assertEqual(resp_h.status_code, 200)
        self.assertTrue(resp_h.json().get('ok'))

        resp_r = self.client.get('/robots.txt')
        self.assertEqual(resp_r.status_code, 200)
        self.assertIn('Sitemap:', resp_r.content.decode('utf-8'))

        resp_s = self.client.get('/sitemap.xml')
        self.assertEqual(resp_s.status_code, 200)
        self.assertIn('/kebijakan-privasi/', resp_s.content.decode('utf-8'))

        for path, title_marker in (
            ('/kebijakan-privasi/', 'Kebijakan Privasi'),
            ('/syarat-ketentuan/', 'Syarat &amp; Ketentuan Layanan'),
        ):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)
            html = resp.content.decode('utf-8')
            self.assertIn(title_marker, html)
            self.assertIsNone(EMOJI_RE.search(html))

    @override_settings(IS_DEMO_MODE=False)
    def test_login_centered_max_w_md_in_production_mode(self):
        resp = self.client.get('/login/')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertIn('max-w-md', html)
        self.assertIn('Hubungi SPOC PT MDT', html)
        self.assertIsNone(EMOJI_RE.search(html))

    def test_lead_honeypot_blocks_bot_and_notifier_runs_for_human(self):
        # Bot fills honeypot field -> ignored, 0 AuditLeadRequest created
        resp_bot = self.client.post(
            '/lead/submit/',
            {
                'company_website': 'https://spam-bot.invalid',
                'owner_name': 'Spam Bot',
                'business_name': 'Spam Biz',
                'whatsapp_number': '0811111111',
            },
        )
        self.assertEqual(resp_bot.status_code, 302)
        self.assertEqual(AuditLeadRequest.objects.filter(owner_name='Spam Bot').count(), 0)

        # Genuine human lead triggers notifier and saves DB record
        with patch('portal.views.notify_new_audit_lead') as mock_notify:
            resp_ok = self.client.post(
                '/lead/submit/',
                {
                    'request_type': 'FREE_AUDIT',
                    'owner_name': 'dr. Budi Santoso',
                    'business_name': 'Klinik Sehat Kaltim',
                    'whatsapp_number': '081234567890',
                    'selected_package_code': 'PILOT',
                },
            )
        self.assertEqual(resp_ok.status_code, 302)
        self.assertEqual(AuditLeadRequest.objects.filter(business_name='Klinik Sehat Kaltim').count(), 1)
        mock_notify.assert_called_once()


class Paket2CsWaDirectReplyTests(TestCase):
    def setUp(self):
        self.tenant_a, self.tenant_b, self.sa, self.spoc, self.owner_a, self.owner_b = _setup_users_and_tenants()
        WhatsAppChannelConfig.objects.get_or_create(
            tenant=self.tenant_a,
            defaults={'whatsapp_number': '6281549511628', 'wa_session_name': 'stiksam'},
        )
        self.lead_a = WhatsAppLead.objects.create(
            tenant=self.tenant_a,
            phone_number='6281200001111',
            display_name='Calon Klien A',
            handoff_status='PERLU_DI_UP',
            is_ai_paused=False,
        )

    def test_owner_a_can_send_manual_reply_and_cross_tenant_owner_b_blocked_403(self):
        # Cross-tenant OWNER B must get 403
        self.client.force_login(self.owner_b)
        resp_forbidden = self.client.post(
            f'/api/v1/cs-wa/leads/{self.lead_a.id}/send-reply/',
            data=json.dumps({'message': 'Harus ditolak'}),
            content_type='application/json',
        )
        self.assertEqual(resp_forbidden.status_code, 403)

        # Same-tenant OWNER A succeeds with mocked send_waha_text
        self.client.force_login(self.owner_a)
        with patch('portal.cs_wa_views.send_waha_text', return_value={'id': 'msg_1'}) as mock_send:
            resp_ok = self.client.post(
                f'/api/v1/cs-wa/leads/{self.lead_a.id}/send-reply/',
                data=json.dumps({
                    'message': 'Halo Kak, ini Admin asli STIKSAM siap membantu.',
                    'auto_pause_ai': True,
                    'resolve_handoff': True,
                }),
                content_type='application/json',
            )
        self.assertEqual(resp_ok.status_code, 200)
        body = resp_ok.json()
        self.assertTrue(body['ok'])
        self.assertTrue(body['is_ai_paused'])
        self.assertEqual(body['handoff_status'], 'RESOLVED')
        mock_send.assert_called_once()

        self.lead_a.refresh_from_db()
        self.assertTrue(self.lead_a.is_ai_paused)
        self.assertEqual(self.lead_a.handoff_status, 'RESOLVED')
        self.assertEqual(
            WhatsAppMessageLog.objects.filter(lead=self.lead_a, sender='HUMAN_AGENT').count(),
            1,
        )


class Paket3SuperAdminBillingTests(TestCase):
    def setUp(self):
        self.tenant_a, self.tenant_b, self.sa, self.spoc, self.owner_a, self.owner_b = _setup_users_and_tenants()

    def test_create_tenant_with_owner_rbac_and_persistence(self):
        # OWNER & plain SPOC cannot create tenant (403)
        for user in (self.owner_a, self.spoc):
            self.client.force_login(user)
            resp = self.client.post('/dashboard/super-admin/tenants/create/', {'company_name': 'Blocked'})
            self.assertEqual(resp.status_code, 403)

        # SUPER_ADMIN succeeds
        self.client.force_login(self.sa)
        resp_ok = self.client.post(
            '/dashboard/super-admin/tenants/create/',
            {
                'company_name': 'Apotek Mahakam Prima',
                'industry_type': 'Farmasi & Kesehatan',
                'whatsapp_business_number': '081234500999',
                'package_code': 'STARTER',
                'owner_username': 'owner_mahakam',
                'owner_full_name': 'Apt. Rina Wijaya',
                'owner_email': 'rina@mahakam.id',
                'owner_password': 'Mahakam-Strong-2026',
            },
        )
        self.assertEqual(resp_ok.status_code, 302)
        new_tenant = Tenant.objects.get(slug='apotek-mahakam-prima')
        self.assertEqual(new_tenant.package.code, 'STARTER')
        self.assertTrue(UsageQuota.objects.filter(tenant=new_tenant, is_current=True).exists())
        self.assertTrue(WhatsAppChannelConfig.objects.filter(tenant=new_tenant).exists())
        new_user = User.objects.get(username='owner_mahakam')
        self.assertEqual(new_user.profile.role, 'OWNER')
        self.assertEqual(new_user.profile.tenant, new_tenant)

    def test_billing_save_invoice_print_and_token_revoke(self):
        self.client.force_login(self.sa)
        resp_bill = self.client.post(
            '/dashboard/super-admin/billing/save/',
            {
                'tenant_id': str(self.tenant_a.id),
                'billing_period': 'Desember 2026',
                'monthly_revenue': '5500000',
                'setup_fee_paid': '3500000',
                'notes': 'Lunas via BCA',
            },
        )
        self.assertEqual(resp_bill.status_code, 302)
        rec = TenantBillingRecord.objects.get(tenant=self.tenant_a, billing_period='Desember 2026')
        self.assertEqual(rec.monthly_revenue, 5500000)

        resp_inv = self.client.get(f'/dashboard/super-admin/billing/{rec.id}/invoice/')
        self.assertEqual(resp_inv.status_code, 200)
        inv_html = resp_inv.content.decode('utf-8')
        self.assertIn('OFFICIAL INVOICE', inv_html)
        self.assertIn('5.500.000', inv_html)
        self.assertIsNone(EMOJI_RE.search(inv_html))

        # OWNER cannot open invoice (403)
        self.client.force_login(self.owner_a)
        self.assertEqual(self.client.get(f'/dashboard/super-admin/billing/{rec.id}/invoice/').status_code, 403)

        # Toggle / Revoke API Token
        self.client.force_login(self.sa)
        tok = ApiToken.objects.create(user=self.owner_a, tenant=self.tenant_a, label='Test Token', is_active=True)
        resp_rev = self.client.post(f'/dashboard/super-admin/tokens/{tok.id}/toggle/')
        self.assertEqual(resp_rev.status_code, 302)
        tok.refresh_from_db()
        self.assertFalse(tok.is_active)

        # Activate back
        self.client.post(f'/dashboard/super-admin/tokens/{tok.id}/toggle/')
        tok.refresh_from_db()
        self.assertTrue(tok.is_active)
