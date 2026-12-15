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
