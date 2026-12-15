import re

from django.contrib.auth.models import User
from django.test import TestCase, override_settings

from portal.models import (
    InstructionTicket,
    KnowledgeBaseEmbedding,
    SubscriptionPackage,
    Tenant,
    UsageQuota,
    UserProfile,
    WhatsAppChannelConfig,
    WhatsAppLead,
)


EMOJI_REGEX = re.compile(
    '[\U0001F300-\U0001FAFF\U00002702-\U000027B0\U000024C2-\U0001F251]+',
    flags=re.UNICODE,
)


def _create_owner_fixture():
    pkg, _ = SubscriptionPackage.objects.get_or_create(
        code='GROWTH',
        defaults={
            'name': 'Growth',
            'tagline': 'Paket Growth',
            'monthly_price': 6500000,
            'monthly_price_display': 'Rp 6.500.000/bln',
            'setup_fee': 3500000,
            'setup_fee_display': 'Setup Rp 3.500.000',
            'poster_quota': 20,
            'video_quota': 8,
            'automation_quota': 4,
        },
    )
    tenant_a, _ = Tenant.objects.get_or_create(
        slug='klinik-uji-min',
        defaults={
            'company_name': 'Klinik Uji Minimalis',
            'industry_type': 'Kesehatan & Kecantikan',
            'package': pkg,
            'is_onboarding_completed': True,
        },
    )
    tenant_b, _ = Tenant.objects.get_or_create(
        slug='klinik-lain-min',
        defaults={
            'company_name': 'Klinik Lain Isolasi',
            'package': pkg,
            'is_onboarding_completed': True,
        },
    )
    UsageQuota.objects.get_or_create(
        tenant=tenant_a,
        is_current=True,
        defaults={'period_month': 'Desember 2026', 'poster_total': 20, 'poster_used': 5},
    )
    UsageQuota.objects.get_or_create(
        tenant=tenant_b,
        is_current=True,
        defaults={'period_month': 'Desember 2026', 'poster_total': 20},
    )
    owner_a, _ = User.objects.get_or_create(username='owner_uji_min', defaults={'first_name': 'Rani'})
    owner_a.set_password('secret123')
    owner_a.save()
    UserProfile.objects.get_or_create(user=owner_a, defaults={'role': 'OWNER', 'tenant': tenant_a})

    owner_b, _ = User.objects.get_or_create(username='owner_lain_min', defaults={'first_name': 'Bimo'})
    owner_b.set_password('secret123')
    owner_b.save()
    UserProfile.objects.get_or_create(user=owner_b, defaults={'role': 'OWNER', 'tenant': tenant_b})

    InstructionTicket.objects.get_or_create(
        tenant=tenant_a,
        title='Desain Poster Edukasi Minimalis',
        defaults={
            'created_by': owner_a,
            'division': 'MEDIA_CONTENT',
            'description': 'Konten edukasi minimalis 1 slide.',
            'status': 'IN_PROGRESS',
        },
    )
    KnowledgeBaseEmbedding.objects.get_or_create(
        tenant=tenant_a,
        question_pattern='Jam operasional klinik?',
        defaults={'category': 'Operasional', 'approved_answer': 'Senin–Sabtu 09.00–20.00 WITA.'},
    )
    WhatsAppChannelConfig.objects.get_or_create(
        tenant=tenant_a,
        defaults={
            'whatsapp_number': '628115550100',
            'wa_session_name': 'klinik-uji-min',
            'flowise_chatflow_id': 'cf-uji-min',
            'is_ai_active': True,
        },
    )
    WhatsAppLead.objects.get_or_create(
        tenant=tenant_a,
        phone_number='6281234567001',
        defaults={
            'display_name': 'Sinta Prospek',
            'funnel_status': 'SANGAT_TERTARIK',
            'handoff_status': 'PERLU_DI_UP',
            'admin_chat_confirmed': True,
            'first_response_time_sec': 18,
        },
    )
    return tenant_a, tenant_b, owner_a, owner_b


class OwnerMinimalistWorkspaceTests(TestCase):
    def setUp(self):
        self.tenant_a, self.tenant_b, self.owner_a, self.owner_b = _create_owner_fixture()

    @override_settings(IS_DEMO_MODE=False)
    def test_all_5_owner_pages_use_centralized_5_menu_sidebar_and_hide_demo_links(self):
        self.client.force_login(self.owner_a)
        urls = [
            f'/dashboard/?tenant={self.tenant_a.slug}',
            f'/dashboard/cs-wa-funnel/?tenant={self.tenant_a.slug}',
            f'/dashboard/feed-studio/?tenant={self.tenant_a.slug}',
            f'/dashboard/socify/?tenant={self.tenant_a.slug}',
            f'/dashboard/toolkit/?tenant={self.tenant_a.slug}',
        ]
        for url in urls:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f'Failed loading {url}')
            html = resp.content.decode('utf-8')
            self.assertIn('data-owner-sidebar="v2"', html, f'Missing centralized sidebar in {url}')
            for label in ('Beranda &amp; Tugas', 'Prospek &amp; Chat WA', 'AI Feed Studio', 'Performa &amp; Riset', 'Otak Bisnis &amp; KB'):
                self.assertIn(label, html, f'Missing nav label {label} in {url}')
            # No demo switcher leak in production mode
            self.assertNotIn('Ganti akun demo', html, f'Demo menu leaked in {url}')
            self.assertNotIn('/login/demo/', html, f'Demo login URL leaked in {url}')
            self.assertIsNone(EMOJI_REGEX.search(html), f'Disallowed emoji found in {url}')

    def test_dashboard_4_kpi_3_tabs_ctrl_k_and_collapsed_virtual_office(self):
        self.client.force_login(self.owner_a)
        resp = self.client.get('/dashboard/')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')

        for marker in (
            'data-owner-tab="tasks"',
            'data-owner-tab="reports"',
            'data-owner-tab="dna"',
            'id="ownerCommandModal"',
            'id="ownerCommandItems"',
            'Prospek WA Terbaru',
            'Sinta Prospek',
            'Desain Poster Edukasi Minimalis',
        ):
            self.assertIn(marker, html)

        # Virtual Office & Extra Omnichannel collapsed by default (no open attr)
        self.assertIn('<details id="virtualOfficeDetails" class=', html)
        self.assertIn('<details id="omnichannelExtraDetails" class=', html)

    def test_cs_wa_funnel_places_inbox_above_collapsed_tech_settings_and_keeps_rbac(self):
        self.client.force_login(self.owner_a)
        resp = self.client.get(f'/dashboard/cs-wa-funnel/?tenant={self.tenant_a.slug}')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')

        inbox_pos = html.find('id="cs-wa-inbox"')
        tech_pos = html.find('<details id="csWaTechSettingsDetails" class=')
        self.assertGreater(inbox_pos, 0)
        self.assertGreater(tech_pos, inbox_pos, 'Inbox prospek harus muncul sebelum panel pengaturan teknis')
        self.assertIn('Hentikan Semua Bot', html)
        self.assertIn('Aktifkan Semua Bot', html)

        # Cross-tenant isolation: owner_b mencoba akses tenant_a ditolak 403
        self.client.force_login(self.owner_b)
        self.assertEqual(
            self.client.get(f'/dashboard/cs-wa-funnel/?tenant={self.tenant_a.slug}').status_code,
            403,
        )

    def test_research_subnav_present_on_socify_and_toolkit(self):
        self.client.force_login(self.owner_a)
        for url in ('/dashboard/socify/', '/dashboard/toolkit/'):
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            html = resp.content.decode('utf-8')
            self.assertIn('data-owner-research-subnav', html)
            self.assertIn('Performa Konten (Socify)', html)
            self.assertIn('Content Plan &amp; AdSpy', html)
