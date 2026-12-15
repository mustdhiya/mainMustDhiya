"""
Test SUPER_ADMIN dashboard, bonus limit, dan API Token Manager.
- RBAC: hanya SUPER_ADMIN / superuser dapat akses
- Grant bonus limit memperbarui Tenant.bonus_limit* + UsageQuota
- Create API token untuk semua role
"""
from django.contrib.auth.models import User
from django.test import TestCase

from portal.models import ApiToken, Tenant, UsageQuota, UserProfile
from portal.seed_data import ensure_seed_data


def _make_users():
    ensure_seed_data()
    # SUPER_ADMIN
    sa, _ = User.objects.get_or_create(
        username='sa_superadmin',
        defaults={'email': 'sa@mdt.id'},
    )
    sa.is_superuser = True
    sa.is_staff = True
    sa.save()
    UserProfile.objects.update_or_create(
        user=sa, defaults={'role': 'SUPER_ADMIN', 'job_title': 'Head MDT', 'tenant': None}
    )
    # OWNER terikat tenant
    owner, _ = User.objects.get_or_create(
        username='sa_owner',
        defaults={'email': 'sa_owner@uji.id'},
    )
    UserProfile.objects.update_or_create(
        user=owner, defaults={'role': 'OWNER', 'job_title': 'Owner', 'tenant': Tenant.objects.first()}
    )
    return sa, owner


class SuperAdminDashboardRBACTests(TestCase):
    def test_super_admin_can_access(self):
        sa, _ = _make_users()
        self.client.force_login(sa)
        resp = self.client.get('/dashboard/super-admin/')
        self.assertEqual(resp.status_code, 200)
        # HTML render escape & jadi &amp; di output
        self.assertIn(b'Kuota &amp; Bonus Limit', resp.content)
        self.assertIn(b'100 Prospek Terbaru', resp.content)

    def test_owner_cannot_access(self):
        _, owner = _make_users()
        self.client.force_login(owner)
        self.assertEqual(self.client.get('/dashboard/super-admin/').status_code, 403)
        self.assertEqual(self.client.get('/dashboard/super-admin/tokens/').status_code, 403)

    def test_spo_admin_cannot_access_tokens(self):
        # SPOC_ADMIN biasa (bukan superuser, bukan SUPER_ADMIN) tak bisa buka token manager
        ensure_seed_data()
        # Fitri spoc di seed_data punya is_superuser=True; buat SPOC biasa baru
        plain_spoc, _ = User.objects.get_or_create(
            username='spoc_plain',
            defaults={'email': 'spoc@uji.id'},
        )
        plain_spoc.is_staff = True
        plain_spoc.is_superuser = False
        plain_spoc.save()
        UserProfile.objects.update_or_create(
            user=plain_spoc, defaults={'role': 'SPOC_ADMIN', 'job_title': 'SPOC UJI', 'tenant': Tenant.objects.first()}
        )
        self.client.force_login(plain_spoc)
        self.assertEqual(self.client.get('/dashboard/super-admin/tokens/').status_code, 403)
        self.assertEqual(self.client.get('/dashboard/super-admin/').status_code, 403)


class GrantBonusLimitTests(TestCase):
    def test_grant_updates_tenant_and_quota(self):
        sa, _ = _make_users()
        tenant = Tenant.objects.first()
        UsageQuota.objects.get_or_create(
            tenant=tenant, is_current=True, defaults={'period_month': 'December 2026'}
        )
        before = tenant.bonus_limit
        self.client.force_login(sa)
        resp = self.client.post(
            f'/dashboard/super-admin/bonus/{tenant.id}/',
            {'bonus_limit': '50', 'note': 'Q4 bonus'},
            follow=False,
        )
        self.assertEqual(resp.status_code, 302)
        tenant.refresh_from_db()
        self.assertEqual(tenant.bonus_limit, 50)
        self.assertEqual(tenant.bonus_limit_note, 'Q4 bonus')
        self.assertEqual(tenant.bonus_limit_granted_by, sa)
        self.assertGreater(tenant.bonus_limit, before)
        # UsageQuota poster_total naik
        quota = UsageQuota.objects.filter(tenant=tenant, is_current=True).first()
        self.assertGreaterEqual(quota.poster_total, 50)

    def test_owner_cannot_grant(self):
        _, owner = _make_users()
        tenant = Tenant.objects.first()
        self.client.force_login(owner)
        resp = self.client.post(
            f'/dashboard/super-admin/bonus/{tenant.id}/',
            {'bonus_limit': '999'},
            follow=False,
        )
        self.assertEqual(resp.status_code, 403)


class ApiTokenManagerTests(TestCase):
    def test_super_admin_creates_token_for_owner(self):
        sa, owner = _make_users()
        tenant = owner.profile.tenant
        self.client.force_login(sa)
        resp = self.client.post(
            '/dashboard/super-admin/tokens/create/',
            {
                'username': owner.username,
                'label': 'n8n klinik uji',
                'scope': 'WEBHOOK_ONLY',
                'tenant_slug': tenant.slug,
            },
            follow=False,
        )
        self.assertEqual(resp.status_code, 302)
        tok = ApiToken.objects.get(label='n8n klinik uji')
        self.assertEqual(tok.user, owner)
        self.assertEqual(tok.tenant, tenant)
        self.assertEqual(tok.scope, 'WEBHOOK_ONLY')
        self.assertTrue(tok.is_active)
        self.assertFalse(tok.is_expired)

    def test_owner_cannot_create_token(self):
        _, owner = _make_users()
        self.client.force_login(owner)
        resp = self.client.post(
            '/dashboard/super-admin/tokens/create/',
            {'username': owner.username, 'label': 'hacker token', 'scope': 'FULL_ACCESS'},
            follow=False,
        )
        self.assertEqual(resp.status_code, 403)

    def test_token_regenerate(self):
        sa, owner = _make_users()
        tok = ApiToken.objects.create(
            user=owner, label='t1', scope='READ_WRITE'
        )
        old = tok.token
        new = tok.regenerate()
        tok.refresh_from_db()
        self.assertNotEqual(old, new)
        self.assertEqual(tok.token, new)

    def test_token_list_page_shows_all_roles(self):
        sa, _ = _make_users()
        # Buat token untuk beberapa role
        tenant = Tenant.objects.first()
        spoc = User.objects.get(username='fitri_spoc')
        ApiToken.objects.create(user=spoc, tenant=tenant, label='spoc n8n', scope='WEBHOOK_ONLY')
        owner = User.objects.get(username='sa_owner')
        ApiToken.objects.create(user=owner, tenant=tenant, label='owner full', scope='FULL_ACCESS')
        self.client.force_login(sa)
        resp = self.client.get('/dashboard/super-admin/tokens/')
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b'spoc n8n', resp.content)
        self.assertIn(b'owner full', resp.content)


class SuperAdminAccountAndVisualAnalyticsTests(TestCase):
    def test_visual_analytics_charts_and_website_leads_render_without_emoji(self):
        import re
        from portal.models import AuditLeadRequest

        sa, _ = _make_users()
        tenant = Tenant.objects.first()
        AuditLeadRequest.objects.create(
            request_type='FREE_AUDIT',
            owner_name='Owner Uji Website',
            business_name='Klinik Website Uji',
            whatsapp_number='081299988877',
            selected_package_code='PILOT',
        )
        self.client.force_login(sa)
        resp = self.client.get(f'/dashboard/super-admin/?tenant={tenant.slug}')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        for marker in (
            'id="saAnalyticsPayload"',
            'id="chartLeadTrend"',
            'id="chartFunnelStage"',
            'id="chartHourlyTraffic"',
            'id="chartSourceChannel"',
            'Manajemen Akun &amp; Owner Bisnis',
            'Lead Masuk Website',
            'Klinik Website Uji',
            'id="createAccountModal"',
            'id="resetPasswordModal"',
        ):
            self.assertIn(marker, html)

        emoji_re = re.compile(
            '[\U0001F300-\U0001FAFF\U00002702-\U000027B0\U000024C2-\U0001F251]+',
            flags=re.UNICODE,
        )
        self.assertIsNone(emoji_re.search(html))

    def test_super_admin_account_create_reset_password_and_toggle_rbac(self):
        sa, owner = _make_users()
        tenant = owner.profile.tenant

        # Non-SUPER_ADMIN blocked (403)
        self.client.force_login(owner)
        self.assertEqual(
            self.client.post('/dashboard/super-admin/accounts/create/', {'username': 'bad_try'}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f'/dashboard/super-admin/accounts/{owner.id}/reset-password/', {'new_password': 'Hack-123'}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(f'/dashboard/super-admin/accounts/{owner.id}/toggle/').status_code,
            403,
        )

        # SUPER_ADMIN creates new OWNER for existing tenant
        self.client.force_login(sa)
        resp_create = self.client.post(
            '/dashboard/super-admin/accounts/create/',
            {
                'username': 'owner_kedua_klinik',
                'full_name': 'Siti Rahma',
                'email': 'siti@klinik.id',
                'password': 'Initial-Password-2026',
                'role': 'OWNER',
                'tenant_id': str(tenant.id),
                'job_title': 'Co-Owner',
                'phone_whatsapp': '081234567800',
            },
        )
        self.assertEqual(resp_create.status_code, 302)
        created_user = User.objects.get(username='owner_kedua_klinik')
        self.assertEqual(created_user.profile.role, 'OWNER')
        self.assertEqual(created_user.profile.tenant, tenant)
        self.assertIn('sa_new_account_creds', self.client.session)

        # Reset password -> user can authenticate with new password
        resp_reset = self.client.post(
            f'/dashboard/super-admin/accounts/{created_user.id}/reset-password/',
            {'new_password': 'Updated-Password-2026'},
        )
        self.assertEqual(resp_reset.status_code, 302)
        created_user.refresh_from_db()
        self.assertTrue(created_user.check_password('Updated-Password-2026'))

        # Toggle active off and back on
        self.client.post(f'/dashboard/super-admin/accounts/{created_user.id}/toggle/')
        created_user.refresh_from_db()
        self.assertFalse(created_user.is_active)

        self.client.post(f'/dashboard/super-admin/accounts/{created_user.id}/toggle/')
        created_user.refresh_from_db()
        self.assertTrue(created_user.is_active)

        # Super Admin cannot deactivate themselves
        self.client.post(f'/dashboard/super-admin/accounts/{sa.id}/toggle/')
        sa.refresh_from_db()
        self.assertTrue(sa.is_active)


class SuperAdminOptimizedConsoleTests(TestCase):
    def test_4_tabs_edit_tenant_finance_split_and_zero_emoji(self):
        import re
        sa, _ = _make_users()
        self.client.force_login(sa)
        resp = self.client.get('/dashboard/super-admin/?tab=finance')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        for marker in (
            'data-sa-tab="analytics"',
            'data-sa-tab="tenants"',
            'data-sa-tab="leads"',
            'data-sa-tab="finance"',
            'id="editTenantModal"',
            'id="chartFinanceSplit"',
            'Tim &amp; 5 Divisi Operasional',
            'Export CSV',
            'Jadikan Tenant',
        ):
            self.assertIn(marker, html)

        emoji_re = re.compile(
            '[\U0001F300-\U0001FAFF\U00002702-\U000027B0\U000024C2-\U0001F251]+',
            flags=re.UNICODE,
        )
        self.assertIsNone(emoji_re.search(html))

    def test_update_tenant_revenue_config_division_and_csv_export(self):
        from portal.models import DivisionAssignment, RevenueConfig, WhatsAppLead
        from portal.seed_data_packages import seed_subscription_packages

        seed_subscription_packages()
        sa, owner = _make_users()
        tenant = owner.profile.tenant
        UsageQuota.objects.get_or_create(
            tenant=tenant, is_current=True, defaults={'period_month': 'Desember 2026', 'poster_total': 10}
        )
        WhatsAppLead.objects.create(
            tenant=tenant,
            phone_number='6281234567890',
            display_name='Prospek CSV Uji',
            funnel_status='TERTARIK',
        )

        # OWNER blocked on all new endpoints (403)
        self.client.force_login(owner)
        self.assertEqual(self.client.post(f'/dashboard/super-admin/tenants/{tenant.id}/update/', {}).status_code, 403)
        self.assertEqual(self.client.post('/dashboard/super-admin/revenue-config/save/', {}).status_code, 403)
        self.assertEqual(self.client.post('/dashboard/super-admin/divisions/assign/', {}).status_code, 403)
        self.assertEqual(self.client.get('/dashboard/super-admin/leads/export-csv/').status_code, 403)

        # SUPER_ADMIN updates tenant package + sync quota
        self.client.force_login(sa)
        resp_upd = self.client.post(
            f'/dashboard/super-admin/tenants/{tenant.id}/update/',
            {
                'company_name': tenant.company_name,
                'industry_type': 'Pendidikan Tinggi',
                'whatsapp_business_number': '+62 815-4951-1628',
                'spoc_name': 'Fitri Nur Andriyani',
                'package_code': 'GROWTH',
                'sync_quota': 'on',
                'is_active': 'on',
            },
        )
        self.assertEqual(resp_upd.status_code, 302)
        tenant.refresh_from_db()
        self.assertEqual(tenant.package.code, 'GROWTH')
        self.assertTrue(tenant.is_active)
        quota = UsageQuota.objects.get(tenant=tenant, is_current=True)
        self.assertEqual(quota.poster_total, tenant.package.poster_quota)

        # Save RevenueConfig (platform <= 50, owner >= 50)
        resp_rev = self.client.post(
            '/dashboard/super-admin/revenue-config/save/',
            {'platform_share_pct': '40', 'co_cost_pct': '20', 'notes': 'Skema adil Q4'},
        )
        self.assertEqual(resp_rev.status_code, 302)
        cfg = RevenueConfig.objects.get(pk=1)
        self.assertEqual(cfg.platform_share_pct, 40)
        self.assertEqual(cfg.owner_share_pct, 60)
        self.assertEqual(cfg.co_cost_pct, 20)

        # Assign & toggle DivisionAssignment
        resp_div = self.client.post(
            '/dashboard/super-admin/divisions/assign/',
            {'user_id': str(sa.id), 'division': 'CS_AI', 'role_label': 'Lead AI Architect'},
        )
        self.assertEqual(resp_div.status_code, 302)
        asg = DivisionAssignment.objects.get(user=sa, division='CS_AI')
        self.assertTrue(asg.active)
        self.client.post(f'/dashboard/super-admin/divisions/{asg.id}/toggle/')
        asg.refresh_from_db()
        self.assertFalse(asg.active)

        # Export CSV
        resp_csv = self.client.get('/dashboard/super-admin/leads/export-csv/?tenant=all')
        self.assertEqual(resp_csv.status_code, 200)
        self.assertIn('text/csv', resp_csv['Content-Type'])
        csv_body = resp_csv.content.decode('utf-8-sig')
        self.assertIn('Prospek CSV Uji', csv_body)
        self.assertIn('6281234567890', csv_body)


class SuperAdminFullOSFase1Fase2Tests(TestCase):
    def test_6_tabs_command_palette_executive_report_and_owner_banner(self):
        import re
        from unittest.mock import patch

        sa, _ = _make_users()
        tenant = Tenant.objects.first()
        fake_health = {
            'checked_at': '15 Des 2026 15:00:00',
            'database': {'ok': True, 'latency_ms': 1.2, 'error': ''},
            'gemini': {'count': 1, 'masked_keys': ['AIzaSy...9999']},
            'waha': {'configured': True, 'reachable': True, 'sessions': [{'name': 'stiksam', 'status': 'WORKING'}], 'error': ''},
            'flowise': {'url': 'https://flowise.mustdhiya.com', 'reachable': True, 'error': ''},
            'alerts': {'wa_configured': True, 'email_configured': False},
        }
        self.client.force_login(sa)
        with patch('portal.super_admin_views.get_system_health_snapshot', return_value=fake_health):
            resp = self.client.get('/dashboard/super-admin/?tab=system&range=30')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        for marker in (
            'data-sa-tab="analytics"',
            'data-sa-tab="tenants"',
            'data-sa-tab="leads"',
            'data-sa-tab="ops"',
            'data-sa-tab="finance"',
            'data-sa-tab="system"',
            'id="saCommandModal"',
            'id="saCommandPaletteItems"',
            'id="saLeadChatModal"',
            'id="rolloverQuotaModal"',
            'id="editPackageModal"',
            'id="chartTenantCompare"',
            'id="chartBillingTrend"',
            'System Health Monitor',
            'Audit Log Aktivitas Super Admin',
        ):
            self.assertIn(marker, html)

        emoji_re = re.compile(
            '[\U0001F300-\U0001FAFF\U00002702-\U000027B0\U000024C2-\U0001F251]+',
            flags=re.UNICODE,
        )
        self.assertIsNone(emoji_re.search(html))

        # Executive Report PDF print view
        resp_rep = self.client.get('/dashboard/super-admin/executive-report/print/?range=30')
        self.assertEqual(resp_rep.status_code, 200)
        rep_html = resp_rep.content.decode('utf-8')
        self.assertIn('LAPORAN EKSEKUTIF', rep_html)
        self.assertIsNone(emoji_re.search(rep_html))

        # Owner Mode banner visible for SUPER_ADMIN on /dashboard/?tenant=...
        resp_dash = self.client.get(f'/dashboard/?tenant={tenant.slug}')
        self.assertEqual(resp_dash.status_code, 200)
        self.assertIn('Mode Tinjau Owner', resp_dash.content.decode('utf-8'))

    def test_fase1_and_fase2_mutations_audit_logs_and_rbac_403(self):
        from portal.models import (
            AuditLeadRequest,
            InstructionTicket,
            ReportDocument,
            SubscriptionPackage,
            SuperAdminAuditLog,
            WhatsAppChannelConfig,
        )
        from portal.seed_data_packages import seed_subscription_packages

        seed_subscription_packages()
        sa, owner = _make_users()
        tenant = owner.profile.tenant
        UsageQuota.objects.get_or_create(
            tenant=tenant, is_current=True, defaults={'period_month': 'Desember 2026', 'poster_total': 10}
        )
        web_lead = AuditLeadRequest.objects.create(
            owner_name='Budi', business_name='Klinik Uji Pipeline', whatsapp_number='081234567891',
        )
        ticket = InstructionTicket.objects.create(
            tenant=tenant, title='Brief Uji Ops', description='Detail brief uji',
        )
        pkg = SubscriptionPackage.objects.filter(code='STARTER').first()

        # OWNER blocked (403) on all new endpoints
        self.client.force_login(owner)
        for method, url in (
            ('get', '/dashboard/super-admin/executive-report/print/'),
            ('post', f'/dashboard/super-admin/accounts/{owner.id}/update/'),
            ('post', '/dashboard/super-admin/quotas/rollover/'),
            ('post', f'/dashboard/super-admin/website-leads/{web_lead.id}/status/'),
            ('post', f'/dashboard/super-admin/tickets/{ticket.id}/status/'),
            ('post', '/dashboard/super-admin/reports/publish/'),
            ('post', f'/dashboard/super-admin/packages/{pkg.id}/update/'),
            ('post', f'/dashboard/super-admin/tenants/{tenant.id}/toggle-ai/'),
        ):
            r = getattr(self.client, method)(url, {})
            self.assertEqual(r.status_code, 403, f'Expected 403 for {url}')

        # SUPER_ADMIN executes all mutations and creates audit logs
        self.client.force_login(sa)

        self.assertEqual(
            self.client.post(
                f'/dashboard/super-admin/accounts/{owner.id}/update/',
                {
                    'full_name': 'Hendra Updated',
                    'email': 'hendra@uji.id',
                    'role': 'OWNER',
                    'tenant_id': str(tenant.id),
                    'job_title': 'Direktur Klinik',
                    'phone_whatsapp': '081233344455',
                },
            ).status_code,
            302,
        )
        owner.refresh_from_db()
        self.assertEqual(owner.first_name, 'Hendra')
        self.assertEqual(owner.profile.job_title, 'Direktur Klinik')

        self.assertEqual(
            self.client.post(
                '/dashboard/super-admin/quotas/rollover/',
                {'target_scope': 'all', 'period_month': 'Januari 2027'},
            ).status_code,
            302,
        )
        self.assertTrue(UsageQuota.objects.filter(tenant=tenant, period_month='Januari 2027', is_current=True).exists())

        self.assertEqual(
            self.client.post(
                f'/dashboard/super-admin/website-leads/{web_lead.id}/status/',
                {'followup_status': 'CONTACTED', 'followup_notes': 'Sudah dikirim deck'},
            ).status_code,
            302,
        )
        web_lead.refresh_from_db()
        self.assertEqual(web_lead.followup_status, 'CONTACTED')

        self.assertEqual(
            self.client.post(
                f'/dashboard/super-admin/tickets/{ticket.id}/status/',
                {'status': 'IN_PROGRESS'},
            ).status_code,
            302,
        )
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'IN_PROGRESS')

        self.assertEqual(
            self.client.post(
                '/dashboard/super-admin/reports/publish/',
                {
                    'tenant_id': str(tenant.id),
                    'report_type': 'MONTHLY',
                    'title': 'Laporan Bulanan Desember',
                    'period_label': 'Desember 2026',
                    'wa_chats_total': '210',
                    'sales_conversions_count': '18',
                    'published_contents_count': '12',
                },
            ).status_code,
            302,
        )
        self.assertTrue(ReportDocument.objects.filter(tenant=tenant, title='Laporan Bulanan Desember').exists())

        self.assertEqual(
            self.client.post(
                f'/dashboard/super-admin/packages/{pkg.id}/update/',
                {
                    'name': pkg.name,
                    'monthly_price': '5900000',
                    'monthly_price_display': 'Rp 5.900.000/bln',
                    'setup_fee': '3500000',
                    'setup_fee_display': 'Setup Rp 3.500.000',
                    'poster_quota': '24',
                    'video_quota': '8',
                    'automation_quota': '5',
                    'is_popular': 'on',
                },
            ).status_code,
            302,
        )
        pkg.refresh_from_db()
        self.assertEqual(int(pkg.monthly_price), 5900000)
        self.assertEqual(pkg.poster_quota, 24)

        self.assertEqual(
            self.client.post(f'/dashboard/super-admin/tenants/{tenant.id}/toggle-ai/').status_code,
            302,
        )
        wa_cfg = WhatsAppChannelConfig.objects.get(tenant=tenant)
        self.assertFalse(wa_cfg.is_ai_active)

        logged_actions = set(SuperAdminAuditLog.objects.values_list('action', flat=True))
        for expected in (
            'UPDATE_ACCOUNT',
            'ROLLOVER_QUOTA',
            'UPDATE_WEB_LEAD',
            'UPDATE_TICKET',
            'PUBLISH_REPORT',
            'UPDATE_PACKAGE',
            'TOGGLE_TENANT_AI',
        ):
            self.assertIn(expected, logged_actions)

    def test_system_health_never_exposes_raw_gemini_keys(self):
        import os
        from unittest.mock import patch
        from django.core.cache import cache
        from portal.services.super_admin_analytics import get_system_health_snapshot

        cache.clear()
        secret_key = 'AIzaSySecretUnitTestKey9876543210'
        with patch.dict(os.environ, {'GEMINI_API_KEYS': secret_key, 'WAHA_API_KEY': ''}), \
             patch('portal.services.super_admin_analytics._fetch_json_get', return_value=(False, None, None, 'offline')):
            snap = get_system_health_snapshot([], force_refresh=True)
        self.assertEqual(snap['gemini']['count'], 1)
        self.assertEqual(snap['gemini']['masked_keys'], ['AIzaSy...3210'])
        self.assertNotIn(secret_key, str(snap))


class SuperAdminLandingFinanceSyncTests(TestCase):
    def test_historical_finance_ledger_calculations_and_chronology(self):
        from portal.services.mustdhiya_proof_catalog import get_historical_finance_ledger

        all_ledger = get_historical_finance_ledger('all')
        self.assertEqual(all_ledger['totals']['verified_project_cash_in'], 55545978)
        self.assertEqual(all_ledger['totals']['verified_infra_outlay'], 7506641)
        self.assertEqual(all_ledger['totals']['verified_gross_flow'], 63052619)

        ms = all_ledger['monthly_series']
        self.assertEqual(ms['labels'], ['Agu 2025', 'Des 2025', 'Jan 2026', 'Feb 2026', 'Mar 2026'])
        self.assertEqual(ms['project_income'], [16125000, 33920978, 2000000, 2500000, 1000000])
        self.assertEqual(ms['infra_outlay'], [0, 0, 0, 0, 7506641])

        by_year = {row['year']: row for row in all_ledger['yearly_summary']}
        self.assertEqual(by_year['2025']['income_total'], 50045978)
        self.assertEqual(by_year['2026']['income_total'], 5500000)
        self.assertEqual(by_year['2026']['infra_total'], 7506641)

        # Confirmation rows (amount=0) never double-counted even when filtered to 2025
        y2025 = get_historical_finance_ledger('2025')
        self.assertEqual(y2025['filtered_totals']['income'], 50045978)
        self.assertEqual(y2025['filtered_totals']['infra'], 0)
        self.assertTrue(all(row['year'] == '2025' for row in y2025['entries']))

    def test_super_admin_finance_tab_year_filter_csv_and_executive_report(self):
        import re
        from portal.models import TenantBillingRecord

        sa, owner = _make_users()
        tenant = Tenant.objects.first()
        TenantBillingRecord.objects.create(
            tenant=tenant,
            billing_period='Maret 2026',
            monthly_revenue=3500000,
            setup_fee_paid=1000000,
            notes='Retainer Maret Uji',
            created_by=sa,
        )

        # Non-SUPER_ADMIN blocked on finance CSV export
        self.client.force_login(owner)
        self.assertEqual(self.client.get('/dashboard/super-admin/finance/export-csv/').status_code, 403)

        self.client.force_login(sa)

        # Filter 2025
        resp_2025 = self.client.get('/dashboard/super-admin/?tab=finance&finance_year=2025')
        self.assertEqual(resp_2025.status_code, 200)
        html_2025 = resp_2025.content.decode('utf-8')
        for expected in ('20 Agu 2025', '12 Des 2025', '24 Des 2025', 'Rp 50.045.978', 'Rp 55.545.978'):
            self.assertIn(expected, html_2025)
        self.assertNotIn('05 Mar 2026', html_2025)
        self.assertNotIn('20 Jan 2026', html_2025)

        # Filter 2026
        resp_2026 = self.client.get('/dashboard/super-admin/?tab=finance&finance_year=2026')
        self.assertEqual(resp_2026.status_code, 200)
        html_2026 = resp_2026.content.decode('utf-8')
        for expected in ('20 Jan 2026', '25 Feb 2026', '03 Mar 2026', '05 Mar 2026', 'Rp 5.500.000', 'Rp 7.506.641'):
            self.assertIn(expected, html_2026)
        self.assertNotIn('12 Des 2025', html_2026)

        # Chart billing_trend merges 2025/2026 project income + portal billing
        analytics = resp_2026.context['analytics_payload']
        bt = analytics['billing_trend']
        self.assertIn('Agu 2025', bt['labels'])
        self.assertIn('Mar 2026', bt['labels'])
        mar_idx = bt['labels'].index('Mar 2026')
        self.assertEqual(bt['project_income'][mar_idx], 1000000)
        self.assertEqual(bt['monthly'][mar_idx], 3500000)
        self.assertEqual(bt['infra'][mar_idx], 7506641)

        # CSV export finance
        resp_csv = self.client.get('/dashboard/super-admin/finance/export-csv/?finance_year=all')
        self.assertEqual(resp_csv.status_code, 200)
        self.assertIn('text/csv', resp_csv['Content-Type'])
        csv_body = resp_csv.content.decode('utf-8-sig')
        for marker in ('2025-08-20', '14625000', '2026-03-03', '7506641', 'Retainer Maret Uji'):
            self.assertIn(marker, csv_body)

        # Executive Report PDF print includes 2025/2026 historical totals and zero emoji
        resp_rep = self.client.get('/dashboard/super-admin/executive-report/print/')
        self.assertEqual(resp_rep.status_code, 200)
        rep_html = resp_rep.content.decode('utf-8')
        for marker in ('Rp 55.545.978', 'Rp 50.045.978', 'Rp 5.500.000', 'Rp 7.506.641', '20 Agu 2025', '05 Mar 2026'):
            self.assertIn(marker, rep_html)
        emoji_re = re.compile(
            '[\U0001F300-\U0001FAFF\U00002702-\U000027B0\U000024C2-\U0001F251]+',
            flags=re.UNICODE,
        )
        self.assertIsNone(emoji_re.search(html_2026))
        self.assertIsNone(emoji_re.search(rep_html))
