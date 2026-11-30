from datetime import datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch
import warnings

from django.contrib import admin
from django.contrib.auth.models import AnonymousUser, User
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from .admin import ContentItemAdmin, ContentMetricsSnapshotInline
from .models import (
    AttributionEvent,
    BrandInsightMemory,
    ContentItem,
    ContentMetricsSnapshot,
    Tenant,
    UserProfile,
    WhatsAppLead,
)
from .permissions import is_spoc_admin, resolve_socify_tenant
from .seed_data import ensure_seed_data


class SocifyModelAndAdminTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.tenant_est = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.tenant_dental = Tenant.objects.get(slug='borneo-dental-multi-branch')
        self.spoc_user = User.objects.get(username='fitri_spoc')

    def test_content_item_choices_display_title_and_str(self):
        long_hook = 'H' * 100
        item_no_title = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            hook_text=long_hook,
            status='idea',
            created_by=self.spoc_user,
        )
        self.assertEqual(item_no_title.display_title, 'H' * 80)
        self.assertIn('[klinik-estetika-borneo]', str(item_no_title))
        self.assertIn(item_no_title.utm_code, str(item_no_title))

        combos = [
            ('tiktok', 'studi_kasus', 'short', 'scripting'),
            ('youtube', 'hard_sell', 'video', 'production'),
            ('linkedin', 'edukasi', 'carousel', 'approval'),
            ('instagram', 'hard_sell', 'reels', 'published'),
        ]
        for idx, (platform, pillar, fmt, status) in enumerate(combos, start=1):
            item = ContentItem.objects.create(
                tenant=self.tenant_est,
                platform=platform,
                content_pillar=pillar,
                format=fmt,
                title=f'Judul Konten {idx}',
                hook_text=f'Hook {idx}',
                status=status,
            )
            self.assertEqual(item.display_title, f'Judul Konten {idx}')
            self.assertEqual(item.platform, platform)
            self.assertEqual(item.content_pillar, pillar)
            self.assertEqual(item.format, fmt)
            self.assertEqual(item.status, status)

    def test_utm_code_auto_generation_uniqueness_and_collision_retry(self):
        item1 = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            hook_text='Hook pertama unik',
        )
        self.assertTrue(item1.utm_code.startswith('soc-klinik-estet-'))
        original_utm = item1.utm_code

        item1.title = 'Updated Title'
        item1.save()
        item1.refresh_from_db()
        self.assertEqual(item1.utm_code, original_utm)

        # Explicit duplicate raises IntegrityError
        ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='tiktok',
            content_pillar='hard_sell',
            format='short',
            hook_text='Hook explicit',
            utm_code='custom-utm-001',
        )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                ContentItem.objects.create(
                    tenant=self.tenant_est,
                    platform='tiktok',
                    content_pillar='hard_sell',
                    format='short',
                    hook_text='Hook duplicate',
                    utm_code='custom-utm-001',
                )

        # Collision retry test using mock uuid4
        existing_hex = original_utm.split('-')[-1]
        fresh_hex = 'deadbeef'
        with patch(
            'portal.models.uuid.uuid4',
            side_effect=[SimpleNamespace(hex=existing_hex), SimpleNamespace(hex=fresh_hex)],
        ):
            item_retry = ContentItem.objects.create(
                tenant=self.tenant_est,
                platform='youtube',
                content_pillar='studi_kasus',
                format='video',
                hook_text='Hook retry collision',
            )
        self.assertNotEqual(item_retry.utm_code, original_utm)
        self.assertTrue(item_retry.utm_code.endswith(fresh_hex))

    def test_snapshot_multi_timestamp_day_offset_and_edge_cases(self):
        pub_time = timezone.now() - timedelta(days=35)
        content = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            hook_text='Hook time-series',
            status='published',
            published_at=pub_time,
        )
        s30 = ContentMetricsSnapshot.objects.create(
            content=content,
            recorded_at=pub_time + timedelta(days=30),
            views=10000,
            likes=500,
            comments=80,
            shares=120,
            saves=300,
            extraction_source='ai_screenrecord',
        )
        s1 = ContentMetricsSnapshot.objects.create(
            content=content,
            recorded_at=pub_time + timedelta(days=1),
            views=1200,
            likes=100,
            comments=10,
            shares=5,
            saves=25,
            extraction_source='ai_screenshot',
            raw_ai_json=None,
        )
        s7 = ContentMetricsSnapshot.objects.create(
            content=content,
            recorded_at=pub_time + timedelta(days=7),
            views=0,
            likes=0,
            comments=0,
            shares=0,
            saves=0,
            extraction_source='manual',
        )

        ordered = list(content.snapshots.all())
        self.assertEqual([s.id for s in ordered], [s1.id, s7.id, s30.id])
        self.assertEqual([s.day_offset for s in ordered], [1, 7, 30])
        self.assertEqual([s.day_label for s in ordered], ['H+1', 'H+7', 'H+30'])
        self.assertEqual(s1.engagement_total, 140)
        self.assertEqual(s1.raw_ai_json, {})
        self.assertEqual(s30.engagement_total, 1000)
        self.assertEqual(s30.engagement_rate_pct, 10.0)
        self.assertEqual(s7.engagement_rate_pct, 0.0)

        # Pre-publish snapshot clamps day_offset to 0, and naive datetime is handled safely
        naive_pre = datetime(2020, 1, 1, 10, 0, 0)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', RuntimeWarning)
            s_pre = ContentMetricsSnapshot.objects.create(
                content=content,
                recorded_at=naive_pre,
                views=10,
            )
        self.assertEqual(s_pre.day_offset, 0)
        self.assertEqual(s_pre.day_label, 'H+0')

    def test_snapshot_day_offset_without_published_at(self):
        content = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='tiktok',
            content_pillar='edukasi',
            format='short',
            hook_text='Draft content without published_at',
            status='approval',
            published_at=None,
        )
        t0 = timezone.now() - timedelta(days=10)
        snap0 = ContentMetricsSnapshot.objects.create(content=content, recorded_at=t0, views=200)
        snap1 = ContentMetricsSnapshot.objects.create(content=content, recorded_at=t0 + timedelta(days=1), views=600)
        snap7 = ContentMetricsSnapshot.objects.create(content=content, recorded_at=t0 + timedelta(days=7), views=2500)

        self.assertEqual([snap0.day_offset, snap1.day_offset, snap7.day_offset], [0, 1, 7])
        self.assertEqual([snap0.day_label, snap1.day_label, snap7.day_label], ['H+0', 'H+1', 'H+7'])

    def test_attribution_event_wa_lead_link_and_cross_tenant_validation(self):
        content_est = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='hard_sell',
            format='reels',
            hook_text='Promo Botox Borneo',
        )
        wa_lead_est = WhatsAppLead.objects.create(
            tenant=self.tenant_est,
            phone_number='6281234560001',
            display_name='Sari Indah',
            funnel_status='TERTARIK',
        )
        wa_lead_dental = WhatsAppLead.objects.create(
            tenant=self.tenant_dental,
            phone_number='6281234560002',
            display_name='Budi Dental',
            funnel_status='MENJAWAB',
        )

        evt = AttributionEvent.objects.create(
            tenant=self.tenant_est,
            content=content_est,
            wa_lead=wa_lead_est,
            event_type='closed_won',
            lead_phone='6281234560001',
            lead_name='Sari Indah',
            deal_value=None,
            metadata_json=None,
        )
        evt.full_clean()
        self.assertEqual(evt.deal_value, Decimal('0'))
        self.assertEqual(evt.metadata_json, {})
        self.assertIn('Closed Won', str(evt))

        # Cross-tenant content rejected
        bad_content_evt = AttributionEvent(
            tenant=self.tenant_dental,
            content=content_est,
            event_type='click',
        )
        with self.assertRaises(ValidationError):
            bad_content_evt.full_clean()

        # Cross-tenant wa_lead rejected
        bad_lead_evt = AttributionEvent(
            tenant=self.tenant_est,
            content=content_est,
            wa_lead=wa_lead_dental,
            event_type='wa_lead',
        )
        with self.assertRaises(ValidationError):
            bad_lead_evt.full_clean()

        # Deleting wa_lead preserves AttributionEvent (SET_NULL)
        wa_lead_est.delete()
        evt.refresh_from_db()
        self.assertIsNone(evt.wa_lead)

    def test_brand_insight_memory_and_cross_tenant_validation(self):
        content_est = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='youtube',
            content_pillar='studi_kasus',
            format='video',
            hook_text='Studi kasus acne scar',
        )
        mem = BrandInsightMemory.objects.create(
            tenant=self.tenant_est,
            content=content_est,
            performance_tier='top_performer',
            engagement_rate_pct=9.4,
            roi_score=78.5,
            insight_summary='Hook before-after edukatif menghasilkan CTR WA tertinggi.',
            hook_pattern='Sebelum-Sesudah 3 Detik',
            recommended_action='Replikasi format before-after pada slot Reels minggu depan.',
            metrics_snapshot_json=None,
        )
        mem.full_clean()
        self.assertEqual(mem.metrics_snapshot_json, {})
        self.assertIn('Top Performer', str(mem))

        bad_mem = BrandInsightMemory(
            tenant=self.tenant_dental,
            content=content_est,
            performance_tier='underperformer',
            insight_summary='Mismatch tenant test',
        )
        with self.assertRaises(ValidationError):
            bad_mem.full_clean()

        content_est.delete()
        mem.refresh_from_db()
        self.assertIsNone(mem.content)

    def test_socify_models_registered_in_admin(self):
        for model_cls in (
            ContentItem,
            ContentMetricsSnapshot,
            AttributionEvent,
            BrandInsightMemory,
        ):
            self.assertIn(model_cls, admin.site._registry)
        self.assertIsInstance(admin.site._registry[ContentItem], ContentItemAdmin)
        self.assertIn(ContentMetricsSnapshotInline, admin.site._registry[ContentItem].inlines)


class SocifyRBACAndTenantIsolationTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.factory = RequestFactory()
        self.api_client = APIClient()

        self.tenant_est = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.tenant_dental = Tenant.objects.get(slug='borneo-dental-multi-branch')

        self.owner_est = User.objects.get(username='dr_hendra')
        self.owner_dental = User.objects.get(username='drg_maya')
        self.spoc_admin = User.objects.get(username='fitri_spoc')
        self.creative_lead = User.objects.get(username='creative_lead')
        self.tech_lead = User.objects.get(username='tech_lead')

        self.unbound_owner = User.objects.create_user(username='unbound_owner', password='pw123456')
        UserProfile.objects.create(user=self.unbound_owner, role='OWNER', tenant=None)

        self.est_item = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            hook_text='Konten Estetika Borneo',
            created_by=self.owner_est,
        )
        self.dental_item = ContentItem.objects.create(
            tenant=self.tenant_dental,
            platform='tiktok',
            content_pillar='hard_sell',
            format='short',
            hook_text='Konten Dental Borneo',
            created_by=self.owner_dental,
        )

        self.list_url = reverse('portal:api_socify_contents')
        self.est_detail_url = reverse('portal:api_socify_content_detail', kwargs={'pk': self.est_item.pk})
        self.dental_detail_url = reverse('portal:api_socify_content_detail', kwargs={'pk': self.dental_item.pk})
        self.dental_snap_url = reverse('portal:api_socify_content_snapshots', kwargs={'pk': self.dental_item.pk})

    def test_unauthenticated_rejected_on_all_socify_endpoints(self):
        for method, url in [
            ('get', self.list_url),
            ('post', self.list_url),
            ('get', self.est_detail_url),
            ('patch', self.est_detail_url),
            ('delete', self.est_detail_url),
            ('get', self.dental_snap_url),
            ('post', self.dental_snap_url),
        ]:
            resp = getattr(self.api_client, method)(url, data={}, format='json')
            self.assertIn(resp.status_code, (401, 403))

        req = self.factory.get('/dashboard/socify/')
        req.user = AnonymousUser()
        tenant, err_resp = resolve_socify_tenant(req)
        self.assertIsNone(tenant)
        self.assertEqual(err_resp.status_code, 403)

    def test_creative_lead_and_tech_lead_forbidden_everywhere(self):
        for staff_user in (self.creative_lead, self.tech_lead):
            self.assertTrue(staff_user.is_staff)
            self.assertFalse(is_spoc_admin(staff_user))

            self.api_client.force_authenticate(user=staff_user)
            self.assertEqual(self.api_client.get(self.list_url).status_code, 403)
            self.assertEqual(
                self.api_client.post(
                    self.list_url,
                    data={
                        'platform': 'instagram',
                        'content_pillar': 'edukasi',
                        'format': 'reels',
                        'hook_text': 'Blocked',
                    },
                    format='json',
                ).status_code,
                403,
            )
            self.assertEqual(self.api_client.get(self.est_detail_url).status_code, 403)
            self.assertEqual(self.api_client.get(self.dental_snap_url).status_code, 403)

            req = self.factory.get('/dashboard/socify/')
            req.user = staff_user
            tenant, err_resp = resolve_socify_tenant(req)
            self.assertIsNone(tenant)
            self.assertEqual(err_resp.status_code, 403)

    def test_unbound_owner_forbidden(self):
        self.api_client.force_authenticate(user=self.unbound_owner)
        self.assertEqual(self.api_client.get(self.list_url).status_code, 403)
        self.assertEqual(
            self.api_client.post(
                self.list_url,
                data={
                    'platform': 'instagram',
                    'content_pillar': 'edukasi',
                    'format': 'reels',
                    'hook_text': 'Unbound',
                },
                format='json',
            ).status_code,
            403,
        )
        self.assertEqual(self.api_client.get(self.est_detail_url).status_code, 403)

        req = self.factory.get('/dashboard/socify/')
        req.user = self.unbound_owner
        tenant, err_resp = resolve_socify_tenant(req)
        self.assertIsNone(tenant)
        self.assertEqual(err_resp.status_code, 403)

    def test_owner_locked_to_own_tenant_and_blocked_cross_tenant(self):
        self.api_client.force_authenticate(user=self.owner_est)

        # Own tenant list only shows own items
        list_resp = self.api_client.get(self.list_url)
        self.assertEqual(list_resp.status_code, 200)
        returned_ids = [item['id'] for item in list_resp.json()]
        self.assertEqual(returned_ids, [self.est_item.id])

        # Cross-tenant query param blocked with 403
        self.assertEqual(
            self.api_client.get(f"{self.list_url}?tenant=borneo-dental-multi-branch").status_code,
            403,
        )
        # Anti-enumeration: unknown slug also returns 403 for OWNER (before DB lookup)
        self.assertEqual(
            self.api_client.get(f"{self.list_url}?tenant=unknown-slug-999").status_code,
            403,
        )

        # Cross-tenant POST body blocked with 403
        cross_post = self.api_client.post(
            self.list_url,
            data={
                'tenant': str(self.tenant_dental.id),
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'hook_text': 'Cross tenant attempt',
            },
            format='json',
        )
        self.assertEqual(cross_post.status_code, 403)

        # Cross-tenant detail & snapshot endpoints blocked with 403
        self.assertEqual(self.api_client.get(self.dental_detail_url).status_code, 403)
        self.assertEqual(
            self.api_client.patch(self.dental_detail_url, data={'title': 'Hack'}, format='json').status_code,
            403,
        )
        self.assertEqual(self.api_client.delete(self.dental_detail_url).status_code, 403)
        self.assertEqual(self.api_client.get(self.dental_snap_url).status_code, 403)
        self.assertEqual(
            self.api_client.post(self.dental_snap_url, data={'views': 999}, format='json').status_code,
            403,
        )

        # Cannot move own content item to another tenant via PATCH
        move_resp = self.api_client.patch(
            self.est_detail_url,
            data={'tenant': str(self.tenant_dental.id)},
            format='json',
        )
        self.assertEqual(move_resp.status_code, 403)

        # HTML resolver checks
        req_own = self.factory.get('/dashboard/socify/', {'tenant': 'klinik-estetika-borneo'})
        req_own.user = self.owner_est
        resolved, err = resolve_socify_tenant(req_own)
        self.assertEqual(resolved, self.tenant_est)
        self.assertIsNone(err)

        for bad_slug in ('borneo-dental-multi-branch', 'nonexistent-slug'):
            req_bad = self.factory.get('/dashboard/socify/', {'tenant': bad_slug})
            req_bad.user = self.owner_est
            t_bad, err_bad = resolve_socify_tenant(req_bad)
            self.assertIsNone(t_bad)
            self.assertEqual(err_bad.status_code, 403)

    def test_spoc_admin_cross_tenant_and_unknown_tenant_404(self):
        self.assertTrue(is_spoc_admin(self.spoc_admin))
        self.api_client.force_authenticate(user=self.spoc_admin)

        all_resp = self.api_client.get(self.list_url)
        self.assertEqual(all_resp.status_code, 200)
        self.assertEqual({item['id'] for item in all_resp.json()}, {self.est_item.id, self.dental_item.id})

        est_resp = self.api_client.get(f"{self.list_url}?tenant=klinik-estetika-borneo")
        self.assertEqual(est_resp.status_code, 200)
        self.assertEqual([item['id'] for item in est_resp.json()], [self.est_item.id])

        dental_resp = self.api_client.get(f"{self.list_url}?tenant=borneo-dental-multi-branch")
        self.assertEqual(dental_resp.status_code, 200)
        self.assertEqual([item['id'] for item in dental_resp.json()], [self.dental_item.id])

        # Unknown slug for SPOC_ADMIN returns 404
        unknown_resp = self.api_client.get(f"{self.list_url}?tenant=unknown-tenant-xyz")
        self.assertEqual(unknown_resp.status_code, 404)

        req_ok = self.factory.get('/dashboard/socify/', {'tenant': 'borneo-dental-multi-branch'})
        req_ok.user = self.spoc_admin
        resolved, err = resolve_socify_tenant(req_ok)
        self.assertEqual(resolved, self.tenant_dental)
        self.assertIsNone(err)

        req_404 = self.factory.get('/dashboard/socify/', {'tenant': 'unknown-tenant-xyz'})
        req_404.user = self.spoc_admin
        t_404, err_404 = resolve_socify_tenant(req_404)
        self.assertIsNone(t_404)
        self.assertEqual(err_404.status_code, 404)

    def test_inactive_tenant_owner_forbidden_everywhere(self):
        inactive_tenant = Tenant.objects.create(
            company_name='Klinik Nonaktif',
            slug='klinik-nonaktif',
            package=self.tenant_est.package,
            is_active=False,
        )
        inactive_owner = User.objects.create_user(username='inactive_owner', password='pw123456')
        UserProfile.objects.create(user=inactive_owner, role='OWNER', tenant=inactive_tenant)

        inactive_item = ContentItem.objects.create(
            tenant=inactive_tenant,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            hook_text='Konten tenant nonaktif',
            created_by=inactive_owner,
        )
        ContentMetricsSnapshot.objects.create(content=inactive_item, views=100)

        detail_url = reverse('portal:api_socify_content_detail', kwargs={'pk': inactive_item.pk})
        snap_url = reverse('portal:api_socify_content_snapshots', kwargs={'pk': inactive_item.pk})

        self.api_client.force_authenticate(user=inactive_owner)
        self.assertEqual(self.api_client.get(self.list_url).status_code, 403)
        self.assertEqual(
            self.api_client.post(
                self.list_url,
                data={
                    'platform': 'instagram',
                    'content_pillar': 'edukasi',
                    'format': 'reels',
                    'hook_text': 'Blocked create',
                },
                format='json',
            ).status_code,
            403,
        )
        self.assertEqual(self.api_client.get(detail_url).status_code, 403)
        self.assertEqual(
            self.api_client.patch(detail_url, data={'title': 'Blocked'}, format='json').status_code,
            403,
        )
        self.assertEqual(self.api_client.delete(detail_url).status_code, 403)
        self.assertEqual(self.api_client.get(snap_url).status_code, 403)
        self.assertEqual(
            self.api_client.post(snap_url, data={'views': 50}, format='json').status_code,
            403,
        )

        req = self.factory.get('/dashboard/socify/')
        req.user = inactive_owner
        tenant, err_resp = resolve_socify_tenant(req)
        self.assertIsNone(tenant)
        self.assertEqual(err_resp.status_code, 403)


class SocifyContentItemCRUDTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.api_client = APIClient()
        self.owner_est = User.objects.get(username='dr_hendra')
        self.spoc_admin = User.objects.get(username='fitri_spoc')
        self.tenant_est = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.list_url = reverse('portal:api_socify_contents')

    def test_create_and_filter_content_items_across_choices(self):
        self.api_client.force_authenticate(user=self.owner_est)
        payloads = [
            {
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'title': 'Edukasi Skincare Pagi',
                'hook_text': '3 kesalahan cuci muka yang bikin barrier rusak',
                'script_body': 'Opening 3 detik -> penjelasan -> CTA WA',
                'status': 'idea',
                'scheduled_date': '2026-11-28',
            },
            {
                'platform': 'tiktok',
                'content_pillar': 'studi_kasus',
                'format': 'short',
                'hook_text': 'Hasil treatment 14 hari pasien jerawat',
                'status': 'published',
                'post_url': 'https://www.tiktok.com/@borneo/video/12345',
            },
            {
                'platform': 'youtube',
                'content_pillar': 'hard_sell',
                'format': 'video',
                'hook_text': 'Promo paket glowing akhir bulan',
                'status': 'scripting',
            },
            {
                'platform': 'linkedin',
                'content_pillar': 'edukasi',
                'format': 'carousel',
                'hook_text': 'Standar sterilisasi alat klinik modern',
                'status': 'approval',
            },
        ]

        utms = set()
        for payload in payloads:
            resp = self.api_client.post(self.list_url, data=payload, format='json')
            self.assertEqual(resp.status_code, 201, resp.content)
            body = resp.json()
            self.assertTrue(body['utm_code'])
            self.assertEqual(body['shortlink_path'], f"/r/{body['utm_code']}/")
            self.assertEqual(body['tenant_slug'], 'klinik-estetika-borneo')
            utms.add(body['utm_code'])
            if payload['status'] == 'published':
                self.assertIsNotNone(body['published_at'])

        self.assertEqual(len(utms), 4)

        # Filters (explicitly assert HTTP 200 and list payload on every query)
        filter_expectations = [
            ('?status=idea', 1),
            ('?platform=tiktok', 1),
            ('?content_pillar=edukasi', 2),
            ('?format=carousel', 1),
            ('?content_format=carousel', 1),
            ('?content_format=carousel&format=json', 1),
            ('?format=json', 4),
        ]
        for query_str, expected_count in filter_expectations:
            filter_resp = self.api_client.get(f"{self.list_url}{query_str}")
            self.assertEqual(filter_resp.status_code, 200, f"{query_str}: {filter_resp.content}")
            data = filter_resp.json()
            self.assertIsInstance(data, list, f"{query_str} did not return a list")
            self.assertEqual(len(data), expected_count, f"Unexpected count for {query_str}")
            if 'carousel' in query_str:
                self.assertEqual(data[0]['format'], 'carousel')

    def test_validation_blank_hook_and_invalid_or_duplicate_utm(self):
        self.api_client.force_authenticate(user=self.owner_est)

        blank_hook = self.api_client.post(
            self.list_url,
            data={
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'hook_text': '   ',
            },
            format='json',
        )
        self.assertEqual(blank_hook.status_code, 400)

        invalid_utm = self.api_client.post(
            self.list_url,
            data={
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'hook_text': 'Hook valid',
                'utm_code': 'bad code!',
            },
            format='json',
        )
        self.assertEqual(invalid_utm.status_code, 400)

        first = self.api_client.post(
            self.list_url,
            data={
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'hook_text': 'Hook pertama',
                'utm_code': 'promo-nov-01',
            },
            format='json',
        )
        self.assertEqual(first.status_code, 201)

        dup = self.api_client.post(
            self.list_url,
            data={
                'platform': 'tiktok',
                'content_pillar': 'edukasi',
                'format': 'short',
                'hook_text': 'Hook kedua',
                'utm_code': 'promo-nov-01',
            },
            format='json',
        )
        self.assertEqual(dup.status_code, 400)

    def test_retrieve_patch_and_delete_content_item(self):
        self.api_client.force_authenticate(user=self.spoc_admin)
        create_resp = self.api_client.post(
            f"{self.list_url}?tenant=klinik-estetika-borneo",
            data={
                'platform': 'instagram',
                'content_pillar': 'studi_kasus',
                'format': 'reels',
                'hook_text': 'Draft awal untuk PATCH & DELETE',
                'status': 'idea',
            },
            format='json',
        )
        self.assertEqual(create_resp.status_code, 201)
        pk = create_resp.json()['id']
        detail_url = reverse('portal:api_socify_content_detail', kwargs={'pk': pk})

        get_resp = self.api_client.get(detail_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertEqual(get_resp.json()['status'], 'idea')
        self.assertIsNone(get_resp.json()['published_at'])

        patch_resp = self.api_client.patch(
            detail_url,
            data={'status': 'published', 'title': 'Reels Studi Kasus Published'},
            format='json',
        )
        self.assertEqual(patch_resp.status_code, 200)
        self.assertEqual(patch_resp.json()['status'], 'published')
        self.assertIsNotNone(patch_resp.json()['published_at'])

        del_resp = self.api_client.delete(detail_url)
        self.assertEqual(del_resp.status_code, 204)
        self.assertFalse(ContentItem.objects.filter(pk=pk).exists())

    def test_patch_blank_utm_code_preserves_existing_utm(self):
        self.api_client.force_authenticate(user=self.owner_est)
        other = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='tiktok',
            content_pillar='edukasi',
            format='short',
            hook_text='Konten lain dengan UTM',
            utm_code='existing-other-01',
        )
        item = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            hook_text='Konten dengan UTM stabil',
            utm_code='stable-utm-01',
        )
        detail_url = reverse('portal:api_socify_content_detail', kwargs={'pk': item.pk})

        for blank_val in ('', '   '):
            resp = self.api_client.patch(
                detail_url,
                data={'utm_code': blank_val, 'title': 'Updated without wiping UTM'},
                format='json',
            )
            self.assertEqual(resp.status_code, 200, resp.content)
            self.assertEqual(resp.json()['utm_code'], 'stable-utm-01')
            item.refresh_from_db()
            self.assertEqual(item.utm_code, 'stable-utm-01')

        # Invalid or duplicate non-blank UTM still returns 400
        self.assertEqual(
            self.api_client.patch(detail_url, data={'utm_code': 'bad code!'}, format='json').status_code,
            400,
        )
        self.assertEqual(
            self.api_client.patch(detail_url, data={'utm_code': other.utm_code}, format='json').status_code,
            400,
        )

        # Explicit valid non-blank update succeeds
        update_resp = self.api_client.patch(
            detail_url,
            data={'utm_code': 'updated-utm-02'},
            format='json',
        )
        self.assertEqual(update_resp.status_code, 200)
        self.assertEqual(update_resp.json()['utm_code'], 'updated-utm-02')


class SocifySnapshotTimeSeriesTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.api_client = APIClient()
        self.owner_est = User.objects.get(username='dr_hendra')
        self.tenant_est = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.pub_at = timezone.now() - timedelta(days=35)
        self.content = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            hook_text='Reels Time Series Test',
            status='published',
            published_at=self.pub_at,
        )
        self.snap_url = reverse('portal:api_socify_content_snapshots', kwargs={'pk': self.content.pk})
        self.detail_url = reverse('portal:api_socify_content_detail', kwargs={'pk': self.content.pk})

    def test_create_and_order_chronological_snapshots_with_h_plus_n(self):
        self.api_client.force_authenticate(user=self.owner_est)

        # POST out of chronological order: H+30, H+1, H+7
        payloads = [
            {
                'recorded_at': (self.pub_at + timedelta(days=30)).isoformat(),
                'views': 15000,
                'likes': 900,
                'comments': 120,
                'shares': 180,
                'saves': 300,
                'avg_watch_time_sec': 19.5,
                'retention_3s_pct': 62.4,
                'extraction_source': 'ai_screenrecord',
                'raw_ai_json': {'source': 'ig_insights', 'confidence': 0.94},
            },
            {
                'recorded_at': (self.pub_at + timedelta(days=1)).isoformat(),
                'views': 1500,
                'likes': 120,
                'comments': 15,
                'shares': 10,
                'saves': 35,
                'avg_watch_time_sec': 14.2,
                'retention_3s_pct': 55.0,
                'extraction_source': 'ai_screenshot',
                'raw_ai_json': {'source': 'screenshot'},
            },
            {
                'recorded_at': (self.pub_at + timedelta(days=7)).isoformat(),
                'views': 6800,
                'likes': 450,
                'comments': 55,
                'shares': 85,
                'saves': 160,
                'avg_watch_time_sec': 17.8,
                'retention_3s_pct': 59.1,
                'extraction_source': 'manual',
            },
        ]
        for p in payloads:
            res = self.api_client.post(self.snap_url, data=p, format='json')
            self.assertEqual(res.status_code, 201, res.content)

        list_res = self.api_client.get(self.snap_url)
        self.assertEqual(list_res.status_code, 200)
        series = list_res.json()
        self.assertEqual([row['day_offset'] for row in series], [1, 7, 30])
        self.assertEqual([row['offset_label'] for row in series], ['H+1', 'H+7', 'H+30'])
        self.assertEqual([row['views'] for row in series], [1500, 6800, 15000])
        self.assertEqual(series[0]['engagement_total'], 180)
        self.assertEqual(series[0]['engagement_rate_pct'], 12.0)
        self.assertEqual(series[2]['engagement_total'], 1500)
        self.assertEqual(series[2]['extraction_source'], 'ai_screenrecord')

        # Detail endpoint reflects snapshot_count & latest_snapshot
        detail_res = self.api_client.get(self.detail_url)
        self.assertEqual(detail_res.status_code, 200)
        detail_json = detail_res.json()
        self.assertEqual(detail_json['snapshot_count'], 3)
        self.assertEqual(detail_json['latest_snapshot']['offset_label'], 'H+30')
        self.assertEqual(detail_json['latest_snapshot']['views'], 15000)

    def test_snapshot_day_offset_when_published_at_is_null(self):
        draft_content = ContentItem.objects.create(
            tenant=self.tenant_est,
            platform='tiktok',
            content_pillar='edukasi',
            format='short',
            hook_text='No published_at content',
            published_at=None,
        )
        url = reverse('portal:api_socify_content_snapshots', kwargs={'pk': draft_content.pk})
        self.api_client.force_authenticate(user=self.owner_est)

        t0 = timezone.now() - timedelta(days=10)
        for day_delta, views in [(0, 100), (1, 300), (3, 500), (7, 800), (10, 1200)]:
            self.api_client.post(
                url,
                data={'recorded_at': (t0 + timedelta(days=day_delta)).isoformat(), 'views': views},
                format='json',
            )

        with self.assertNumQueries(3):
            res = self.api_client.get(url)
        self.assertEqual(res.status_code, 200)
        series = res.json()
        self.assertEqual([r['day_offset'] for r in series], [0, 1, 3, 7, 10])
        self.assertEqual([r['offset_label'] for r in series], ['H+0', 'H+1', 'H+3', 'H+7', 'H+10'])

    def test_snapshot_validation_rejects_invalid_metrics(self):
        self.api_client.force_authenticate(user=self.owner_est)
        bad_payloads = [
            {'views': -1},
            {'likes': -5},
            {'avg_watch_time_sec': -0.5},
            {'retention_3s_pct': 105.0},
            {'raw_ai_json': ['not', 'a', 'dict']},
            {'views': 10**20},
            {'views': 2**31},
            {'likes': 2**31},
            {'comments': 10**20},
            {'shares': 2**31},
            {'saves': 2**31},
        ]
        for payload in bad_payloads:
            res = self.api_client.post(self.snap_url, data=payload, format='json')
            self.assertEqual(res.status_code, 400, f"Expected 400 for {payload}, got {res.status_code}")

        # Boundary: 2**31 - 1 (2147483647) is accepted cleanly
        max_ok = self.api_client.post(
            self.snap_url,
            data={'views': 2147483647},
            format='json',
        )
        self.assertEqual(max_ok.status_code, 201, max_ok.content)
