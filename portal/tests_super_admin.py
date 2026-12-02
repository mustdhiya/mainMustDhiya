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
