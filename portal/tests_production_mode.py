"""
Test pemisahan mode DEBUG (development) vs PRODUCTION (DEBUG=False) serta
seeder tenant produksi STIKSAM.

Mencakup:
1. DEBUG=False -> halaman login & API tidak menampilkan akun demo, seed_mdt ditolak.
2. DEBUG=False -> ensure_seed_data tidak membuat tenant/user demo.
3. seed_stiksam idempotent (dijalankan 2x tidak membuat data ganda).
4. Isolasi multi-tenant: `pmb_stiksam` hanya bisa akses data tenant `stiksam`,
   tenant lain -> HTTP 403.
"""
import os
from io import StringIO

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from portal.models import (
    KnowledgeBaseEmbedding,
    OmnichannelCSConfig,
    Tenant,
    UsageQuota,
    UserProfile,
)
from portal.seed_data import ensure_seed_data


OWNER_PWD = 'Stiksam-Str0ng-Pwd-2026'
SPOC_PWD = 'MDT-Spoc-Str0ng-2026'

# URL literal (hindari reverse yang memuat include() sehingga tak terdaftar di resolver).
SOCIFY_CONTENTS_URL = '/api/v1/socify/contents/'


@override_settings(IS_DEMO_MODE=False)
class ProductionModeGuardTests(TestCase):
    """DEBUG=False harus menyembunyikan & memblokir seluruh fitur demo."""

    def test_seed_mdt_command_is_rejected_in_production(self):
        with self.assertRaises(CommandError):
            call_command('seed_mdt', stdout=StringIO())

    def test_ensure_seed_data_does_not_create_demo_data(self):
        """Test client berjalan DEBUG=False; ensure_seed_data tidak boleh membuat dr_hendra/tenant dummy."""
        ensure_seed_data()
        self.assertFalse(User.objects.filter(username='dr_hendra').exists())
        self.assertFalse(User.objects.filter(username='fitri_spoc').exists())
        self.assertFalse(Tenant.objects.filter(slug='klinik-estetika-borneo').exists())
        self.assertFalse(Tenant.objects.filter(slug='borneo-dental-multi-branch').exists())

    def test_login_page_hides_demo_accounts_in_production(self):
        resp = self.client.get(reverse('portal:login'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertNotIn('Akun Demo', html)
        self.assertNotIn('portal:demo_login', html)
        self.assertNotIn('mdt2026', html)
        self.assertNotIn('dr_hendra', html)
        self.assertNotIn('drg_maya', html)

    def test_quick_demo_login_is_forbidden_in_production(self):
        resp = self.client.get(reverse('portal:demo_login', args=['dr_hendra']))
        self.assertEqual(resp.status_code, 403)
        # Tidak ada sesi login yang terbentuk
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_reset_demo_tickets_forbidden_in_production(self):
        ensure_seed_data()
        tenant = Tenant.objects.create(
            company_name='Tenant Uji Produksi',
            slug='tenant-uji-produksi',
            package=_pilot_package(),
        )
        staff = User.objects.create_user('spoc_prod_uji', password='Spoc-Uji-2026')
        UserProfile.objects.create(user=staff, role='SPOC_ADMIN', tenant=None)
        self.client.force_login(staff)
        resp = self.client.post(reverse('portal:reset_demo_tickets'))
        self.assertEqual(resp.status_code, 403)
        # Tenant produksi tidak boleh terhapus
        self.assertTrue(Tenant.objects.filter(slug='tenant-uji-produksi').exists())


@override_settings(IS_DEMO_MODE=True)
class DebugModeBehaviourTests(TestCase):
    """DEBUG=True tetap menampilkan fitur demo & mengizinkan seeder demo."""

    def test_login_page_shows_demo_accounts_in_debug(self):
        resp = self.client.get(reverse('portal:login'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertIn('Akun Demo', html)
        self.assertIn('dr_hendra', html)

    def test_quick_demo_login_works_in_debug(self):
        resp = self.client.get(reverse('portal:demo_login', args=['dr_hendra']))
        self.assertEqual(resp.status_code, 302)


def _pilot_package():
    from portal.seed_data_packages import seed_subscription_packages

    return seed_subscription_packages()['PILOT']


class StiksamSeederTests(TestCase):
    """seed_stiksam: idempotent + isolasi tenant OWNER `pmb_stiksam`."""

    def _run_seed_stiksam(self):
        return call_command(
            'seed_stiksam',
            owner_password=OWNER_PWD,
            spoc_password=SPOC_PWD,
            stdout=StringIO(),
        )

    def test_seed_stiksam_is_rejected_when_demo_mode_on(self):
        # Mode development (IS_DEMO_MODE=True) -> seed_stiksam harus ditolak
        with self.assertRaises(CommandError):
            self._run_seed_stiksam()

    @override_settings(IS_DEMO_MODE=False)
    def test_seed_stiksam_is_idempotent(self):
        self._run_seed_stiksam()
        first = {
            'tenant': Tenant.objects.filter(slug='stiksam').count(),
            'owner': User.objects.filter(username='pmb_stiksam').count(),
            'spoc_fauzan': User.objects.filter(username='fauzan_mdt').count(),
            'spoc_fitri': User.objects.filter(username='fitri_spoc_prod').count(),
            'quota': UsageQuota.objects.filter(tenant__slug='stiksam', is_current=True).count(),
            'kb': KnowledgeBaseEmbedding.objects.filter(tenant__slug='stiksam').count(),
            'cfg': OmnichannelCSConfig.objects.filter(tenant__slug='stiksam').count(),
        }
        self._run_seed_stiksam()  # jalankan kedua kali
        second = {
            'tenant': Tenant.objects.filter(slug='stiksam').count(),
            'owner': User.objects.filter(username='pmb_stiksam').count(),
            'spoc_fauzan': User.objects.filter(username='fauzan_mdt').count(),
            'spoc_fitri': User.objects.filter(username='fitri_spoc_prod').count(),
            'quota': UsageQuota.objects.filter(tenant__slug='stiksam', is_current=True).count(),
            'kb': KnowledgeBaseEmbedding.objects.filter(tenant__slug='stiksam').count(),
            'cfg': OmnichannelCSConfig.objects.filter(tenant__slug='stiksam').count(),
        }
        self.assertEqual(first, second, 'seed_stiksam harus idempotent (tidak ada data ganda).')
        self.assertEqual(second['tenant'], 1)
        self.assertEqual(second['owner'], 1)
        self.assertEqual(second['quota'], 1)
        self.assertEqual(second['cfg'], 2)  # WHATSAPP + WEB_WIDGET

    @override_settings(IS_DEMO_MODE=False)
    def test_seed_stiksam_configures_dual_wa_and_web_widget(self):
        self._run_seed_stiksam()
        tenant = Tenant.objects.get(slug='stiksam')
        wa = OmnichannelCSConfig.objects.get(tenant=tenant, channel='WHATSAPP')
        self.assertTrue(wa.is_enabled)
        self.assertAlmostEqual(wa.confidence_threshold, 0.85)
        self.assertIn('6285651245677', wa.channel_identifier)
        widget = OmnichannelCSConfig.objects.get(tenant=tenant, channel='WEB_WIDGET')
        self.assertTrue(widget.is_enabled)

    @override_settings(IS_DEMO_MODE=False)
    def test_owner_password_comes_from_env_not_hardcoded(self):
        with self.assertRaises(CommandError):
            # Tanpa password (env kosong & belum ada argumen) -> ditolak
            call_command('seed_stiksam', spoc_password=SPOC_PWD, stdout=StringIO())

    @override_settings(IS_DEMO_MODE=False)
    def test_pmb_stiksam_owner_is_isolated_and_gets_403_on_other_tenant(self):
        self._run_seed_stiksam()
        owner = User.objects.get(username='pmb_stiksam')
        owner.profile.refresh_from_db()
        self.assertEqual(owner.profile.role, 'OWNER')
        self.assertEqual(owner.profile.tenant.slug, 'stiksam')

        # Buat tenant lain yang bukan milik owner
        other = Tenant.objects.create(
            company_name='Tenant Lain Uji',
            slug='tenant-lain-uji',
            package=_pilot_package(),
        )
        self.client.force_login(owner)

        # Akses data Socify tenant sendiri -> diizinkan (200)
        ok = self.client.get(SOCIFY_CONTENTS_URL, {'tenant': 'stiksam'})
        self.assertEqual(ok.status_code, 200)

        # Akses data Socify tenant lain -> 403
        denied = self.client.get(SOCIFY_CONTENTS_URL, {'tenant': other.slug})
        self.assertEqual(denied.status_code, 403)

    @override_settings(IS_DEMO_MODE=False)
    def test_spoc_admin_can_access_any_tenant(self):
        self._run_seed_stiksam()
        spoc = User.objects.get(username='fauzan_mdt')
        spoc.profile.refresh_from_db()
        self.assertEqual(spoc.profile.role, 'SPOC_ADMIN')
        self.assertIsNone(spoc.profile.tenant)

        other = Tenant.objects.create(
            company_name='Tenant Lintas SPOC',
            slug='tenant-lintas-spoc',
            package=_pilot_package(),
        )
        self.client.force_login(spoc)
        resp = self.client.get(SOCIFY_CONTENTS_URL, {'tenant': other.slug})
        self.assertEqual(resp.status_code, 200)
