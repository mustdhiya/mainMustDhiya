"""
Test panel konfigurasi gateway WA & AI CS per-tenant:
- Normalisasi nomor WA (08xxx -> 628xxx, 8xxx -> 628xxx)
- Auto-generate wa_session_name dari slug
- Widget wa_link siap pakai
- RBAC: OWNER tenant terkait bisa update, OWNER tenant lain 403, OWNER tanpa tenant 403
- RBAC: SPOC_ADMIN lintas tenant bisa update
- Test simulasi webhook: lead baru masuk ke DB, kartu funnel ter-update
"""
from django.contrib.auth.models import User
from django.test import TestCase

from portal.models import (
    OmnichannelCSConfig,
    SubscriptionPackage,
    Tenant,
    UsageQuota,
    UserProfile,
    WhatsAppChannelConfig,
    WhatsAppLead,
    normalize_wa_e164,
)
from portal.seed_data import ensure_seed_data


def _make_tenant_with_owner(slug='klinik-uji', owner='owner_uji', spoc='spoc_admin_uji'):
    ensure_seed_data()  # pastikan 4 SubscriptionPackage resmi sudah ada
    pkg = next((p for p in SubscriptionPackage.objects.all() if p.code == 'PILOT'), None)
    tenant, _ = Tenant.objects.get_or_create(
        slug=slug,
        defaults={
            'company_name': f'Klinik Uji {slug}',
            'package': pkg,
            'spoc_name': 'SPOC Uji',
        },
    )
    UsageQuota.objects.get_or_create(tenant=tenant, is_current=True, defaults={'period_month': 'December 2026'})
    owner, _ = User.objects.get_or_create(username=owner, defaults={'email': f'{owner}@uji.id'})
    UserProfile.objects.update_or_create(
        user=owner,
        defaults={'role': 'OWNER', 'tenant': tenant},
    )
    spoc, _ = User.objects.get_or_create(username=spoc, defaults={'email': f'{spoc}@mdt.id'})
    UserProfile.objects.update_or_create(user=spoc, defaults={'role': 'SPOC_ADMIN', 'tenant': None})
    return tenant, owner, spoc


class WaNumberNormalizationTests(TestCase):
    def test_normalize_variants(self):
        self.assertEqual(normalize_wa_e164('081549511628'), '6281549511628')
        self.assertEqual(normalize_wa_e164('81549511628'), '6281549511628')
        self.assertEqual(normalize_wa_e164('6281549511628'), '6281549511628')
        self.assertEqual(normalize_wa_e164('+62 815-4951-1628'), '6281549511628')
        self.assertEqual(normalize_wa_e164(''), '')

    def test_whatsapp_channel_config_save_normalizes_numbers(self):
        tenant, owner, _ = _make_tenant_with_owner('normalisasi-test', 'owner_norm', 'spoc_norm')
        cfg = WhatsAppChannelConfig.objects.create(
            tenant=tenant,
            whatsapp_number='081549511628',
            handoff_notify_number='81234567890',
        )
        cfg.refresh_from_db()
        self.assertEqual(cfg.whatsapp_number, '6281549511628')
        self.assertEqual(cfg.handoff_notify_number, '6281234567890')
        # Auto-generate wa_session_name dari slug
        self.assertEqual(cfg.wa_session_name, 'normalisasi_test')

    def test_wa_link_widget(self):
        tenant, owner, _ = _make_tenant_with_owner('wa-link-test', 'owner_link', 'spoc_link')
        cfg = WhatsAppChannelConfig.objects.create(
            tenant=tenant,
            whatsapp_number='081549511628',
        )
        cfg.refresh_from_db()
        self.assertIn('https://wa.me/6281549511628', cfg.wa_link)
        self.assertIn('text=', cfg.wa_link)


class UpdateCsWaConfigRBACTests(TestCase):
    def _post(self, user, payload, tenant_slug):
        self.client.force_login(user)
        return self.client.post(f'/dashboard/cs-wa-funnel/config/?tenant={tenant_slug}', payload)

    def test_spoc_admin_can_update_any_tenant(self):
        tenant_a, owner_a, spoc = _make_tenant_with_owner('rbac-a', 'owner_a', 'spoc_a')
        self._post(spoc, {
            'whatsapp_number': '081549511628',
            'wa_gateway_provider': 'EVOLUTION_API',
            'flowise_api_url': 'https://flowise.mustdhiya.com',
            'flowise_chatflow_id': 'pmb-stiksam-2026',
            'handoff_notify_number': '',
            'is_ai_active': 'on',
        }, tenant_a.slug)
        cfg = WhatsAppChannelConfig.objects.get(tenant=tenant_a)
        self.assertEqual(cfg.whatsapp_number, '6281549511628')
        self.assertEqual(cfg.wa_gateway_provider, 'EVOLUTION_API')
        self.assertEqual(cfg.flowise_chatflow_id, 'pmb-stiksam-2026')
        self.assertTrue(cfg.is_ai_active)

    def test_owner_can_update_own_tenant(self):
        tenant, owner, _ = _make_tenant_with_owner('rbac-b', 'owner_b', 'spoc_b')
        resp = self._post(owner, {'whatsapp_number': '81234567890'}, tenant.slug)
        self.assertEqual(resp.status_code, 302)
        cfg = WhatsAppChannelConfig.objects.get(tenant=tenant)
        self.assertEqual(cfg.whatsapp_number, '6281234567890')

    def test_owner_cannot_update_other_tenant(self):
        tenant_a, owner_a, _ = _make_tenant_with_owner('rbac-c', 'owner_c1', 'spoc_c1')
        tenant_b, owner_b, _ = _make_tenant_with_owner('rbac-d', 'owner_c2', 'spoc_c2')
        resp = self._post(owner_a, {'whatsapp_number': '081549511628'}, tenant_b.slug)
        self.assertEqual(resp.status_code, 403)
        # Config tenant_b tidak dibuat / tidak berubah
        self.assertFalse(WhatsAppChannelConfig.objects.filter(tenant=tenant_b).exists())

    def test_unbound_owner_gets_403(self):
        tenant, _, spoc = _make_tenant_with_owner('rbac-e', 'owner_e', 'spoc_e')
        # Buat OWNER tanpa tenant terikat
        stray = User.objects.create_user('stray_owner', password='x')
        UserProfile.objects.create(user=stray, role='OWNER', tenant=None)
        resp = self._post(stray, {'whatsapp_number': '081549511628'}, tenant.slug)
        self.assertEqual(resp.status_code, 403)


class TestSimulationWebhookTests(TestCase):
    def test_spoc_admin_simulation_creates_lead(self):
        tenant, owner, spoc = _make_tenant_with_owner('simu-test', 'owner_simu', 'spoc_simu')
        # Pastikan OmnichannelCSConfig punya webhook_secret
        cfg = OmnichannelCSConfig.objects.create(
            tenant=tenant, channel='WHATSAPP',
            webhook_secret='simu-secret-1234',
        )
        before = WhatsAppLead.objects.filter(tenant=tenant).count()
        self.client.force_login(spoc)
        resp = self.client.post(f'/dashboard/cs-wa-funnel/test-simulation/?tenant={tenant.slug}')
        self.assertEqual(resp.status_code, 200)
        after = WhatsAppLead.objects.filter(tenant=tenant).count()
        self.assertEqual(after, before + 1)
        # Lead simulasi dibuat dengan nama & confidence
        lead = WhatsAppLead.objects.filter(tenant=tenant, display_name='Simulasi Webhook').first()
        self.assertIsNotNone(lead)
        self.assertEqual(lead.confidence_score, 0.92)
        self.assertEqual(lead.source_channel, 'ORGANIC')

    def test_owner_simulation_forbidden_on_other_tenant(self):
        tenant_a, owner_a, _ = _make_tenant_with_owner('simu-a', 'owner_sa', 'spoc_sa')
        tenant_b, owner_b, _ = _make_tenant_with_owner('simu-b', 'owner_sb', 'spoc_sb')
        self.client.force_login(owner_a)
        resp = self.client.post(f'/dashboard/cs-wa-funnel/test-simulation/?tenant={tenant_b.slug}')
        self.assertEqual(resp.status_code, 403)

    def test_owner_own_tenant_simulation_works(self):
        tenant, owner, _ = _make_tenant_with_owner('simu-c', 'owner_sc', 'spoc_sc')
        # Tanpa OmnichannelCSConfig, fallback ke api_key
        before = WhatsAppLead.objects.filter(tenant=tenant).count()
        self.client.force_login(owner)
        resp = self.client.post(f'/dashboard/cs-wa-funnel/test-simulation/?tenant={tenant.slug}')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(WhatsAppLead.objects.filter(tenant=tenant).count(), before + 1)


class CsWaFunnelPageTests(TestCase):
    def test_panel_shown_to_owner(self):
        tenant, owner, _ = _make_tenant_with_owner('page-owner', 'owner_po', 'spoc_po')
        # Pasang wa_cfg supaya widget "Link WA Siap Pakai" ikut tampil
        WhatsAppChannelConfig.objects.create(tenant=tenant, whatsapp_number='081549511628')
        self.client.force_login(owner)
        resp = self.client.get(f'/dashboard/cs-wa-funnel/?tenant={tenant.slug}')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertIn('Pengaturan Koneksi WA', html)
        self.assertIn('Test Simulasi Lead', html)
        self.assertIn('Simpan Konfigurasi', html)
        self.assertIn('Link WA Siap Pakai', html)
        self.assertIn('6281549511628', html)

    def test_owner_other_tenant_denied_403(self):
        tenant_a, _, _ = _make_tenant_with_owner('page-ro-a', 'owner_ra', 'spoc_ra')
        tenant_b, owner_b, _ = _make_tenant_with_owner('page-ro-b', 'owner_rb', 'spoc_rb')
        self.client.force_login(owner_b)
        resp = self.client.get(f'/dashboard/cs-wa-funnel/?tenant={tenant_a.slug}')
        self.assertEqual(resp.status_code, 403)
