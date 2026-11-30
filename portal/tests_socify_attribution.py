import hashlib
import hmac
import json
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from .models import (
    AttributionEvent,
    ContentItem,
    ContentMetricsSnapshot,
    OmnichannelCSConfig,
    Tenant,
    UserProfile,
    WhatsAppLead,
)
from .seed_data import ensure_seed_data
from .services.socify_attribution import (
    compute_content_roi,
    compute_tenant_attribution_summary,
    record_attribution_event,
    record_shortlink_click,
    resolve_safe_redirect_url,
)


def _sign_hmac(secret: str, raw_body: bytes, *, prefix: bool = False) -> str:
    digest = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
    return f"sha256={digest}" if prefix else digest


class SocifyShortlinkRedirectTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.tenant_est = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.tenant_inactive = Tenant.objects.create(
            company_name='Klinik Nonaktif',
            slug='klinik-nonaktif-shortlink',
            package=self.tenant_est.package,
            is_active=False,
        )
        self.content_target = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            title='Promo Facial',
            hook_text='3 kesalahan skincare malam',
            status='published',
            post_url='https://instagram.com/p/demo123',
            target_url='https://klinikestetikaborneo.id/konsultasi?src=ig',
            utm_code='soc-est-target-01',
        )
        self.content_post_only = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='tiktok',
            content_pillar='studi_kasus',
            format='short',
            title='Testimoni Pasien',
            hook_text='Hasil treatment minggu ke-2',
            status='published',
            post_url='https://www.tiktok.com/@borneo/video/999',
            target_url='',
            utm_code='soc-est-post-02',
        )
        self.content_fallback = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='youtube',
            content_pillar='hard_sell',
            format='video',
            title='Tanpa URL',
            hook_text='Konsultasi gratis hari ini',
            status='published',
            post_url='',
            target_url='',
            utm_code='soc-est-fallback-03',
        )

    def test_shortlink_redirects_to_target_url_and_records_click_event(self):
        url = reverse('portal:socify_shortlink_redirect', kwargs={'utm_code': self.content_target.utm_code})
        self.assertEqual(url, '/r/soc-est-target-01/')

        resp = self.client.get(
            url + '?fbclid=abc123',
            HTTP_USER_AGENT='SocifyTestAgent/1.0',
            HTTP_REFERER='https://instagram.com/',
        )
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], 'https://klinikestetikaborneo.id/konsultasi?src=ig')

        event = AttributionEvent.objects.get(content=self.content_target, event_type='click')
        self.assertEqual(event.tenant_id, self.tenant_est.id)
        self.assertEqual(event.source_channel, 'socify_shortlink')
        self.assertEqual(event.deal_value, Decimal('0.00'))
        self.assertEqual(event.metadata_json.get('redirect_url'), 'https://klinikestetikaborneo.id/konsultasi?src=ig')
        self.assertEqual(event.metadata_json.get('user_agent'), 'SocifyTestAgent/1.0')
        self.assertEqual(event.metadata_json.get('referer'), 'https://instagram.com/')
        self.assertEqual(event.metadata_json.get('query_params', {}).get('fbclid'), 'abc123')

    def test_shortlink_falls_back_to_post_url_then_internal_utm_root(self):
        resp_post = self.client.get(
            reverse('portal:socify_shortlink_redirect', kwargs={'utm_code': self.content_post_only.utm_code})
        )
        self.assertEqual(resp_post.status_code, 302)
        self.assertEqual(resp_post['Location'], 'https://www.tiktok.com/@borneo/video/999')

        resp_fb = self.client.get(
            reverse('portal:socify_shortlink_redirect', kwargs={'utm_code': self.content_fallback.utm_code})
        )
        self.assertEqual(resp_fb.status_code, 302)
        self.assertEqual(resp_fb['Location'], '/?utm_source=socify&utm_content=soc-est-fallback-03')

    def test_shortlink_accepts_safe_internal_relative_path(self):
        rel_item = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='linkedin',
            content_pillar='edukasi',
            format='carousel',
            hook_text='Internal path test',
            target_url='/promo/klinik?src=li',
            utm_code='soc-est-rel-04',
        )
        resp = self.client.get(reverse('portal:socify_shortlink_redirect', kwargs={'utm_code': rel_item.utm_code}))
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], '/promo/klinik?src=li')

    def test_unknown_or_inactive_tenant_utm_returns_404_with_zero_events(self):
        inactive_item = ContentItem.objects.create(
            tenant=self.tenant_inactive,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            hook_text='Inactive tenant link',
            target_url='https://example.com/ok',
            utm_code='soc-inactive-01',
        )
        before_count = AttributionEvent.objects.count()

        resp_unknown = self.client.get('/r/tidak-ada-sama-sekali/')
        self.assertEqual(resp_unknown.status_code, 404)

        resp_inactive = self.client.get(f'/r/{inactive_item.utm_code}/')
        self.assertEqual(resp_inactive.status_code, 404)

        with self.assertRaises(LookupError):
            record_shortlink_click('   ')

        self.assertEqual(AttributionEvent.objects.count(), before_count)

    def test_unsafe_redirect_vectors_are_rejected_and_fall_back_safely(self):
        unsafe_vectors = [
            'javascript:alert(1)',
            'data:text/html,<script>alert(1)</script>',
            'vbscript:msgbox(1)',
            '//evil.com/phish',
            '/\\evil.com/phish',
            'https://instagram.com@evil.com/login',
            'https://user:pass@evil.com/login',
            'https://evil.com\r\nSet-Cookie: hacked=1',
            'https://evil.com/\nLocation: https://phish.test',
            'https://evil.com/\x00test',
            'https://evil.com/\ttest',
        ]
        for idx, vector in enumerate(unsafe_vectors):
            item = ContentItem.objects.create(
                tenant=self.tenant_est,
                platform='instagram',
                content_pillar='edukasi',
                format='reels',
                hook_text=f'Unsafe {idx}',
                target_url=vector,
                post_url='',
                utm_code=f'soc-unsafe-{idx}',
            )
            resolved = resolve_safe_redirect_url(item)
            self.assertEqual(resolved, f'/?utm_source=socify&utm_content=soc-unsafe-{idx}')

            resp = self.client.get(f'/r/{item.utm_code}/')
            self.assertEqual(resp.status_code, 302)
            self.assertEqual(resp['Location'], f'/?utm_source=socify&utm_content=soc-unsafe-{idx}')


class SocifyAttributionWebhookAuthAndValidationTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.tenant_est = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.tenant_dental = Tenant.objects.get(slug='borneo-dental-multi-branch')
        self.tenant_inactive = Tenant.objects.create(
            company_name='Tenant Nonaktif Webhook',
            slug='tenant-nonaktif-wh',
            package=self.tenant_est.package,
            is_active=False,
        )

        self.spoc = User.objects.get(username='fitri_spoc')
        self.owner_est = User.objects.get(username='dr_hendra')
        self.owner_dental = User.objects.get(username='drg_maya')
        self.creative = User.objects.get(username='creative_lead')
        self.tech = User.objects.get(username='tech_lead')

        self.unbound_owner = User.objects.create_user(username='unbound_attr_owner', password='pw')
        UserProfile.objects.create(user=self.unbound_owner, role='OWNER', tenant=None)

        self.inactive_owner = User.objects.create_user(username='inactive_attr_owner', password='pw')
        UserProfile.objects.create(user=self.inactive_owner, role='OWNER', tenant=self.tenant_inactive)

        self.content_est = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            title='Konten Estetika',
            hook_text='Rahasia glowing aman',
            utm_code='soc-est-wh-01',
        )
        self.content_dental = ContentItem.objects.create(
            tenant=self.tenant_dental,
            platform='tiktok',
            content_pillar='studi_kasus',
            format='short',
            title='Konten Dental',
            hook_text='Scaling tanpa ngilu',
            utm_code='soc-den-wh-01',
        )
        self.content_inactive = ContentItem.objects.create(
            tenant=self.tenant_inactive,
            platform='youtube',
            content_pillar='hard_sell',
            format='video',
            title='Konten Nonaktif',
            hook_text='Tidak aktif',
            utm_code='soc-inact-wh-01',
        )
        self.webhook_url = reverse('portal:api_socify_attribution_webhook')

    def test_unauthenticated_and_incomplete_hmac_headers_return_401_403_404(self):
        payload = json.dumps({'content_id': self.content_est.id, 'event_type': 'wa_lead'}).encode('utf-8')

        # Unauthenticated, no headers -> 401
        r_unauth = self.client.post(self.webhook_url, data=payload, content_type='application/json')
        self.assertEqual(r_unauth.status_code, 401)

        # Missing signature -> 401
        r_no_sig = self.client.post(
            self.webhook_url,
            data=payload,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_est.slug,
        )
        self.assertEqual(r_no_sig.status_code, 401)

        # Signature present without tenant slug or api key -> 401
        r_no_tenant = self.client.post(
            self.webhook_url,
            data=payload,
            content_type='application/json',
            HTTP_X_MDT_SIGNATURE='deadbeef',
        )
        self.assertEqual(r_no_tenant.status_code, 401)

        # Unknown or inactive tenant slug -> 404
        r_unknown_slug = self.client.post(
            self.webhook_url,
            data=payload,
            content_type='application/json',
            HTTP_X_TENANT_SLUG='slug-tidak-ada',
            HTTP_X_MDT_SIGNATURE='deadbeef',
        )
        self.assertEqual(r_unknown_slug.status_code, 404)

        r_inactive_slug = self.client.post(
            self.webhook_url,
            data=payload,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_inactive.slug,
            HTTP_X_MDT_SIGNATURE='deadbeef',
        )
        self.assertEqual(r_inactive_slug.status_code, 404)

        # Mismatched API key -> 403
        r_bad_key_with_slug = self.client.post(
            self.webhook_url,
            data=payload,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_est.slug,
            HTTP_X_TENANT_API_KEY='mdt_salah',
            HTTP_X_MDT_SIGNATURE=_sign_hmac(self.tenant_est.webhook_secret, payload),
        )
        self.assertEqual(r_bad_key_with_slug.status_code, 403)

        r_bad_key_only = self.client.post(
            self.webhook_url,
            data=payload,
            content_type='application/json',
            HTTP_X_TENANT_API_KEY='mdt_salah',
            HTTP_X_MDT_SIGNATURE='deadbeef',
        )
        self.assertEqual(r_bad_key_only.status_code, 403)

    def test_forged_hmac_fails_closed_even_when_session_logged_in(self):
        self.client.force_login(self.owner_est)
        raw_body = json.dumps({
            'content_id': self.content_est.id,
            'event_type': 'wa_lead',
            'lead_phone': '08123456789',
        }).encode('utf-8')

        resp = self.client.post(
            self.webhook_url,
            data=raw_body,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_est.slug,
            HTTP_X_MDT_SIGNATURE='forged-signature-000',
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(AttributionEvent.objects.filter(content=self.content_est).count(), 0)

    def test_empty_webhook_secret_fails_closed_with_403(self):
        Tenant.objects.filter(pk=self.tenant_est.pk).update(webhook_secret='')
        OmnichannelCSConfig.objects.filter(tenant=self.tenant_est, channel='WHATSAPP').update(webhook_secret='')
        raw_body = json.dumps({'content_id': self.content_est.id, 'event_type': 'wa_lead'}).encode('utf-8')

        resp = self.client.post(
            self.webhook_url,
            data=raw_body,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_est.slug,
            HTTP_X_MDT_SIGNATURE=_sign_hmac('', raw_body),
        )
        self.assertEqual(resp.status_code, 403)

    def test_valid_hmac_raw_and_sha256_prefix_and_api_key_only(self):
        # 1. Raw hex via X-Tenant-Slug
        body_1 = json.dumps({
            'content_id': self.content_est.id,
            'event_type': 'wa_lead',
            'lead_phone': '0812-1111-2222',
            'lead_name': 'Sari',
            'metadata': {'campaign': 'ig-oct'},
        }).encode('utf-8')
        resp_1 = self.client.post(
            self.webhook_url,
            data=body_1,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_est.slug,
            HTTP_X_MDT_SIGNATURE=_sign_hmac(self.tenant_est.webhook_secret, body_1, prefix=False),
        )
        self.assertEqual(resp_1.status_code, 201)
        data_1 = resp_1.json()
        self.assertTrue(data_1['ok'])
        self.assertEqual(data_1['event']['lead_phone'], '6281211112222')
        self.assertIsNotNone(data_1['event']['wa_lead_id'])

        # 2. sha256= prefix via X-Tenant-API-Key only
        body_2 = json.dumps({
            'utm_code': self.content_est.utm_code,
            'event_type': 'closed_won',
            'lead_phone': '+62 812-1111-2222',
            'deal_value': '2500000.50',
        }).encode('utf-8')
        resp_2 = self.client.post(
            self.webhook_url,
            data=body_2,
            content_type='application/json',
            HTTP_X_TENANT_API_KEY=self.tenant_est.api_key,
            HTTP_X_MDT_SIGNATURE=_sign_hmac(self.tenant_est.webhook_secret, body_2, prefix=True),
        )
        self.assertEqual(resp_2.status_code, 201)
        data_2 = resp_2.json()
        self.assertEqual(data_2['event']['deal_value'], 2500000.5)
        self.assertEqual(data_2['event']['wa_lead_id'], data_1['event']['wa_lead_id'])

    def test_hmac_falls_back_to_whatsapp_config_secret_when_tenant_secret_empty(self):
        Tenant.objects.filter(pk=self.tenant_est.pk).update(webhook_secret='')
        OmnichannelCSConfig.objects.update_or_create(
            tenant=self.tenant_est,
            channel='WHATSAPP',
            defaults={'webhook_secret': 'wa-fallback-secret-999', 'is_active': True},
        )
        body = json.dumps({'content_id': self.content_est.id, 'event_type': 'meeting_booked'}).encode('utf-8')
        resp = self.client.post(
            self.webhook_url,
            data=body,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_est.slug,
            HTTP_X_MDT_SIGNATURE=_sign_hmac('wa-fallback-secret-999', body, prefix=True),
        )
        self.assertEqual(resp.status_code, 201)

    def test_csrf_enforced_for_session_but_exempt_for_anonymous_hmac(self):
        csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.owner_est)
        resp_session_no_csrf = csrf_client.post(
            self.webhook_url,
            data={'content_id': self.content_est.id, 'event_type': 'wa_lead'},
            format='json',
        )
        self.assertEqual(resp_session_no_csrf.status_code, 403)

        anon_csrf_client = APIClient(enforce_csrf_checks=True)
        raw_body = json.dumps({'content_id': self.content_est.id, 'event_type': 'wa_lead'}).encode('utf-8')
        resp_hmac = anon_csrf_client.post(
            self.webhook_url,
            data=raw_body,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_est.slug,
            HTTP_X_MDT_SIGNATURE=_sign_hmac(self.tenant_est.webhook_secret, raw_body),
        )
        self.assertEqual(resp_hmac.status_code, 201)

    def test_rbac_session_auth_and_cross_tenant_spoofing_protection(self):
        api = APIClient()

        # Forbidden roles -> 403
        for user in (self.creative, self.tech, self.unbound_owner, self.inactive_owner):
            api.force_authenticate(user=user)
            resp = api.post(
                self.webhook_url,
                data={'content_id': self.content_est.id, 'event_type': 'wa_lead'},
                format='json',
            )
            self.assertEqual(resp.status_code, 403, f"Expected 403 for {user.username}")

        # Owner same-tenant -> 201
        api.force_authenticate(user=self.owner_est)
        resp_ok = api.post(
            self.webhook_url,
            data={'content_id': self.content_est.id, 'event_type': 'meeting_booked'},
            format='json',
        )
        self.assertEqual(resp_ok.status_code, 201)

        # Owner cross-tenant content_id -> 403
        resp_cross_content = api.post(
            self.webhook_url,
            data={'content_id': self.content_dental.id, 'event_type': 'wa_lead'},
            format='json',
        )
        self.assertEqual(resp_cross_content.status_code, 403)

        # Owner spoofing ?tenant= or body tenant_slug / tenant -> 403
        resp_spoof_query = api.post(
            f"{self.webhook_url}?tenant={self.tenant_dental.slug}",
            data={'content_id': self.content_est.id, 'event_type': 'wa_lead'},
            format='json',
        )
        self.assertEqual(resp_spoof_query.status_code, 403)

        resp_spoof_body_slug = api.post(
            self.webhook_url,
            data={
                'tenant_slug': self.tenant_dental.slug,
                'content_id': self.content_est.id,
                'event_type': 'wa_lead',
            },
            format='json',
        )
        self.assertEqual(resp_spoof_body_slug.status_code, 403)

        resp_spoof_body_id = api.post(
            self.webhook_url,
            data={
                'tenant': str(self.tenant_dental.id),
                'content_id': self.content_est.id,
                'event_type': 'wa_lead',
            },
            format='json',
        )
        self.assertEqual(resp_spoof_body_id.status_code, 403)

        # SPOC_ADMIN can post for any active tenant (inferred or explicit ?tenant=)
        api.force_authenticate(user=self.spoc)
        resp_spoc_inferred = api.post(
            self.webhook_url,
            data={'utm_code': self.content_dental.utm_code, 'event_type': 'wa_lead'},
            format='json',
        )
        self.assertEqual(resp_spoc_inferred.status_code, 201)
        self.assertEqual(resp_spoc_inferred.json()['event']['tenant_slug'], self.tenant_dental.slug)

        # SPOC_ADMIN posting to inactive tenant content -> 403
        resp_spoc_inactive = api.post(
            self.webhook_url,
            data={'content_id': self.content_inactive.id, 'event_type': 'wa_lead'},
            format='json',
        )
        self.assertEqual(resp_spoc_inactive.status_code, 403)

    def test_payload_validation_errors_return_400_or_404(self):
        api = APIClient()
        api.force_authenticate(user=self.spoc)

        bad_400_payloads = [
            ['not', 'a', 'dict'],
            {'event_type': 'wa_lead'},  # missing content_id & utm_code
            {'content_id': True, 'event_type': 'wa_lead'},
            {'content_id': 'abc', 'event_type': 'wa_lead'},
            {'content_id': self.content_est.id, 'utm_code': self.content_dental.utm_code, 'event_type': 'wa_lead'},
            {'content_id': self.content_est.id, 'event_type': 'invalid_stage'},
            {'content_id': self.content_est.id, 'event_type': 'closed_won', 'deal_value': -100},
            {'content_id': self.content_est.id, 'event_type': 'closed_won', 'deal_value': 'NaN'},
            {'content_id': self.content_est.id, 'event_type': 'closed_won', 'deal_value': True},
            {'content_id': self.content_est.id, 'event_type': 'closed_won', 'deal_value': '10000000000000.00'},
            {'content_id': self.content_est.id, 'event_type': 'wa_lead', 'metadata': ['invalid']},
            {'content_id': self.content_est.id, 'event_type': 'wa_lead', 'occurred_at': 'not-a-datetime'},
        ]
        for bad in bad_400_payloads:
            resp = api.post(self.webhook_url, data=bad, format='json')
            self.assertEqual(resp.status_code, 400, f"Expected 400 for payload {bad!r}, got {resp.status_code}")

        resp_missing_cid = api.post(
            self.webhook_url,
            data={'content_id': 9999999, 'event_type': 'wa_lead'},
            format='json',
        )
        self.assertEqual(resp_missing_cid.status_code, 404)

        resp_missing_utm = api.post(
            self.webhook_url,
            data={'utm_code': 'tidak-ada-utm', 'event_type': 'wa_lead'},
            format='json',
        )
        self.assertEqual(resp_missing_utm.status_code, 404)


class SocifyWhatsAppLeadCorrelationTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.tenant_est = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.tenant_dental = Tenant.objects.get(slug='borneo-dental-multi-branch')
        self.content_est = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            hook_text='Hook korelasi WA',
            utm_code='soc-est-wa-corr',
        )
        self.content_dental = ContentItem.objects.create(
            tenant=self.tenant_dental,
            platform='tiktok',
            content_pillar='hard_sell',
            format='short',
            hook_text='Hook tenant lain',
            utm_code='soc-den-wa-corr',
        )

    def test_whatsapp_lead_upsert_normalization_and_monotonic_promotion(self):
        t1 = timezone.now() - timedelta(hours=3)
        t2 = timezone.now() - timedelta(hours=2)
        t3 = timezone.now() - timedelta(hours=1)

        # Pre-existing lead with custom metadata
        existing = WhatsAppLead.objects.create(
            tenant=self.tenant_est,
            phone_number='6281234567890',
            display_name='Rina Awal',
            funnel_status='MENJAWAB',
            lead_metadata={'source_note': 'existing-note'},
        )

        # 1. wa_lead -> TERTARIK
        ev1 = record_attribution_event(
            self.tenant_est,
            {
                'content_id': self.content_est.id,
                'event_type': 'wa_lead',
                'lead_phone': '0812-3456-7890',
                'occurred_at': t1.isoformat(),
            },
        )
        existing.refresh_from_db()
        self.assertEqual(ev1.wa_lead_id, existing.id)
        self.assertEqual(existing.funnel_status, 'TERTARIK')
        self.assertEqual(existing.lead_metadata.get('source_note'), 'existing-note')
        self.assertEqual(existing.lead_metadata.get('socify_utm_code'), self.content_est.utm_code)
        self.assertEqual(existing.lead_metadata.get('socify_content_id'), self.content_est.id)
        self.assertEqual(existing.lead_metadata.get('socify_platform'), 'instagram')

        # 2. meeting_booked -> SANGAT_TERTARIK
        record_attribution_event(
            self.tenant_est,
            {
                'utm_code': self.content_est.utm_code,
                'event_type': 'meeting_booked',
                'lead_phone': '+62 812 3456 7890',
                'lead_name': 'Rina Updated',
                'occurred_at': t2.isoformat(),
            },
        )
        existing.refresh_from_db()
        self.assertEqual(existing.funnel_status, 'SANGAT_TERTARIK')
        self.assertEqual(existing.display_name, 'Rina Updated')

        # 3. closed_won -> CLOSING + verified_closing_at == t3
        record_attribution_event(
            self.tenant_est,
            {
                'content_id': self.content_est.id,
                'event_type': 'closed_won',
                'lead_phone': '81234567890',
                'deal_value': 3500000,
                'occurred_at': t3.isoformat(),
            },
        )
        existing.refresh_from_db()
        self.assertEqual(existing.funnel_status, 'CLOSING')
        self.assertEqual(existing.verified_closing_at, t3)

        # 4. Subsequent wa_lead does NOT downgrade CLOSING
        record_attribution_event(
            self.tenant_est,
            {
                'content_id': self.content_est.id,
                'event_type': 'wa_lead',
                'lead_phone': '081234567890',
            },
        )
        existing.refresh_from_db()
        self.assertEqual(existing.funnel_status, 'CLOSING')
        self.assertEqual(existing.verified_closing_at, t3)

    def test_click_or_empty_digits_phone_does_not_create_whatsapp_lead(self):
        before_leads = WhatsAppLead.objects.count()
        ev_click = record_attribution_event(
            self.tenant_est,
            {
                'content_id': self.content_est.id,
                'event_type': 'click',
                'lead_phone': '081299988877',
            },
        )
        self.assertIsNone(ev_click.wa_lead)

        ev_no_digits = record_attribution_event(
            self.tenant_est,
            {
                'content_id': self.content_est.id,
                'event_type': 'wa_lead',
                'lead_phone': '---',
            },
        )
        self.assertIsNone(ev_no_digits.wa_lead)
        self.assertEqual(WhatsAppLead.objects.count(), before_leads)

    def test_attribution_event_full_clean_blocks_cross_tenant_model_mismatch(self):
        bad_event = AttributionEvent(
            tenant=self.tenant_est,
            content=self.content_dental,
            event_type='wa_lead',
        )
        with self.assertRaises(ValidationError):
            bad_event.full_clean()


class SocifyAttributionROISummaryTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.tenant_est = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.tenant_dental = Tenant.objects.get(slug='borneo-dental-multi-branch')
        self.tenant_empty = Tenant.objects.create(
            company_name='Klinik Kosong',
            slug='klinik-kosong-roi',
            package=self.tenant_est.package,
            is_active=True,
        )

        self.spoc = User.objects.get(username='fitri_spoc')
        self.owner_est = User.objects.get(username='dr_hendra')
        self.owner_dental = User.objects.get(username='drg_maya')
        self.creative = User.objects.get(username='creative_lead')
        self.tech = User.objects.get(username='tech_lead')
        self.summary_url = reverse('portal:api_socify_attribution_summary')

    def test_exact_roi_formula_uses_latest_snapshot_and_handles_zero_views_zero_leads(self):
        now = timezone.now()

        # Content A: multiple snapshots (latest must win, NOT sum)
        content_a = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            title='Konten Full Funnel',
            hook_text='Hook A',
            utm_code='soc-roi-a',
        )
        ContentMetricsSnapshot.objects.create(
            content=content_a,
            recorded_at=now - timedelta(days=6),
            views=500,
            likes=20,
            comments=5,
            shares=2,
            saves=3,
        )
        ContentMetricsSnapshot.objects.create(
            content=content_a,
            recorded_at=now - timedelta(days=1),
            views=1000,
            likes=60,
            comments=20,
            shares=10,
            saves=10,
        )  # engagement = 100 -> engagement_rate = 10.0%
        record_attribution_event(self.tenant_est, {'content_id': content_a.id, 'event_type': 'click'})
        record_attribution_event(self.tenant_est, {'content_id': content_a.id, 'event_type': 'click'})
        record_attribution_event(self.tenant_est, {'content_id': content_a.id, 'event_type': 'wa_lead'})
        record_attribution_event(self.tenant_est, {'content_id': content_a.id, 'event_type': 'wa_lead'})
        record_attribution_event(self.tenant_est, {'content_id': content_a.id, 'event_type': 'meeting_booked'})
        record_attribution_event(
            self.tenant_est,
            {'content_id': content_a.id, 'event_type': 'closed_won', 'deal_value': '1500000.00'},
        )
        # leads = 3, closings = 1, views = 1000, engagement = 100
        # eng_rate = 10.0 -> min(100, 20.0)*0.25 = 5.0
        # lead_component = min(100, (3/1000)*1000)*0.35 = 3.0*0.35 = 1.05
        # closing_rate = (1/3)*100 = 33.3333... -> *0.40 = 13.3333...
        # roi_score = round(5.0 + 1.05 + 13.333333..., 2) = 19.38
        roi_a = compute_content_roi(content_a)
        self.assertEqual(roi_a['views'], 1000)
        self.assertEqual(roi_a['engagement'], 100)
        self.assertEqual(roi_a['clicks'], 2)
        self.assertEqual(roi_a['leads'], 3)
        self.assertEqual(roi_a['closings'], 1)
        self.assertEqual(roi_a['engagement_rate_pct'], 10.0)
        self.assertEqual(roi_a['lead_conversion_rate_pct'], 0.3)
        self.assertEqual(roi_a['closing_rate_pct'], 33.33)
        self.assertEqual(roi_a['roi_score'], 19.38)
        self.assertEqual(roi_a['total_deal_value'], 1500000.0)

        # Content B: 0 views, 0 leads, 1 direct closed_won -> closings * 25.0 = 25.0
        content_b = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='tiktok',
            content_pillar='hard_sell',
            format='short',
            title='Konten Zero Views Direct Closing',
            hook_text='Hook B',
            utm_code='soc-roi-b',
        )
        record_attribution_event(
            self.tenant_est,
            {'content_id': content_b.id, 'event_type': 'closed_won', 'deal_value': '500000.25'},
        )
        roi_b = compute_content_roi(content_b)
        self.assertEqual(roi_b['views'], 0)
        self.assertEqual(roi_b['leads'], 0)
        self.assertEqual(roi_b['closings'], 1)
        self.assertEqual(roi_b['roi_score'], 25.0)
        self.assertEqual(roi_b['total_deal_value'], 500000.25)

        summary = compute_tenant_attribution_summary(self.tenant_est)
        # Ensure pure JSON-serializable output (no Decimal objects)
        serialized = json.dumps(summary)
        self.assertIn('soc-roi-b', serialized)
        # Sorted by (-roi_score, ...) so B (25.0) ranks before A (19.38)
        self.assertEqual(summary['contents'][0]['content_id'], content_b.id)
        self.assertEqual(summary['contents'][1]['content_id'], content_a.id)
        self.assertEqual(summary['totals']['total_deal_value'], 2000000.25)
        self.assertEqual(summary['totals']['closed_won'], 2)

    def test_empty_tenant_summary_returns_zeroes_and_empty_lists(self):
        summary = compute_tenant_attribution_summary(self.tenant_empty)
        json.dumps(summary)
        self.assertEqual(summary['totals']['content_count'], 0)
        self.assertEqual(summary['totals']['views'], 0)
        self.assertEqual(summary['totals']['roi_score'], 0.0)
        self.assertEqual(summary['totals']['total_deal_value'], 0.0)
        self.assertEqual(summary['contents'], [])
        self.assertEqual(summary['recent_events'], [])

    def test_summary_api_rbac_and_multi_tenant_isolation(self):
        item_est = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            title='Est Only',
            hook_text='Est Hook',
            utm_code='soc-sum-est',
        )
        item_den = ContentItem.objects.create(
            tenant=self.tenant_dental,
            platform='youtube',
            content_pillar='studi_kasus',
            format='video',
            title='Dental Only',
            hook_text='Dental Hook',
            utm_code='soc-sum-den',
        )
        record_attribution_event(
            self.tenant_est,
            {'content_id': item_est.id, 'event_type': 'closed_won', 'deal_value': '1000000'},
        )
        record_attribution_event(
            self.tenant_dental,
            {'content_id': item_den.id, 'event_type': 'closed_won', 'deal_value': '9000000'},
        )

        api = APIClient()

        # Unauthenticated -> 401/403
        r_unauth = api.get(self.summary_url)
        self.assertIn(r_unauth.status_code, (401, 403))

        # CREATIVE_LEAD & TECH_LEAD -> 403
        for denied_user in (self.creative, self.tech):
            api.force_authenticate(user=denied_user)
            r_denied = api.get(self.summary_url)
            self.assertEqual(r_denied.status_code, 403)

        # OWNER sees only own tenant & gets 403 on ?tenant=other or ?tenant=unknown
        api.force_authenticate(user=self.owner_est)
        r_owner = api.get(self.summary_url)
        self.assertEqual(r_owner.status_code, 200)
        owner_data = r_owner.json()
        self.assertEqual(owner_data['tenant_slug'], self.tenant_est.slug)
        self.assertEqual([c['content_id'] for c in owner_data['contents']], [item_est.id])
        self.assertEqual(owner_data['totals']['total_deal_value'], 1000000.0)

        self.assertEqual(api.get(f"{self.summary_url}?tenant={self.tenant_dental.slug}").status_code, 403)
        self.assertEqual(api.get(f"{self.summary_url}?tenant=tidak-ada").status_code, 403)

        # SPOC_ADMIN can query ?tenant=<slug> and gets 404 on unknown
        api.force_authenticate(user=self.spoc)
        r_spoc_den = api.get(f"{self.summary_url}?tenant={self.tenant_dental.slug}")
        self.assertEqual(r_spoc_den.status_code, 200)
        den_data = r_spoc_den.json()
        self.assertEqual(den_data['tenant_slug'], self.tenant_dental.slug)
        self.assertEqual([c['content_id'] for c in den_data['contents']], [item_den.id])
        self.assertEqual(den_data['totals']['total_deal_value'], 9000000.0)

        self.assertEqual(api.get(f"{self.summary_url}?tenant=tidak-ada").status_code, 404)
