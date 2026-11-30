"""
Opaque-Box E2E Test Suite for Socify SPOC (Tiers 1-4, 102 Test Methods).

Derived strictly from ORIGINAL_REQUEST.md (R1-R7) and PROJECT.md (F1-F16,
interface contracts in sections 1-4). Runs offline under USE_SQLITE=1 with
zero external LLM/network API keys and zero dependency on internal services.

Execution:
    $env:USE_SQLITE="1"; python manage.py test portal.socify_e2e_tests -v 2
"""

import csv
import hashlib
import hmac
import io
import json
import re
import tempfile
from datetime import timedelta
from decimal import Decimal

from PIL import Image
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TestCase, override_settings
from django.utils import timezone
from django.utils.html import escape
from rest_framework.test import APIClient

from portal.models import (
    AttributionEvent,
    BrandInsightMemory,
    ContentItem,
    ContentMetricsSnapshot,
    ReportDocument,
    SubscriptionPackage,
    Tenant,
    UserProfile,
    WhatsAppLead,
    normalize_wa_e164,
)
from portal.seed_data import ensure_seed_data


EMOJI_PATTERN = re.compile(r'[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0E\uFE0F\u200D]')
DANGEROUS_CSV_PREFIXES = ('=', '+', '-', '@', '\t', '\r')
FAST_TEST_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']


class SocifyE2EBaseMixin:
    """
    Shared isolated multi-tenant fixture & opaque-box assertion helpers.
    Creates two active tenants (tenant_a, tenant_b), one inactive tenant,
    and explicit UserProfiles covering SPOC_ADMIN, Superuser, OWNER (bound
    & unbound), CREATIVE_LEAD (is_staff=True), and TECH_LEAD (is_staff=True).
    """

    def setUp(self):
        super().setUp()
        ensure_seed_data()

        self._media_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._media_tmp.cleanup)
        self._media_override = override_settings(MEDIA_ROOT=self._media_tmp.name)
        self._media_override.enable()
        self.addCleanup(self._media_override.disable)

        self.pkg_growth = SubscriptionPackage.objects.get(code='GROWTH')

        self.tenant_a = Tenant.objects.create(
            company_name='Klinik Estetika Alpha',
            slug='socify-clinic-alpha',
            industry_type='Klinik Kesehatan & Kecantikan',
            whatsapp_business_number='+62 811-1111-0001',
            package=self.pkg_growth,
            business_description='Klinik estetika medis premium dengan layanan Laser Pico dan Skin Barrier Repair.',
            target_audience='Wanita profesional usia 25-45 tahun di area perkotaan.',
            brand_voice='Profesional, Edukatif & Empatik',
            marketing_strategy='Edukasi berbasis bukti klinis menuju konsultasi WhatsApp.',
            content_guidelines='Hindari klaim instan berlebihan, fokus edukasi dokter.',
            visual_identity_notes='Champagne gold, ivory, clean clinic lighting.',
            is_onboarding_completed=True,
            is_active=True,
            api_key='mdt_alpha_key_001',
            webhook_secret='alpha_secret_123',
        )

        self.tenant_b = Tenant.objects.create(
            company_name='Borneo Dental Beta',
            slug='socify-dental-beta',
            industry_type='Klinik Gigi & B2B Corporate Care',
            whatsapp_business_number='+62 811-2222-0002',
            package=self.pkg_growth,
            business_description='Jaringan klinik gigi modern dengan layanan veneer, aligner, dan corporate dental care.',
            target_audience='Eksekutif muda dan HR korporasi di Kalimantan.',
            brand_voice='Modern, Terpercaya & Informatif',
            marketing_strategy='Studi kasus pasien dan edukasi kesehatan gigi preventif.',
            content_guidelines='Tampilkan proses steril dan testimoni edukatif.',
            visual_identity_notes='Warm charcoal, ivory, minimalist clinical framing.',
            is_onboarding_completed=True,
            is_active=True,
            api_key='mdt_beta_key_002',
            webhook_secret='beta_secret_456',
        )

        self.tenant_inactive = Tenant.objects.create(
            company_name='Klinik Nonaktif Gamma',
            slug='socify-closed-gamma',
            industry_type='Klinik Umum',
            whatsapp_business_number='+62 811-3333-0003',
            package=self.pkg_growth,
            business_description='Tenant tidak aktif untuk uji isolasi.',
            is_onboarding_completed=True,
            is_active=False,
            api_key='mdt_gamma_key_003',
            webhook_secret='gamma_secret_789',
        )

        self.spoc_admin = self._create_user_with_profile(
            username='socify_spoc',
            role='SPOC_ADMIN',
            tenant=None,
            is_staff=True,
            is_superuser=False,
            job_title='SPOC & Operations Lead',
        )
        self.superuser = User.objects.create_user(
            username='socify_super',
            email='super@socify.test',
            password='mdt2026_test_password',
            is_staff=True,
            is_superuser=True,
        )
        self.owner_a = self._create_user_with_profile(
            username='socify_owner_a',
            role='OWNER',
            tenant=self.tenant_a,
            is_staff=False,
            is_superuser=False,
            job_title='Clinic Owner Alpha',
        )
        self.owner_b = self._create_user_with_profile(
            username='socify_owner_b',
            role='OWNER',
            tenant=self.tenant_b,
            is_staff=False,
            is_superuser=False,
            job_title='Clinic Owner Beta',
        )
        self.unbound_owner = self._create_user_with_profile(
            username='socify_unbound',
            role='OWNER',
            tenant=None,
            is_staff=False,
            is_superuser=False,
            job_title='Unbound Owner',
        )
        self.creative_lead = self._create_user_with_profile(
            username='socify_creative',
            role='CREATIVE_LEAD',
            tenant=None,
            is_staff=True,
            is_superuser=False,
            job_title='Creative Lead',
        )
        self.tech_lead = self._create_user_with_profile(
            username='socify_tech',
            role='TECH_LEAD',
            tenant=None,
            is_staff=True,
            is_superuser=False,
            job_title='Tech Lead',
        )

    def _create_user_with_profile(self, username, role, tenant=None, is_staff=False, is_superuser=False, job_title=''):
        user = User.objects.create_user(
            username=username,
            email=f'{username}@socify.test',
            password='mdt2026_test_password',
            is_staff=is_staff,
            is_superuser=is_superuser,
        )
        UserProfile.objects.create(
            user=user,
            tenant=tenant,
            role=role,
            job_title=job_title or role,
        )
        return user

    def _api_client(self, user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client

    def _sign_hmac(self, secret: str, raw_bytes: bytes) -> str:
        return hmac.new(secret.encode('utf-8'), raw_bytes, hashlib.sha256).hexdigest()

    def _post_signed_attribution(self, tenant: Tenant, payload: dict, use_api_key: bool = False, sha256_prefix: bool = False):
        raw_body = json.dumps(payload).encode('utf-8')
        sig = self._sign_hmac(tenant.webhook_secret, raw_body)
        if sha256_prefix:
            sig = f'sha256={sig}'
        headers = {
            'HTTP_X_MDT_SIGNATURE': sig,
        }
        if use_api_key:
            headers['HTTP_X_TENANT_API_KEY'] = tenant.api_key
        else:
            headers['HTTP_X_TENANT_SLUG'] = tenant.slug
            headers['HTTP_X_TENANT_API_KEY'] = tenant.api_key
        return self.client.post(
            '/api/v1/attribution/',
            data=raw_body,
            content_type='application/json',
            **headers,
        )

    def _make_png_file(self, name='ig_insight.png', size=(480, 800), color=(248, 244, 238)):
        img = Image.new('RGB', size, color=color)
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')

    def _make_video_file(self, name='tiktok_insight.mp4', size_bytes=2048):
        payload = b'\x00\x00\x00\x18ftypmp42' + (b'\x00' * size_bytes)
        return SimpleUploadedFile(name, payload, content_type='video/mp4')

    def _assert_no_emojis(self, text: str):
        matches = EMOJI_PATTERN.findall(text or '')
        self.assertEqual(
            matches,
            [],
            f'Output mengandung karakter emoji terlarang: {matches!r}',
        )

    def _assert_daisyui_lucide(self, html: str):
        lowered = html.lower()
        self.assertIn('data-theme="mdtglass"', lowered)
        self.assertIn('daisyui', lowered)
        self.assertTrue(
            ('data-lucide=' in lowered) or ('<svg' in lowered),
            'Halaman harus menggunakan Lucide SVG icon markup.',
        )
        self._assert_no_emojis(html)

    def _calc_expected_roi(self, views, likes, comments, shares, saves, clicks, wa_leads, meetings, closings) -> float:
        engagement = likes + comments + shares + saves
        leads = wa_leads + meetings
        engagement_rate = (engagement / views * 100.0) if views > 0 else 0.0
        closing_rate = (closings / leads * 100.0) if leads > 0 else 0.0
        roi = (
            min(100.0, engagement_rate * 2.0) * 0.25
            + min(100.0, (leads / max(views, 1)) * 1000.0) * 0.35
            + (closings * 25.0 if leads == 0 else closing_rate * 0.40)
        )
        return round(roi, 2)

    def _assert_csv_safe_and_bom(self, raw_bytes: bytes) -> list:
        self.assertTrue(
            raw_bytes.startswith(b'\xef\xbb\xbf'),
            'CSV export wajib diawali UTF-8 BOM (\\xef\\xbb\\xbf).',
        )
        text = raw_bytes.decode('utf-8-sig')
        self._assert_no_emojis(text)
        rows = list(csv.reader(io.StringIO(text)))
        self.assertGreaterEqual(len(rows), 1, 'CSV harus memiliki minimal baris header.')
        for row_idx, row in enumerate(rows):
            for cell in row:
                if cell:
                    self.assertNotIn(
                        cell[0],
                        DANGEROUS_CSV_PREFIXES,
                        f'Potensi formula injection pada baris {row_idx}: {cell!r}',
                    )
        return rows

    def _extract_list(self, payload, candidate_keys=('results', 'items', 'data', 'extractions', 'snapshots', 'contents')):
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            for key in candidate_keys:
                if key in payload and isinstance(payload[key], list):
                    return payload[key]
        self.fail(f'Tidak dapat mengekstrak list dari payload: {payload!r}')

    def _extract_totals(self, payload: dict) -> dict:
        if isinstance(payload, dict):
            for key in ('totals', 'summary', 'funnel', 'tenant_summary'):
                if isinstance(payload.get(key), dict):
                    return payload[key]
        return payload if isinstance(payload, dict) else {}

    def _find_content_attribution(self, payload: dict, content_id: int) -> dict:
        items = []
        if isinstance(payload, dict):
            for key in ('contents', 'items', 'results', 'breakdown', 'data'):
                if isinstance(payload.get(key), list):
                    items = payload[key]
                    break
        elif isinstance(payload, list):
            items = payload
        for item in items:
            if item.get('content_id') == content_id or item.get('id') == content_id:
                return item
        self.fail(f'Content ID {content_id} tidak ditemukan pada attribution summary: {payload!r}')

    def _create_content_orm(self, tenant=None, **overrides) -> ContentItem:
        defaults = {
            'tenant': tenant or self.tenant_a,
            'platform': 'instagram',
            'content_pillar': 'edukasi',
            'format': 'reels',
            'title': 'Edukasi Perawatan Kulit',
            'hook_text': '3 kesalahan skincare malam yang bikin barrier rusak.',
            'script_body': 'Opening hook -> Penjelasan dokter -> CTA konsultasi WhatsApp.',
            'status': 'published',
            'published_at': timezone.now() - timedelta(days=10),
            'post_url': 'https://instagram.com/reel/demo-001',
        }
        defaults.update(overrides)
        return ContentItem.objects.create(**defaults)


# ============================================================================
# TIER 1: HAPPY-PATH FEATURE COVERAGE TESTS (42 TESTS)
# ============================================================================


@override_settings(PASSWORD_HASHERS=FAST_TEST_HASHERS)
class Tier1FeatureCoverageTests(SocifyE2EBaseMixin, TestCase):
    """42 isolated happy-path E2E tests across Areas A1-A8."""

    # --- Area A1: Socify RBAC & Multi-Tenant Isolation (6 tests) ---

    def test_t1_a1_spoc_admin_accesses_workspace_and_switches_tenants(self):
        self.client.force_login(self.spoc_admin)
        resp_a = self.client.get(f'/dashboard/socify/?tenant={self.tenant_a.slug}')
        self.assertEqual(resp_a.status_code, 200)
        html_a = resp_a.content.decode('utf-8')
        self.assertIn(self.tenant_a.company_name, html_a)
        self._assert_daisyui_lucide(html_a)

        resp_b = self.client.get(f'/dashboard/socify/?tenant={self.tenant_b.slug}')
        self.assertEqual(resp_b.status_code, 200)
        html_b = resp_b.content.decode('utf-8')
        self.assertIn(self.tenant_b.company_name, html_b)
        self._assert_daisyui_lucide(html_b)

    def test_t1_a1_owner_accesses_own_tenant_workspace_and_api(self):
        item_a = self._create_content_orm(self.tenant_a, title='Alpha Exclusive Reel')
        self._create_content_orm(self.tenant_b, title='Beta Hidden Reel')

        self.client.force_login(self.owner_a)
        html_resp = self.client.get('/dashboard/socify/')
        self.assertEqual(html_resp.status_code, 200)
        self.assertIn(self.tenant_a.company_name, html_resp.content.decode('utf-8'))

        api = self._api_client(self.owner_a)
        api_resp = api.get('/api/v1/socify/contents/')
        self.assertEqual(api_resp.status_code, 200)
        items = self._extract_list(api_resp.json())
        ids = {row['id'] for row in items}
        self.assertEqual(ids, {item_a.id})

    def test_t1_a1_spoc_admin_api_queries_explicit_tenant_slug(self):
        item_a = self._create_content_orm(self.tenant_a, title='Item Tenant A')
        item_b = self._create_content_orm(self.tenant_b, title='Item Tenant B')

        api = self._api_client(self.spoc_admin)
        resp = api.get(f'/api/v1/socify/contents/?tenant={self.tenant_b.slug}')
        self.assertEqual(resp.status_code, 200)
        items = self._extract_list(resp.json())
        ids = {row['id'] for row in items}
        self.assertIn(item_b.id, ids)
        self.assertNotIn(item_a.id, ids)

    def test_t1_a1_superuser_without_profile_has_spoc_access(self):
        self.assertFalse(hasattr(self.superuser, 'profile'))
        self.client.force_login(self.superuser)
        html_resp = self.client.get(f'/dashboard/socify/?tenant={self.tenant_a.slug}')
        self.assertEqual(html_resp.status_code, 200)

        api = self._api_client(self.superuser)
        api_resp = api.get(f'/api/v1/socify/attribution/summary/?tenant={self.tenant_a.slug}')
        self.assertEqual(api_resp.status_code, 200)

    def test_t1_a1_owner_same_tenant_query_param_allowed(self):
        self.client.force_login(self.owner_a)
        html_resp = self.client.get(f'/dashboard/socify/?tenant={self.tenant_a.slug}')
        self.assertEqual(html_resp.status_code, 200)

        api = self._api_client(self.owner_a)
        api_resp = api.get(f'/api/v1/socify/contents/?tenant={self.tenant_a.slug}')
        self.assertEqual(api_resp.status_code, 200)

    def test_t1_a1_sqlite_zero_api_key_baseline_health(self):
        self.assertEqual(connection.vendor, 'sqlite')
        api = self._api_client(self.owner_a)
        create_resp = api.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'title': 'Offline SQLite Content',
                'hook_text': 'Kenapa kulit tetap kering meski pakai pelembap?',
                'status': 'published',
            },
            format='json',
        )
        self.assertEqual(create_resp.status_code, 201)
        content_id = create_resp.json()['id']

        snap_resp = api.post(
            f'/api/v1/socify/contents/{content_id}/snapshots/',
            {'views': 1000, 'likes': 80, 'comments': 10, 'shares': 5, 'saves': 20, 'extraction_source': 'manual'},
            format='json',
        )
        self.assertEqual(snap_resp.status_code, 201)

        attr = AttributionEvent.objects.create(
            tenant=self.tenant_a,
            content_id=content_id,
            event_type='wa_lead',
            lead_phone='628123450001',
        )
        insight = BrandInsightMemory.objects.create(
            tenant=self.tenant_a,
            content_id=content_id,
            performance_tier='top_performer',
            insight_summary='Hook edukasi klinis mendorong leads tinggi.',
        )
        self.assertIsNotNone(attr.id)
        self.assertIsNotNone(insight.id)

    # --- Area A2: Master Content (ContentItem) CRUD (5 tests) ---

    def test_t1_a2_create_content_item_with_auto_unique_utm_code(self):
        api = self._api_client(self.owner_a)
        resp = api.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'title': 'Laser Pico Edukasi',
                'hook_text': 'Jangan asal pakai krim racikan tanpa pengawasan dokter!',
                'script_body': 'Opening problem -> Fakta klinis -> CTA WA.',
                'status': 'idea',
                'post_url': 'https://instagram.com/reel/abc123',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 201)
        data = resp.json()
        self.assertTrue(data.get('utm_code'))
        obj = ContentItem.objects.get(pk=data['id'])
        self.assertEqual(obj.tenant_id, self.tenant_a.id)
        self.assertEqual(obj.utm_code, data['utm_code'])

    def test_t1_a2_create_all_platforms_pillars_formats_and_statuses(self):
        api = self._api_client(self.spoc_admin)
        combos = [
            ('instagram', 'edukasi', 'reels', 'idea'),
            ('tiktok', 'studi_kasus', 'short', 'scripting'),
            ('youtube', 'hard_sell', 'video', 'production'),
            ('linkedin', 'edukasi', 'carousel', 'approval'),
            ('instagram', 'studi_kasus', 'carousel', 'published'),
        ]
        utm_codes = set()
        for idx, (platform, pillar, fmt, status_val) in enumerate(combos):
            resp = api.post(
                f'/api/v1/socify/contents/?tenant={self.tenant_a.slug}',
                {
                    'platform': platform,
                    'content_pillar': pillar,
                    'format': fmt,
                    'title': f'Konten Matrix {idx}',
                    'hook_text': f'Hook unik untuk {platform} {pillar} {idx}',
                    'status': status_val,
                },
                format='json',
            )
            self.assertEqual(resp.status_code, 201)
            utm_codes.add(resp.json()['utm_code'])
        self.assertEqual(len(utm_codes), len(combos))
        self.assertEqual(ContentItem.objects.filter(tenant=self.tenant_a).count(), len(combos))

    def test_t1_a2_filter_contents_by_status_and_platform(self):
        ig_pub = self._create_content_orm(self.tenant_a, platform='instagram', status='published', title='IG Published')
        self._create_content_orm(self.tenant_a, platform='tiktok', status='idea', title='TikTok Idea')

        api = self._api_client(self.owner_a)
        resp = api.get('/api/v1/socify/contents/?status=published&platform=instagram')
        self.assertEqual(resp.status_code, 200)
        items = self._extract_list(resp.json())
        self.assertEqual([row['id'] for row in items], [ig_pub.id])

    def test_t1_a2_patch_content_item_kanban_transition_and_scheduled_date(self):
        item = self._create_content_orm(self.tenant_a, status='idea', published_at=None, post_url='')
        original_utm = item.utm_code

        api = self._api_client(self.owner_a)
        resp = api.patch(
            f'/api/v1/socify/contents/{item.id}/',
            {
                'status': 'published',
                'scheduled_date': '2026-12-01',
                'published_at': '2026-12-01T10:00:00Z',
                'post_url': 'https://tiktok.com/@clinic/video/999',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.status, 'published')
        self.assertEqual(str(item.scheduled_date), '2026-12-01')
        self.assertIsNotNone(item.published_at)
        self.assertEqual(item.post_url, 'https://tiktok.com/@clinic/video/999')
        self.assertEqual(item.utm_code, original_utm)

    def test_t1_a2_delete_content_item_removes_record(self):
        item = self._create_content_orm(self.tenant_a, title='To Be Deleted')
        api = self._api_client(self.owner_a)
        resp = api.delete(f'/api/v1/socify/contents/{item.id}/')
        self.assertIn(resp.status_code, (200, 204))
        self.assertFalse(ContentItem.objects.filter(pk=item.id).exists())

    # --- Area A3: Time-Series Metrics (ContentMetricsSnapshot) (5 tests) ---

    def test_t1_a3_create_multiple_time_series_snapshots_h1_h7_h30(self):
        t0 = timezone.now() - timedelta(days=35)
        item = self._create_content_orm(self.tenant_a, published_at=t0)
        api = self._api_client(self.owner_a)

        for offset_days, views_val in ((1, 1200), (7, 8500), (30, 24000)):
            resp = api.post(
                f'/api/v1/socify/contents/{item.id}/snapshots/',
                {
                    'recorded_at': (t0 + timedelta(days=offset_days)).isoformat(),
                    'views': views_val,
                    'likes': views_val // 20,
                    'comments': 12,
                    'shares': 8,
                    'saves': 30,
                    'extraction_source': 'manual',
                },
                format='json',
            )
            self.assertEqual(resp.status_code, 201)

        snaps = list(ContentMetricsSnapshot.objects.filter(content=item).order_by('recorded_at'))
        self.assertEqual(len(snaps), 3)
        self.assertEqual([s.views for s in snaps], [1200, 8500, 24000])

    def test_t1_a3_get_snapshots_returns_chronological_series_with_day_offset(self):
        t0 = timezone.now() - timedelta(days=32)
        item = self._create_content_orm(self.tenant_a, published_at=t0)
        ContentMetricsSnapshot.objects.create(content=item, recorded_at=t0 + timedelta(days=7), views=5000)
        ContentMetricsSnapshot.objects.create(content=item, recorded_at=t0 + timedelta(days=1), views=1000)
        ContentMetricsSnapshot.objects.create(content=item, recorded_at=t0 + timedelta(days=30), views=15000)

        api = self._api_client(self.owner_a)
        resp = api.get(f'/api/v1/socify/contents/{item.id}/snapshots/')
        self.assertEqual(resp.status_code, 200)
        series = self._extract_list(resp.json())
        self.assertEqual(len(series), 3)
        self.assertEqual([s['views'] for s in series], [1000, 5000, 15000])
        self.assertEqual([s['day_offset'] for s in series], [1, 7, 30])
        for field in ('likes', 'comments', 'shares', 'saves', 'avg_watch_time_sec', 'retention_3s_pct', 'extraction_source', 'recorded_at'):
            self.assertIn(field, series[0])

    def test_t1_a3_snapshot_preserves_raw_ai_json_and_extraction_source(self):
        item = self._create_content_orm(self.tenant_a)
        raw_payload = {'ocr_confidence': 0.94, 'detected_platform': 'instagram', 'frame': 1}
        api = self._api_client(self.owner_a)
        resp = api.post(
            f'/api/v1/socify/contents/{item.id}/snapshots/',
            {
                'views': 3200,
                'likes': 190,
                'extraction_source': 'ai_screenshot',
                'raw_ai_json': raw_payload,
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 201)
        snap = ContentMetricsSnapshot.objects.get(pk=resp.json()['id'])
        self.assertEqual(snap.extraction_source, 'ai_screenshot')
        self.assertEqual(snap.raw_ai_json, raw_payload)

    def test_t1_a3_snapshot_all_extraction_sources_accepted(self):
        item = self._create_content_orm(self.tenant_a)
        api = self._api_client(self.owner_a)
        sources = ['ai_screenshot', 'ai_screenrecord', 'manual', 'api']
        for idx, src in enumerate(sources):
            resp = api.post(
                f'/api/v1/socify/contents/{item.id}/snapshots/',
                {'views': 100 * (idx + 1), 'extraction_source': src},
                format='json',
            )
            self.assertEqual(resp.status_code, 201)
        stored = set(ContentMetricsSnapshot.objects.filter(content=item).values_list('extraction_source', flat=True))
        self.assertEqual(stored, set(sources))

    def test_t1_a3_snapshot_watch_time_and_retention_float_precision(self):
        item = self._create_content_orm(self.tenant_a)
        api = self._api_client(self.owner_a)
        post_resp = api.post(
            f'/api/v1/socify/contents/{item.id}/snapshots/',
            {
                'views': 5000,
                'likes': 310,
                'comments': 42,
                'shares': 19,
                'saves': 88,
                'avg_watch_time_sec': 18.75,
                'retention_3s_pct': 64.35,
            },
            format='json',
        )
        self.assertEqual(post_resp.status_code, 201)

        get_resp = api.get(f'/api/v1/socify/contents/{item.id}/snapshots/')
        self.assertEqual(get_resp.status_code, 200)
        snap = self._extract_list(get_resp.json())[0]
        self.assertAlmostEqual(snap['avg_watch_time_sec'], 18.75, places=2)
        self.assertAlmostEqual(snap['retention_3s_pct'], 64.35, places=2)
        self.assertEqual(snap['engagement_total'], 459)

    # --- Area A4: Shortlink, Attribution Webhook, & ROI Engine (6 tests) ---

    def test_t1_a4_public_shortlink_records_click_and_redirects_302(self):
        item = self._create_content_orm(
            self.tenant_a,
            utm_code='soc-alpha-1111',
            target_url='https://klinik.example.com/promo-laser',
        )
        resp = self.client.get('/r/soc-alpha-1111/', follow=False)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], 'https://klinik.example.com/promo-laser')
        evt = AttributionEvent.objects.filter(content=item, event_type='click').first()
        self.assertIsNotNone(evt)
        self.assertEqual(evt.tenant_id, self.tenant_a.id)

    def test_t1_a4_shortlink_falls_back_to_post_url_when_target_url_blank(self):
        item = self._create_content_orm(
            self.tenant_a,
            utm_code='soc-alpha-2222',
            target_url='',
            post_url='https://instagram.com/p/xyz999',
        )
        resp = self.client.get(f'/r/{item.utm_code}/', follow=False)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], 'https://instagram.com/p/xyz999')
        self.assertTrue(AttributionEvent.objects.filter(content=item, event_type='click').exists())

    def test_t1_a4_webhook_hmac_records_wa_lead_meeting_and_closed_won(self):
        item = self._create_content_orm(self.tenant_a)
        r1 = self._post_signed_attribution(
            self.tenant_a,
            {'content_id': item.id, 'event_type': 'wa_lead', 'lead_phone': '081234567890', 'lead_name': 'Siti Aminah'},
        )
        r2 = self._post_signed_attribution(
            self.tenant_a,
            {'content_id': item.id, 'event_type': 'meeting_booked', 'lead_phone': '081234567890', 'lead_name': 'Siti Aminah'},
        )
        r3 = self._post_signed_attribution(
            self.tenant_a,
            {
                'content_id': item.id,
                'event_type': 'closed_won',
                'lead_phone': '081234567890',
                'lead_name': 'Siti Aminah',
                'deal_value': 4500000,
            },
        )
        for resp in (r1, r2, r3):
            self.assertIn(resp.status_code, (200, 201))

        events = AttributionEvent.objects.filter(tenant=self.tenant_a, content=item)
        self.assertEqual(events.count(), 3)
        won = events.get(event_type='closed_won')
        self.assertEqual(won.deal_value, Decimal('4500000.00'))
        self.assertIsNotNone(won.wa_lead)
        self.assertEqual(won.wa_lead.phone_number, '6281234567890')

    def test_t1_a4_webhook_accepts_utm_code_and_api_key_header(self):
        item = self._create_content_orm(self.tenant_a, utm_code='soc-alpha-apikey')
        resp = self._post_signed_attribution(
            self.tenant_a,
            {'utm_code': item.utm_code, 'event_type': 'wa_lead', 'lead_phone': '+62811999888'},
            use_api_key=True,
            sha256_prefix=True,
        )
        self.assertIn(resp.status_code, (200, 201))
        self.assertTrue(AttributionEvent.objects.filter(content=item, event_type='wa_lead').exists())

    def test_t1_a4_authenticated_spoc_or_owner_can_post_attribution_event(self):
        item = self._create_content_orm(self.tenant_a)
        api = self._api_client(self.owner_a)
        resp = api.post(
            '/api/v1/attribution/',
            {'content_id': item.id, 'event_type': 'meeting_booked', 'lead_name': 'Budi'},
            format='json',
        )
        self.assertIn(resp.status_code, (200, 201))
        evt = AttributionEvent.objects.filter(tenant=self.tenant_a, content=item, event_type='meeting_booked').first()
        self.assertIsNotNone(evt)

    def test_t1_a4_attribution_summary_computes_exact_roi_score_and_funnel_totals(self):
        item = self._create_content_orm(self.tenant_a)
        ContentMetricsSnapshot.objects.create(
            content=item,
            views=10000,
            likes=400,
            comments=50,
            shares=30,
            saves=20,
        )
        for _ in range(20):
            AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='click')
        for _ in range(10):
            AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='wa_lead')
        for _ in range(2):
            AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='meeting_booked')
        for _ in range(3):
            AttributionEvent.objects.create(
                tenant=self.tenant_a,
                content=item,
                event_type='closed_won',
                deal_value=Decimal('3000000.00'),
            )

        expected_roi = self._calc_expected_roi(10000, 400, 50, 30, 20, 20, 10, 2, 3)

        api = self._api_client(self.owner_a)
        resp = api.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        totals = self._extract_totals(data)
        self.assertEqual(totals.get('views'), 10000)
        self.assertEqual(totals.get('engagement'), 500)
        self.assertEqual(totals.get('clicks'), 20)
        self.assertEqual(totals.get('wa_lead'), 10)
        self.assertEqual(totals.get('meeting_booked'), 2)
        self.assertEqual(totals.get('closed_won'), 3)
        self.assertAlmostEqual(float(totals.get('total_deal_value', 0)), 9000000.0, places=2)

        row = self._find_content_attribution(data, item.id)
        self.assertAlmostEqual(float(row['roi_score']), expected_roi, places=2)

    # --- Area A5: AI Metrics Extractor & Quick Review (5 tests) ---

    def test_t1_a5_extractor_analyze_single_png_screenshot_offline(self):
        item = self._create_content_orm(self.tenant_a, platform='instagram', title='Promo Laser Pico')
        api = self._api_client(self.owner_a)
        upload = self._make_png_file('ig_promo_laser_pico_insights.png')
        resp = api.post('/api/v1/socify/extractor/analyze/', {'files': [upload]}, format='multipart')
        self.assertEqual(resp.status_code, 200)
        entries = self._extract_list(resp.json())
        self.assertEqual(len(entries), 1)
        entry = entries[0]
        metrics = entry.get('metrics', entry)
        for key in ('views', 'likes', 'comments', 'shares', 'saves'):
            self.assertIn(key, metrics)
            self.assertGreaterEqual(metrics[key], 0)
        self.assertIn('avg_watch_time_sec', metrics)
        self.assertGreaterEqual(float(metrics['avg_watch_time_sec']), 0.0)
        self.assertIn('retention_3s_pct', metrics)
        self.assertGreaterEqual(float(metrics['retention_3s_pct']), 0.0)
        self.assertLessEqual(float(metrics['retention_3s_pct']), 100.0)
        self.assertEqual(entry.get('extraction_source'), 'ai_screenshot')
        matches = entry.get('candidates') or entry.get('matches') or entry.get('matched_contents') or []
        self.assertTrue(any((m.get('content_id') or m.get('id')) == item.id for m in matches))
        for m in matches:
            score_val = next((m[k] for k in ('score', 'similarity', 'similarity_score') if k in m), None)
            self.assertIsNotNone(score_val, f'Kandidat match harus memiliki skor kemiripan: {m!r}')
            self.assertIsInstance(score_val, (int, float))
            self.assertGreaterEqual(float(score_val), 0.0)

    def test_t1_a5_extractor_analyze_batch_five_screenshots(self):
        self._create_content_orm(self.tenant_a, title='Batch Content Alpha')
        api = self._api_client(self.spoc_admin)
        uploads = [self._make_png_file(f'ig_insight_{i}.png', color=(200 + i * 5, 210, 220)) for i in range(5)]
        resp = api.post(
            f'/api/v1/socify/extractor/analyze/?tenant={self.tenant_a.slug}',
            {'files': uploads},
            format='multipart',
        )
        self.assertEqual(resp.status_code, 200)
        entries = self._extract_list(resp.json())
        self.assertEqual(len(entries), 5)
        for entry in entries:
            metrics = entry.get('metrics', entry)
            self.assertIsInstance(metrics['views'], int)
            for key in ('views', 'likes', 'comments', 'shares', 'saves'):
                self.assertIn(key, metrics)
                self.assertGreaterEqual(metrics[key], 0)
            self.assertIn('avg_watch_time_sec', metrics)
            self.assertGreaterEqual(float(metrics['avg_watch_time_sec']), 0.0)
            self.assertIn('retention_3s_pct', metrics)
            self.assertGreaterEqual(float(metrics['retention_3s_pct']), 0.0)
            self.assertLessEqual(float(metrics['retention_3s_pct']), 100.0)
            matches = entry.get('candidates') or entry.get('matches') or entry.get('matched_contents') or []
            for m in matches:
                score_val = next((m[k] for k in ('score', 'similarity', 'similarity_score') if k in m), None)
                self.assertIsNotNone(score_val, f'Kandidat match harus memiliki skor kemiripan: {m!r}')
                self.assertIsInstance(score_val, (int, float))
                self.assertGreaterEqual(float(score_val), 0.0)

    def test_t1_a5_extractor_analyze_screenrecord_file_offline(self):
        self._create_content_orm(self.tenant_a, platform='tiktok', title='TikTok Insight Record')
        api = self._api_client(self.owner_a)
        video = self._make_video_file('tiktok_insight_record.mp4')
        resp = api.post('/api/v1/socify/extractor/analyze/', {'files': [video]}, format='multipart')
        self.assertEqual(resp.status_code, 200)
        entries = self._extract_list(resp.json())
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].get('extraction_source'), 'ai_screenrecord')

    def test_t1_a5_extractor_confirm_quick_review_persists_snapshot(self):
        item = self._create_content_orm(self.tenant_a)
        api = self._api_client(self.owner_a)
        raw_json = {'source_file': 'ig_insight.png', 'views': 4200}
        resp = api.post(
            '/api/v1/socify/extractor/confirm/',
            {
                'content_id': item.id,
                'views': 4200,
                'likes': 210,
                'comments': 18,
                'shares': 12,
                'saves': 45,
                'avg_watch_time_sec': 14.5,
                'retention_3s_pct': 58.0,
                'extraction_source': 'ai_screenshot',
                'raw_ai_json': raw_json,
            },
            format='json',
        )
        self.assertIn(resp.status_code, (200, 201))
        snap = ContentMetricsSnapshot.objects.filter(content=item).last()
        self.assertIsNotNone(snap)
        self.assertEqual(snap.views, 4200)
        self.assertEqual(snap.likes, 210)
        self.assertEqual(snap.extraction_source, 'ai_screenshot')
        self.assertEqual(snap.raw_ai_json, raw_json)

    def test_t1_a5_extractor_fuzzy_match_ranks_matching_content_first(self):
        item_match = self._create_content_orm(
            self.tenant_a,
            platform='instagram',
            title='Panduan Skin Barrier Malam',
            hook_text='Panduan Skin Barrier Malam untuk kulit sensitif',
        )
        self._create_content_orm(
            self.tenant_a,
            platform='youtube',
            title='Jadwal Dokter Gigi',
            hook_text='Jadwal praktik dokter gigi akhir pekan',
        )
        api = self._api_client(self.owner_a)
        upload = self._make_png_file('ig_panduan_skin_barrier_malam.png')
        resp = api.post('/api/v1/socify/extractor/analyze/', {'files': [upload]}, format='multipart')
        self.assertEqual(resp.status_code, 200)
        entry = self._extract_list(resp.json())[0]
        matches = entry.get('candidates') or entry.get('matches') or entry.get('matched_contents') or []
        self.assertGreaterEqual(len(matches), 1)
        top_id = matches[0].get('content_id') or matches[0].get('id')
        self.assertEqual(top_id, item_match.id)

    # --- Area A6: AI Strategist (BrandInsightMemory) & Script Generator (5 tests) ---

    def test_t1_a6_strategist_evaluate_classifies_top_average_underperformer(self):
        c_top = self._create_content_orm(self.tenant_a, title='Top Performer Content')
        ContentMetricsSnapshot.objects.create(content=c_top, views=20000, likes=1200, comments=200, shares=150, saves=250)
        for _ in range(3):
            AttributionEvent.objects.create(tenant=self.tenant_a, content=c_top, event_type='closed_won', deal_value=Decimal('2500000'))

        c_mid = self._create_content_orm(self.tenant_a, title='Average Performer Content')
        ContentMetricsSnapshot.objects.create(content=c_mid, views=5000, likes=200, comments=25, shares=15, saves=30)
        AttributionEvent.objects.create(tenant=self.tenant_a, content=c_mid, event_type='wa_lead')

        c_low = self._create_content_orm(self.tenant_a, title='Underperformer Content')
        ContentMetricsSnapshot.objects.create(content=c_low, views=1500, likes=10, comments=2, shares=1, saves=2)

        api = self._api_client(self.owner_a)
        resp = api.post('/api/v1/socify/strategist/evaluate/', {}, format='json')
        self.assertEqual(resp.status_code, 200)

        memories = BrandInsightMemory.objects.filter(tenant=self.tenant_a)
        tiers = set(memories.values_list('performance_tier', flat=True))
        self.assertEqual(tiers, {'top_performer', 'average', 'underperformer'})
        for mem in memories:
            self.assertTrue(mem.insight_summary.strip())
            self.assertTrue(mem.recommended_action.strip())

    def test_t1_a6_script_generator_uses_business_dna_and_insight_memory_offline(self):
        BrandInsightMemory.objects.create(
            tenant=self.tenant_a,
            performance_tier='top_performer',
            hook_pattern='3 Alasan Kulit Kusam',
            insight_summary='Hook berbasis 3 alasan klinis mendorong 5% engagement.',
            recommended_action='Ulangi pola edukasi terstruktur dengan CTA konsultasi WA.',
            roi_score=78.5,
        )
        BrandInsightMemory.objects.create(
            tenant=self.tenant_a,
            performance_tier='underperformer',
            hook_pattern='Diskon Flat Tanpa Edukasi',
            insight_summary='Promo langsung tanpa edukasi memiliki retensi rendah.',
            recommended_action='Hindari hard sell mentah tanpa masalah pasien.',
            roi_score=4.2,
        )

        api = self._api_client(self.owner_a)
        resp = api.post(
            '/api/v1/socify/strategist/generate/',
            {
                'topic': 'Laser Rejuvenation Pico',
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'goal': 'wa_lead',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        hook = data.get('hook') or data.get('hook_text') or ''
        script_body = data.get('script_body') or ''
        cta = data.get('cta') or ''
        title = data.get('title') or data.get('idea') or ''
        self.assertTrue(hook.strip())
        self.assertTrue(script_body.strip())
        self.assertTrue(title.strip())
        combined = f'{title}\n{hook}\n{script_body}\n{cta}\n{json.dumps(data)}'
        self._assert_no_emojis(combined)

    def test_t1_a6_script_generator_supports_all_platforms_and_pillars(self):
        api = self._api_client(self.spoc_admin)
        for platform, pillar, fmt in (
            ('linkedin', 'studi_kasus', 'carousel'),
            ('youtube', 'hard_sell', 'short'),
        ):
            resp = api.post(
                f'/api/v1/socify/strategist/generate/?tenant={self.tenant_b.slug}',
                {
                    'topic': 'Corporate Dental Checkup',
                    'platform': platform,
                    'content_pillar': pillar,
                    'format': fmt,
                    'goal': 'meeting_booked',
                },
                format='json',
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertTrue((data.get('script_body') or '').strip())
            self._assert_no_emojis(json.dumps(data))

    def test_t1_a6_strategist_evaluate_idempotent_or_clean_update(self):
        c_top = self._create_content_orm(self.tenant_a, title='Repeat Eval Content')
        ContentMetricsSnapshot.objects.create(content=c_top, views=12000, likes=700, comments=60, shares=40, saves=100)
        api = self._api_client(self.owner_a)
        r1 = api.post('/api/v1/socify/strategist/evaluate/', {}, format='json')
        r2 = api.post('/api/v1/socify/strategist/evaluate/', {}, format='json')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r2.status_code, 200)
        self.assertGreaterEqual(BrandInsightMemory.objects.filter(tenant=self.tenant_a, content=c_top).count(), 1)

    def test_t1_a6_script_generator_without_prior_memory_still_works(self):
        self.assertEqual(BrandInsightMemory.objects.filter(tenant=self.tenant_b).count(), 0)
        api = self._api_client(self.spoc_admin)
        resp = api.post(
            f'/api/v1/socify/strategist/generate/?tenant={self.tenant_b.slug}',
            {
                'topic': 'Perawatan Gigi Sensitif',
                'platform': 'tiktok',
                'content_pillar': 'edukasi',
                'format': 'short',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue((data.get('script_body') or '').strip())
        self._assert_no_emojis(json.dumps(data))

    # --- Area A7: SPOC Operational UI & Sidebar Navigation (5 tests) ---

    def test_t1_a7_socify_dashboard_renders_all_modules_daisyui_lucide_zero_emoji(self):
        item = self._create_content_orm(self.tenant_a, title='UI Smoke Content')
        ContentMetricsSnapshot.objects.create(content=item, views=2500, likes=120)
        AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='wa_lead')
        BrandInsightMemory.objects.create(
            tenant=self.tenant_a,
            content=item,
            performance_tier='top_performer',
            insight_summary='Insight UI test',
        )
        self.client.force_login(self.owner_a)
        resp = self.client.get('/dashboard/socify/')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self._assert_daisyui_lucide(html)
        lowered = html.lower()
        self.assertIn('kanban', lowered)
        self.assertTrue(
            any(tok in lowered for tok in ('chart', 'grafik', 'growth', 'pertumbuhan', 'time-series', 'timeseries', '<svg')),
            'Workspace dashboard harus memuat bagian atau hook grafik pertumbuhan.',
        )
        self.assertIn('extractor', lowered)
        self.assertIn('strategist', lowered)
        self.assertIn('attribution', lowered)
        self.assertIn('/dashboard/socify/report/csv/', html)

    def test_t1_a7_dashboard_sidebar_shows_socify_link_for_spoc_and_owner(self):
        self.client.force_login(self.spoc_admin)
        spoc_resp = self.client.get(f'/dashboard/?tenant={self.tenant_a.slug}')
        self.assertEqual(spoc_resp.status_code, 200)
        spoc_html = spoc_resp.content.decode('utf-8')
        self.assertIn('/dashboard/socify/', spoc_html)
        self._assert_no_emojis(spoc_html)

        self.client.force_login(self.owner_a)
        owner_resp = self.client.get('/dashboard/')
        self.assertEqual(owner_resp.status_code, 200)
        owner_html = owner_resp.content.decode('utf-8')
        self.assertIn('/dashboard/socify/', owner_html)
        self._assert_no_emojis(owner_html)

    def test_t1_a7_cs_wa_funnel_sidebar_shows_socify_link_for_spoc_and_owner(self):
        self.client.force_login(self.spoc_admin)
        spoc_resp = self.client.get(f'/dashboard/cs-wa-funnel/?tenant={self.tenant_a.slug}')
        self.assertEqual(spoc_resp.status_code, 200)
        spoc_html = spoc_resp.content.decode('utf-8')
        self.assertIn('/dashboard/socify/', spoc_html)
        self._assert_no_emojis(spoc_html)

        self.client.force_login(self.owner_a)
        owner_resp = self.client.get('/dashboard/cs-wa-funnel/')
        self.assertEqual(owner_resp.status_code, 200)
        owner_html = owner_resp.content.decode('utf-8')
        self.assertIn('/dashboard/socify/', owner_html)
        self._assert_no_emojis(owner_html)

    def test_t1_a7_socify_dashboard_displays_tenant_scoped_content_and_roi(self):
        self._create_content_orm(self.tenant_a, title='Alpha Unique Hook')
        self._create_content_orm(self.tenant_b, title='Beta Unique Hook')

        self.client.force_login(self.owner_a)
        resp = self.client.get('/dashboard/socify/')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertIn('Alpha Unique Hook', html)
        self.assertNotIn('Beta Unique Hook', html)

    def test_t1_a7_socify_dashboard_spoc_tenant_switcher_lists_active_tenants(self):
        self.client.force_login(self.spoc_admin)
        resp = self.client.get(f'/dashboard/socify/?tenant={self.tenant_b.slug}')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertIn(self.tenant_a.slug, html)
        self.assertIn(self.tenant_b.slug, html)
        self.assertNotIn(self.tenant_inactive.slug, html)

    # --- Area A8: Operational Export Report (5 tests) ---

    def test_t1_a8_print_report_renders_a4_html_with_metrics_and_zero_emojis(self):
        t0 = timezone.now() - timedelta(days=10)
        item = self._create_content_orm(self.tenant_a, title='Print Summary Reel', published_at=t0)
        ContentMetricsSnapshot.objects.create(content=item, recorded_at=t0 + timedelta(days=1), views=1500, likes=90)
        ContentMetricsSnapshot.objects.create(content=item, recorded_at=t0 + timedelta(days=7), views=6500, likes=410)
        AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='closed_won', deal_value=Decimal('5000000'))

        self.client.force_login(self.owner_a)
        resp = self.client.get('/dashboard/socify/report/print/')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self._assert_daisyui_lucide(html)
        self.assertIn(self.tenant_a.company_name, html)
        self.assertIn('Print Summary Reel', html)

    def test_t1_a8_csv_export_returns_utf8_bom_and_accurate_rows(self):
        item = self._create_content_orm(self.tenant_a, title='CSV Export Content', utm_code='soc-csv-1001')
        ContentMetricsSnapshot.objects.create(content=item, views=4000, likes=200, comments=20, shares=10, saves=30)
        AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='wa_lead')

        self.client.force_login(self.owner_a)
        resp = self.client.get('/dashboard/socify/report/csv/')
        self.assertEqual(resp.status_code, 200)
        self.assertIn('text/csv', resp['Content-Type'])
        self.assertIn('attachment', resp['Content-Disposition'])
        self.assertIn('.csv', resp['Content-Disposition'])

        rows = self._assert_csv_safe_and_bom(resp.content)
        flat = '\n'.join(','.join(r) for r in rows)
        self.assertIn('CSV Export Content', flat)
        self.assertIn('soc-csv-1001', flat)

    def test_t1_a8_save_report_document_creates_report_in_dashboard_reports(self):
        item = self._create_content_orm(self.tenant_a, title='Saved Doc Content')
        ContentMetricsSnapshot.objects.create(content=item, views=3000, likes=150)

        before = ReportDocument.objects.filter(tenant=self.tenant_a).count()
        self.client.force_login(self.owner_a)
        resp = self.client.post('/dashboard/socify/report/save-document/', {})
        self.assertIn(resp.status_code, (200, 201, 302))
        after = ReportDocument.objects.filter(tenant=self.tenant_a).count()
        self.assertEqual(after, before + 1)

        latest = ReportDocument.objects.filter(tenant=self.tenant_a).first()
        self.assertTrue(latest.title.strip())
        self.assertTrue(latest.executive_summary.strip())

        dash_resp = self.client.get('/dashboard/')
        self.assertEqual(dash_resp.status_code, 200)
        self.assertIn(latest.title, dash_resp.content.decode('utf-8'))

    def test_t1_a8_spoc_admin_exports_csv_and_print_for_selected_tenant(self):
        self._create_content_orm(self.tenant_a, title='Alpha Secret Title')
        self._create_content_orm(self.tenant_b, title='Beta Public Export Title')

        self.client.force_login(self.spoc_admin)
        csv_resp = self.client.get(f'/dashboard/socify/report/csv/?tenant={self.tenant_b.slug}')
        self.assertEqual(csv_resp.status_code, 200)
        rows = self._assert_csv_safe_and_bom(csv_resp.content)
        csv_text = '\n'.join(','.join(r) for r in rows)
        self.assertIn('Beta Public Export Title', csv_text)
        self.assertNotIn('Alpha Secret Title', csv_text)

        print_resp = self.client.get(f'/dashboard/socify/report/print/?tenant={self.tenant_b.slug}')
        self.assertEqual(print_resp.status_code, 200)
        print_html = print_resp.content.decode('utf-8')
        self.assertIn('Beta Public Export Title', print_html)
        self.assertNotIn('Alpha Secret Title', print_html)

    def test_t1_a8_saved_report_document_downloadable_via_existing_portal_route(self):
        self._create_content_orm(self.tenant_a, title='Downloadable Report Source')
        self.client.force_login(self.owner_a)
        save_resp = self.client.post('/dashboard/socify/report/save-document/', {})
        self.assertIn(save_resp.status_code, (200, 201, 302))
        doc = ReportDocument.objects.filter(tenant=self.tenant_a).first()
        self.assertIsNotNone(doc)

        dl_resp = self.client.get(f'/dashboard/reports/{doc.id}/download/')
        self.assertEqual(dl_resp.status_code, 200)
        dl_html = dl_resp.content.decode('utf-8')
        self.assertIn(self.tenant_a.company_name, dl_html)
        self._assert_no_emojis(dl_html)


# ============================================================================
# TIER 2: BOUNDARY, NEGATIVE, SECURITY, & ZERO-DIVISION TESTS (42 TESTS)
# ============================================================================


@override_settings(PASSWORD_HASHERS=FAST_TEST_HASHERS)
class Tier2BoundaryCornerTests(SocifyE2EBaseMixin, TestCase):
    """42 boundary, negative, security, cross-tenant, and zero-division tests."""

    # --- Area A1: RBAC & Isolation Negative/Security (6 tests) ---

    def test_t2_a1_unauthenticated_redirected_on_html_and_denied_on_apis(self):
        for url in (
            '/dashboard/socify/',
            '/dashboard/socify/report/print/',
            '/dashboard/socify/report/csv/',
        ):
            resp = self.client.get(url, follow=False)
            self.assertEqual(resp.status_code, 302)
            self.assertIn('/login/', resp['Location'])

        post_doc = self.client.post('/dashboard/socify/report/save-document/', {}, follow=False)
        self.assertEqual(post_doc.status_code, 302)
        self.assertIn('/login/', post_doc['Location'])

        anon_api = self._api_client(None)
        for method, url in (
            ('get', '/api/v1/socify/contents/'),
            ('post', '/api/v1/socify/extractor/analyze/'),
            ('post', '/api/v1/socify/strategist/generate/'),
        ):
            resp = getattr(anon_api, method)(url)
            self.assertIn(resp.status_code, (401, 403))

    def test_t2_a1_creative_lead_denied_403_on_all_socify_html_api_and_export(self):
        self.client.force_login(self.creative_lead)
        for url in (
            '/dashboard/socify/',
            '/dashboard/socify/report/print/',
            '/dashboard/socify/report/csv/',
        ):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post('/dashboard/socify/report/save-document/', {}).status_code, 403)

        api = self._api_client(self.creative_lead)
        for method, url in (
            ('get', '/api/v1/socify/contents/'),
            ('post', '/api/v1/socify/contents/'),
            ('get', '/api/v1/socify/attribution/summary/'),
            ('post', '/api/v1/socify/extractor/analyze/'),
            ('post', '/api/v1/socify/strategist/evaluate/'),
            ('post', '/api/v1/socify/strategist/generate/'),
        ):
            self.assertEqual(getattr(api, method)(url, {}, format='json').status_code, 403)

    def test_t2_a1_tech_lead_denied_403_on_all_socify_html_api_and_export(self):
        self.client.force_login(self.tech_lead)
        for url in (
            '/dashboard/socify/',
            '/dashboard/socify/report/print/',
            '/dashboard/socify/report/csv/',
        ):
            self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post('/dashboard/socify/report/save-document/', {}).status_code, 403)

        api = self._api_client(self.tech_lead)
        for method, url in (
            ('get', '/api/v1/socify/contents/'),
            ('get', '/api/v1/socify/attribution/summary/'),
            ('post', '/api/v1/socify/strategist/generate/'),
        ):
            self.assertEqual(getattr(api, method)(url, {}, format='json').status_code, 403)

    def test_t2_a1_unbound_owner_denied_403_everywhere(self):
        self.client.force_login(self.unbound_owner)
        self.assertEqual(self.client.get('/dashboard/socify/').status_code, 403)
        self.assertEqual(self.client.get('/dashboard/socify/report/csv/').status_code, 403)

        api = self._api_client(self.unbound_owner)
        self.assertEqual(api.get('/api/v1/socify/contents/').status_code, 403)

    def test_t2_a1_owner_cross_tenant_query_param_and_object_pk_blocked_403_or_404(self):
        item_b = self._create_content_orm(self.tenant_b, title='Protected Beta Content')
        self.client.force_login(self.owner_a)
        self.assertEqual(self.client.get(f'/dashboard/socify/?tenant={self.tenant_b.slug}').status_code, 403)

        api = self._api_client(self.owner_a)
        self.assertEqual(api.get(f'/api/v1/socify/contents/?tenant={self.tenant_b.slug}').status_code, 403)
        self.assertIn(api.get(f'/api/v1/socify/contents/{item_b.id}/').status_code, (403, 404))
        self.assertIn(
            api.patch(f'/api/v1/socify/contents/{item_b.id}/', {'title': 'Hacked'}, format='json').status_code,
            (403, 404),
        )
        self.assertIn(api.delete(f'/api/v1/socify/contents/{item_b.id}/').status_code, (403, 404))
        self.assertIn(api.get(f'/api/v1/socify/contents/{item_b.id}/snapshots/').status_code, (403, 404))

        item_b.refresh_from_db()
        self.assertEqual(item_b.title, 'Protected Beta Content')

    def test_t2_a1_spoc_inactive_or_nonexistent_tenant_handled_safely(self):
        self.client.force_login(self.spoc_admin)
        for bad_slug in ('nonexistent-slug', self.tenant_inactive.slug):
            resp = self.client.get(f'/dashboard/socify/?tenant={bad_slug}')
            self.assertNotEqual(resp.status_code, 500)
            self.assertIn(resp.status_code, (200, 404))
            self.assertNotIn(self.tenant_inactive.company_name, resp.content.decode('utf-8'))

    # --- Area A2: Master Content (ContentItem) Boundary & Negative (5 tests) ---

    def test_t2_a2_invalid_platform_pillar_format_status_rejected_400(self):
        api = self._api_client(self.owner_a)
        resp = api.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'facebook',
                'content_pillar': 'spam',
                'format': 'story',
                'status': 'archived',
                'hook_text': 'Invalid choice test',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(ContentItem.objects.filter(tenant=self.tenant_a).count(), 0)

    def test_t2_a2_missing_required_hook_text_rejected_400(self):
        api = self._api_client(self.owner_a)
        resp = api.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'hook_text': '   ',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(ContentItem.objects.filter(tenant=self.tenant_a).count(), 0)

    def test_t2_a2_duplicate_utm_code_rejected_400(self):
        self._create_content_orm(self.tenant_a, utm_code='soc-dup-001')
        api_b = self._api_client(self.owner_b)
        resp = api_b.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'tiktok',
                'content_pillar': 'edukasi',
                'format': 'short',
                'hook_text': 'Duplicate UTM check',
                'utm_code': 'soc-dup-001',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 400)

    def test_t2_a2_invalid_post_url_or_target_url_scheme_rejected_400(self):
        api = self._api_client(self.owner_a)
        r1 = api.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'hook_text': 'XSS URL probe',
                'post_url': 'javascript:alert(1)',
            },
            format='json',
        )
        self.assertEqual(r1.status_code, 400)

        r2 = api.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'hook_text': 'Data URL probe',
                'target_url': 'data:text/html,<script>alert(1)</script>',
            },
            format='json',
        )
        self.assertEqual(r2.status_code, 400)

    def test_t2_a2_owner_cannot_spoof_tenant_field_in_create_payload(self):
        api = self._api_client(self.owner_a)
        resp = api.post(
            '/api/v1/socify/contents/',
            {
                'tenant': str(self.tenant_b.id),
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'hook_text': 'Tenant spoof probe',
            },
            format='json',
        )
        self.assertIn(resp.status_code, (400, 403))
        self.assertEqual(ContentItem.objects.filter(tenant=self.tenant_b).count(), 0)

    # --- Area A3: Time-Series Metrics Boundary & Zero-Division (5 tests) ---

    def test_t2_a3_negative_metrics_or_retention_over_100_rejected_400(self):
        item = self._create_content_orm(self.tenant_a)
        api = self._api_client(self.owner_a)
        for bad_payload in (
            {'views': -50, 'likes': 10},
            {'views': 100, 'likes': -1},
            {'views': 100, 'retention_3s_pct': 150.0},
            {'views': 100, 'retention_3s_pct': -10.0},
            {'views': 100, 'avg_watch_time_sec': -2.0},
        ):
            resp = api.post(f'/api/v1/socify/contents/{item.id}/snapshots/', bad_payload, format='json')
            self.assertEqual(resp.status_code, 400)
        self.assertEqual(ContentMetricsSnapshot.objects.filter(content=item).count(), 0)

    def test_t2_a3_zero_views_with_zero_engagement_no_zero_division(self):
        item = self._create_content_orm(self.tenant_a)
        ContentMetricsSnapshot.objects.create(content=item, views=0, likes=0, comments=0, shares=0, saves=0)

        api = self._api_client(self.owner_a)
        snap_resp = api.get(f'/api/v1/socify/contents/{item.id}/snapshots/')
        self.assertEqual(snap_resp.status_code, 200)
        snap = self._extract_list(snap_resp.json())[0]
        self.assertEqual(snap['engagement_rate_pct'], 0.0)

        summary_resp = api.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(summary_resp.status_code, 200)
        row = self._find_content_attribution(summary_resp.json(), item.id)
        self.assertEqual(float(row['roi_score']), 0.0)

    def test_t2_a3_snapshot_on_unpublished_content_without_published_at(self):
        item = self._create_content_orm(self.tenant_a, status='approval', published_at=None)
        t0 = timezone.now() - timedelta(days=6)
        ContentMetricsSnapshot.objects.create(content=item, recorded_at=t0, views=100)
        ContentMetricsSnapshot.objects.create(content=item, recorded_at=t0 + timedelta(days=5), views=500)

        api = self._api_client(self.owner_a)
        resp = api.get(f'/api/v1/socify/contents/{item.id}/snapshots/')
        self.assertEqual(resp.status_code, 200)
        series = self._extract_list(resp.json())
        self.assertEqual([s['day_offset'] for s in series], [0, 5])

    def test_t2_a3_cross_tenant_snapshot_creation_blocked(self):
        item_b = self._create_content_orm(self.tenant_b)
        api = self._api_client(self.owner_a)
        resp = api.post(f'/api/v1/socify/contents/{item_b.id}/snapshots/', {'views': 100}, format='json')
        self.assertIn(resp.status_code, (403, 404))
        self.assertEqual(ContentMetricsSnapshot.objects.filter(content=item_b).count(), 0)

    def test_t2_a3_invalid_extraction_source_rejected_400(self):
        item = self._create_content_orm(self.tenant_a)
        api = self._api_client(self.owner_a)
        resp = api.post(
            f'/api/v1/socify/contents/{item.id}/snapshots/',
            {'views': 200, 'extraction_source': 'magic_guess'},
            format='json',
        )
        self.assertEqual(resp.status_code, 400)

    # --- Area A4: Shortlink, Webhook Security, & ROI Edge Cases (6 tests) ---

    def test_t2_a4_unknown_utm_code_shortlink_returns_404(self):
        before = AttributionEvent.objects.count()
        resp = self.client.get('/r/does-not-exist-999/', follow=False)
        self.assertEqual(resp.status_code, 404)
        self.assertEqual(AttributionEvent.objects.count(), before)

    def test_t2_a4_shortlink_prevents_open_redirect_to_malicious_scheme(self):
        item_js = self._create_content_orm(
            self.tenant_a,
            utm_code='soc-xss-redirect',
            target_url='javascript:alert(document.domain)',
            post_url='',
        )
        resp_js = self.client.get(f'/r/{item_js.utm_code}/', follow=False)
        self.assertIn(resp_js.status_code, (302, 400))
        if resp_js.status_code == 302:
            self.assertFalse(resp_js['Location'].lower().startswith('javascript:'))

        item_proto = self._create_content_orm(
            self.tenant_a,
            utm_code='soc-proto-redirect',
            target_url='//evil.example.com/phish',
            post_url='',
        )
        resp_proto = self.client.get(f'/r/{item_proto.utm_code}/', follow=False)
        self.assertIn(resp_proto.status_code, (302, 400))
        if resp_proto.status_code == 302:
            self.assertFalse(resp_proto['Location'].startswith('//evil.example.com'))

    def test_t2_a4_webhook_missing_signature_returns_401_and_bad_hmac_returns_403(self):
        item = self._create_content_orm(self.tenant_a)
        raw_body = json.dumps({'content_id': item.id, 'event_type': 'wa_lead'}).encode('utf-8')

        missing_sig = self.client.post(
            '/api/v1/attribution/',
            data=raw_body,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_a.slug,
            HTTP_X_TENANT_API_KEY=self.tenant_a.api_key,
        )
        self.assertIn(missing_sig.status_code, (401, 403))

        bad_sig = self.client.post(
            '/api/v1/attribution/',
            data=raw_body,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_a.slug,
            HTTP_X_TENANT_API_KEY=self.tenant_a.api_key,
            HTTP_X_MDT_SIGNATURE='deadbeef0000',
        )
        self.assertIn(bad_sig.status_code, (401, 403))
        self.assertEqual(AttributionEvent.objects.filter(content=item).count(), 0)

    def test_t2_a4_webhook_cross_tenant_content_id_rejected(self):
        item_b = self._create_content_orm(self.tenant_b)
        resp = self._post_signed_attribution(
            self.tenant_a,
            {'content_id': item_b.id, 'event_type': 'wa_lead', 'lead_phone': '08123456789'},
        )
        self.assertIn(resp.status_code, (400, 403, 404))
        self.assertEqual(AttributionEvent.objects.filter(content=item_b).count(), 0)

    def test_t2_a4_webhook_rejects_invalid_event_type_or_negative_deal_value(self):
        item = self._create_content_orm(self.tenant_a)
        r_bad_evt = self._post_signed_attribution(
            self.tenant_a,
            {'content_id': item.id, 'event_type': 'click_fake'},
        )
        self.assertEqual(r_bad_evt.status_code, 400)

        r_neg_deal = self._post_signed_attribution(
            self.tenant_a,
            {'content_id': item.id, 'event_type': 'closed_won', 'deal_value': -1000},
        )
        self.assertEqual(r_neg_deal.status_code, 400)
        self.assertEqual(AttributionEvent.objects.filter(content=item).count(), 0)

    def test_t2_a4_roi_score_zero_leads_with_direct_closing_and_empty_tenant(self):
        api_spoc = self._api_client(self.spoc_admin)
        empty_resp = api_spoc.get(f'/api/v1/socify/attribution/summary/?tenant={self.tenant_b.slug}')
        self.assertEqual(empty_resp.status_code, 200)
        totals = self._extract_totals(empty_resp.json())
        self.assertEqual(totals.get('views', 0), 0)
        self.assertEqual(totals.get('closed_won', 0), 0)

        item = self._create_content_orm(self.tenant_a)
        for _ in range(2):
            AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='closed_won', deal_value=Decimal('1000000'))
        api_a = self._api_client(self.owner_a)
        resp = api_a.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(resp.status_code, 200)
        row = self._find_content_attribution(resp.json(), item.id)
        expected = self._calc_expected_roi(0, 0, 0, 0, 0, 0, 0, 0, 2)
        self.assertAlmostEqual(float(row['roi_score']), expected, places=2)

    # --- Area A5: AI Metrics Extractor Boundary & Negative (5 tests) ---

    def test_t2_a5_extractor_zero_files_rejected_400(self):
        api = self._api_client(self.owner_a)
        resp = api.post('/api/v1/socify/extractor/analyze/', {}, format='multipart')
        self.assertEqual(resp.status_code, 400)

    def test_t2_a5_extractor_over_five_files_rejected_400(self):
        api = self._api_client(self.owner_a)
        uploads = [self._make_png_file(f'too_many_{i}.png') for i in range(6)]
        resp = api.post('/api/v1/socify/extractor/analyze/', {'files': uploads}, format='multipart')
        self.assertEqual(resp.status_code, 400)

    def test_t2_a5_extractor_disallowed_file_type_rejected_400(self):
        api = self._api_client(self.owner_a)
        bad_file = SimpleUploadedFile('malicious.exe', b'MZ\x90\x00', content_type='application/x-msdownload')
        resp = api.post('/api/v1/socify/extractor/analyze/', {'files': [bad_file]}, format='multipart')
        self.assertEqual(resp.status_code, 400)

    def test_t2_a5_extractor_corrupted_png_bytes_handled_gracefully(self):
        api = self._api_client(self.owner_a)
        broken = SimpleUploadedFile('broken.png', b'NOT_A_PNG_12345', content_type='image/png')
        resp = api.post('/api/v1/socify/extractor/analyze/', {'files': [broken]}, format='multipart')
        self.assertNotEqual(resp.status_code, 500)
        self.assertIn(resp.status_code, (200, 400))

    def test_t2_a5_extractor_confirm_cross_tenant_content_id_blocked(self):
        item_b = self._create_content_orm(self.tenant_b)
        api = self._api_client(self.owner_a)
        resp = api.post(
            '/api/v1/socify/extractor/confirm/',
            {
                'content_id': item_b.id,
                'views': 999,
                'likes': 50,
                'extraction_source': 'ai_screenshot',
            },
            format='json',
        )
        self.assertIn(resp.status_code, (403, 404))
        self.assertEqual(ContentMetricsSnapshot.objects.filter(content=item_b).count(), 0)

    # --- Area A6: AI Strategist & Script Generator Boundary & Negative (5 tests) ---

    def test_t2_a6_strategist_evaluate_on_empty_tenant_no_crash(self):
        api = self._api_client(self.spoc_admin)
        resp = api.post(f'/api/v1/socify/strategist/evaluate/?tenant={self.tenant_b.slug}', {}, format='json')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(BrandInsightMemory.objects.filter(tenant=self.tenant_b).count(), 0)

    def test_t2_a6_strategist_evaluate_contents_without_snapshots_handled(self):
        self._create_content_orm(self.tenant_a, title='No Snapshot Yet')
        api = self._api_client(self.owner_a)
        resp = api.post('/api/v1/socify/strategist/evaluate/', {}, format='json')
        self.assertEqual(resp.status_code, 200)

    def test_t2_a6_script_generator_missing_topic_or_invalid_platform_rejected_400(self):
        api = self._api_client(self.owner_a)
        resp = api.post(
            '/api/v1/socify/strategist/generate/',
            {'topic': '', 'platform': 'myspace', 'content_pillar': 'edukasi', 'format': 'reels'},
            format='json',
        )
        self.assertEqual(resp.status_code, 400)

    def test_t2_a6_script_generator_sanitizes_emojis_even_if_prompt_contains_emojis(self):
        api = self._api_client(self.owner_a)
        resp = api.post(
            '/api/v1/socify/strategist/generate/',
            {
                'topic': 'Promo Glowing \U0001F525\u2728',
                'platform': 'instagram',
                'content_pillar': 'hard_sell',
                'format': 'reels',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        self._assert_no_emojis(json.dumps(resp.json(), ensure_ascii=False))

    def test_t2_a6_strategist_cross_tenant_owner_cannot_read_or_generate_for_other_tenant(self):
        api = self._api_client(self.owner_a)
        r_eval = api.post(f'/api/v1/socify/strategist/evaluate/?tenant={self.tenant_b.slug}', {}, format='json')
        self.assertEqual(r_eval.status_code, 403)
        r_gen = api.post(
            f'/api/v1/socify/strategist/generate/?tenant={self.tenant_b.slug}',
            {'topic': 'Test Cross Tenant', 'platform': 'instagram'},
            format='json',
        )
        self.assertEqual(r_gen.status_code, 403)

    # --- Area A7: SPOC Operational UI Negative & Sidebar Security (5 tests) ---

    def test_t2_a7_creative_and_tech_lead_do_not_see_socify_sidebar_link_on_dashboard(self):
        for user in (self.creative_lead, self.tech_lead):
            self.client.force_login(user)
            resp = self.client.get('/dashboard/')
            self.assertEqual(resp.status_code, 200)
            self.assertNotIn('/dashboard/socify/', resp.content.decode('utf-8'))

    def test_t2_a7_creative_and_tech_lead_do_not_see_socify_sidebar_link_on_cs_wa_funnel(self):
        for user in (self.creative_lead, self.tech_lead):
            self.client.force_login(user)
            resp = self.client.get('/dashboard/cs-wa-funnel/')
            self.assertEqual(resp.status_code, 200)
            self.assertNotIn('/dashboard/socify/', resp.content.decode('utf-8'))

    def test_t2_a7_socify_dashboard_empty_state_renders_cleanly_zero_emoji(self):
        self.client.force_login(self.owner_b)
        resp = self.client.get('/dashboard/socify/')
        self.assertEqual(resp.status_code, 200)
        self._assert_daisyui_lucide(resp.content.decode('utf-8'))

    def test_t2_a7_socify_dashboard_escapes_xss_in_content_hook_and_title(self):
        raw_title = '<script>alert("xss")</script>'
        raw_hook = '<img src=x onerror=alert(1)>'
        self._create_content_orm(self.tenant_a, title=raw_title, hook_text=raw_hook)

        self.client.force_login(self.owner_a)
        resp = self.client.get('/dashboard/socify/')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertNotIn(raw_title, html)
        self.assertNotIn(raw_hook, html)
        self.assertIn(escape(raw_title), html)

    def test_t2_a7_owner_b_cannot_open_socify_dashboard_with_tenant_a_slug(self):
        self._create_content_orm(self.tenant_a, title='Alpha Confidential Marker')
        self.client.force_login(self.owner_b)
        resp = self.client.get(f'/dashboard/socify/?tenant={self.tenant_a.slug}')
        self.assertEqual(resp.status_code, 403)
        self.assertNotIn('Alpha Confidential Marker', resp.content.decode('utf-8'))

    # --- Area A8: Export Report Boundary & Security (5 tests) ---

    def test_t2_a8_csv_export_neutralizes_formula_injection(self):
        item = self._create_content_orm(
            self.tenant_a,
            title='=CMD("calc")',
            hook_text='+1+1',
        )
        AttributionEvent.objects.create(
            tenant=self.tenant_a,
            content=item,
            event_type='wa_lead',
            lead_name='@SUM(1+1)',
            source_channel='-2+3',
        )
        self.client.force_login(self.owner_a)
        resp = self.client.get('/dashboard/socify/report/csv/')
        self.assertEqual(resp.status_code, 200)
        self._assert_csv_safe_and_bom(resp.content)

    def test_t2_a8_csv_and_print_on_empty_tenant_no_crash(self):
        self.client.force_login(self.owner_b)
        csv_resp = self.client.get('/dashboard/socify/report/csv/')
        self.assertEqual(csv_resp.status_code, 200)
        self._assert_csv_safe_and_bom(csv_resp.content)

        print_resp = self.client.get('/dashboard/socify/report/print/')
        self.assertEqual(print_resp.status_code, 200)
        self._assert_no_emojis(print_resp.content.decode('utf-8'))

    def test_t2_a8_save_report_document_rejects_get_method_405(self):
        before = ReportDocument.objects.filter(tenant=self.tenant_a).count()
        self.client.force_login(self.owner_a)
        resp = self.client.get('/dashboard/socify/report/save-document/')
        self.assertEqual(resp.status_code, 405)
        self.assertEqual(ReportDocument.objects.filter(tenant=self.tenant_a).count(), before)

    def test_t2_a8_export_endpoints_block_cross_tenant_owner_and_creative_lead(self):
        self.client.force_login(self.owner_a)
        self.assertEqual(self.client.get(f'/dashboard/socify/report/print/?tenant={self.tenant_b.slug}').status_code, 403)
        self.assertEqual(self.client.get(f'/dashboard/socify/report/csv/?tenant={self.tenant_b.slug}').status_code, 403)
        self.assertEqual(self.client.post(f'/dashboard/socify/report/save-document/?tenant={self.tenant_b.slug}', {}).status_code, 403)

        self.client.force_login(self.creative_lead)
        self.assertEqual(self.client.get('/dashboard/socify/report/print/').status_code, 403)
        self.assertEqual(self.client.get('/dashboard/socify/report/csv/').status_code, 403)
        self.assertEqual(self.client.post('/dashboard/socify/report/save-document/', {}).status_code, 403)

    def test_t2_a8_print_report_escapes_html_and_strips_emojis_from_content(self):
        raw = 'Promo <b>Bold</b> \U0001F680'
        self._create_content_orm(self.tenant_a, title=raw, hook_text='Hook aman tanpa tag')
        self.client.force_login(self.owner_a)
        resp = self.client.get('/dashboard/socify/report/print/')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self.assertNotIn('<b>Bold</b>', html)
        self.assertIn(escape('<b>Bold</b>'), html)
        self._assert_no_emojis(html)


# ============================================================================
# TIER 3: PAIRWISE CROSS-FEATURE INTEGRATION TESTS (12 TESTS)
# ============================================================================


@override_settings(PASSWORD_HASHERS=FAST_TEST_HASHERS)
class Tier3PairwiseIntegrationTests(SocifyE2EBaseMixin, TestCase):
    """12 pairwise cross-feature integration tests across Areas A1-A8."""

    def test_t3_a2_a4_create_content_then_shortlink_click_and_attribution_summary(self):
        api = self._api_client(self.owner_a)
        create_resp = api.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'title': 'Pairwise A2+A4 Content',
                'hook_text': 'Klik link di bio untuk konsultasi.',
                'target_url': 'https://klinik.example.com/konsultasi',
                'status': 'published',
            },
            format='json',
        )
        self.assertEqual(create_resp.status_code, 201)
        content_id = create_resp.json()['id']
        utm_code = create_resp.json()['utm_code']

        click_resp = self.client.get(f'/r/{utm_code}/', follow=False)
        self.assertEqual(click_resp.status_code, 302)

        summary_resp = api.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(summary_resp.status_code, 200)
        row = self._find_content_attribution(summary_resp.json(), content_id)
        self.assertEqual(row['clicks'], 1)

    def test_t3_a3_a4_time_series_snapshots_plus_webhook_events_drive_roi_progression(self):
        t0 = timezone.now() - timedelta(days=10)
        item = self._create_content_orm(self.tenant_a, published_at=t0)
        api = self._api_client(self.owner_a)

        api.post(
            f'/api/v1/socify/contents/{item.id}/snapshots/',
            {'recorded_at': (t0 + timedelta(days=1)).isoformat(), 'views': 2000, 'likes': 40},
            format='json',
        )
        r_before = api.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(r_before.status_code, 200)
        roi_before = float(self._find_content_attribution(r_before.json(), item.id)['roi_score'])

        api.post(
            f'/api/v1/socify/contents/{item.id}/snapshots/',
            {'recorded_at': (t0 + timedelta(days=7)).isoformat(), 'views': 8000, 'likes': 320, 'comments': 40, 'shares': 20, 'saves': 20},
            format='json',
        )
        self._post_signed_attribution(self.tenant_a, {'content_id': item.id, 'event_type': 'wa_lead', 'lead_phone': '0812000111'})
        self._post_signed_attribution(self.tenant_a, {'content_id': item.id, 'event_type': 'closed_won', 'lead_phone': '0812000111', 'deal_value': 2500000})

        r_after = api.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(r_after.status_code, 200)
        roi_after = float(self._find_content_attribution(r_after.json(), item.id)['roi_score'])
        expected_after = self._calc_expected_roi(8000, 320, 40, 20, 20, 0, 1, 0, 1)
        self.assertGreater(roi_after, roi_before)
        self.assertAlmostEqual(roi_after, expected_after, places=2)

    def test_t3_a5_a3_extractor_analyze_and_confirm_populates_time_series(self):
        item = self._create_content_orm(self.tenant_a, title='Extractor To TimeSeries')
        api = self._api_client(self.owner_a)
        analyze_resp = api.post(
            '/api/v1/socify/extractor/analyze/',
            {'files': [self._make_png_file('extractor_to_timeseries.png')]},
            format='multipart',
        )
        self.assertEqual(analyze_resp.status_code, 200)
        extracted = self._extract_list(analyze_resp.json())[0]
        metrics = extracted.get('metrics', extracted)

        confirm_resp = api.post(
            '/api/v1/socify/extractor/confirm/',
            {
                'content_id': item.id,
                'views': metrics['views'],
                'likes': metrics['likes'],
                'comments': metrics['comments'],
                'shares': metrics['shares'],
                'saves': metrics['saves'],
                'avg_watch_time_sec': metrics['avg_watch_time_sec'],
                'retention_3s_pct': metrics['retention_3s_pct'],
                'extraction_source': 'ai_screenshot',
                'raw_ai_json': metrics,
            },
            format='json',
        )
        self.assertIn(confirm_resp.status_code, (200, 201))

        series_resp = api.get(f'/api/v1/socify/contents/{item.id}/snapshots/')
        self.assertEqual(series_resp.status_code, 200)
        series = self._extract_list(series_resp.json())
        self.assertEqual(len(series), 1)
        self.assertEqual(series[0]['extraction_source'], 'ai_screenshot')
        self.assertEqual(series[0]['raw_ai_json'], metrics)

    def test_t3_a3_a6_snapshots_and_attribution_drive_strategist_classification(self):
        c_high = self._create_content_orm(self.tenant_a, title='High Converting Laser Hook', hook_text='Rahasia Laser Aman Dokter')
        ContentMetricsSnapshot.objects.create(content=c_high, views=15000, likes=900, comments=120, shares=90, saves=150)
        AttributionEvent.objects.create(tenant=self.tenant_a, content=c_high, event_type='closed_won', deal_value=Decimal('6000000'))

        c_low = self._create_content_orm(self.tenant_a, title='Low Converting Static Post', hook_text='Info Jam Buka Klinik')
        ContentMetricsSnapshot.objects.create(content=c_low, views=1200, likes=8, comments=0, shares=0, saves=1)

        api = self._api_client(self.owner_a)
        eval_resp = api.post('/api/v1/socify/strategist/evaluate/', {}, format='json')
        self.assertEqual(eval_resp.status_code, 200)
        self.assertTrue(BrandInsightMemory.objects.filter(tenant=self.tenant_a, content=c_high, performance_tier='top_performer').exists())
        self.assertTrue(BrandInsightMemory.objects.filter(tenant=self.tenant_a, content=c_low, performance_tier='underperformer').exists())

        gen_resp = api.post(
            '/api/v1/socify/strategist/generate/',
            {'topic': 'Laser Flek Hitam', 'platform': 'instagram', 'content_pillar': 'edukasi', 'format': 'reels'},
            format='json',
        )
        self.assertEqual(gen_resp.status_code, 200)
        self._assert_no_emojis(json.dumps(gen_resp.json()))

    def test_t3_a6_a2_generated_script_saved_as_new_content_item(self):
        api = self._api_client(self.owner_a)
        gen_resp = api.post(
            '/api/v1/socify/strategist/generate/',
            {'topic': 'Skin Barrier Malam', 'platform': 'tiktok', 'content_pillar': 'edukasi', 'format': 'short'},
            format='json',
        )
        self.assertEqual(gen_resp.status_code, 200)
        gen = gen_resp.json()

        create_resp = api.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'tiktok',
                'content_pillar': 'edukasi',
                'format': 'short',
                'title': (gen.get('title') or gen.get('idea') or 'AI Generated Script')[:200],
                'hook_text': gen.get('hook') or gen.get('hook_text') or 'Hook Strategist',
                'script_body': gen.get('script_body') or '',
                'status': 'scripting',
            },
            format='json',
        )
        self.assertEqual(create_resp.status_code, 201)
        created_title = create_resp.json()['title']

        self.client.force_login(self.owner_a)
        ui_resp = self.client.get('/dashboard/socify/')
        self.assertEqual(ui_resp.status_code, 200)
        self.assertIn(created_title, ui_resp.content.decode('utf-8'))

    def test_t3_a4_existing_whatsapp_lead_upsert_and_dedup(self):
        item = self._create_content_orm(self.tenant_a)
        self._post_signed_attribution(
            self.tenant_a,
            {'content_id': item.id, 'event_type': 'wa_lead', 'lead_phone': '0812-3333-4444', 'lead_name': 'Rina'},
        )
        self._post_signed_attribution(
            self.tenant_a,
            {'content_id': item.id, 'event_type': 'closed_won', 'lead_phone': '0812-3333-4444', 'lead_name': 'Rina', 'deal_value': 2000000},
        )
        normalized = normalize_wa_e164('0812-3333-4444')
        leads = WhatsAppLead.objects.filter(tenant=self.tenant_a, phone_number=normalized)
        self.assertEqual(leads.count(), 1)
        events = AttributionEvent.objects.filter(tenant=self.tenant_a, content=item, wa_lead=leads.first())
        self.assertEqual(events.count(), 2)

    def test_t3_a1_a5_cross_tenant_extractor_never_matches_other_tenant_content(self):
        item_b = self._create_content_orm(self.tenant_b, title='Laser Pico Promo', hook_text='Laser Pico Promo Spesial')
        api = self._api_client(self.owner_a)
        resp = api.post(
            '/api/v1/socify/extractor/analyze/',
            {'files': [self._make_png_file('laser_pico_promo.png')]},
            format='multipart',
        )
        self.assertEqual(resp.status_code, 200)
        entry = self._extract_list(resp.json())[0]
        matches = entry.get('candidates') or entry.get('matches') or entry.get('matched_contents') or []
        self.assertFalse(any((m.get('content_id') or m.get('id')) == item_b.id for m in matches))

    def test_t3_a1_a8_spoc_cross_tenant_report_document_isolation(self):
        self._create_content_orm(self.tenant_a, title='Doc Alpha Item')
        self._create_content_orm(self.tenant_b, title='Doc Beta Item')

        self.client.force_login(self.spoc_admin)
        self.client.post(f'/dashboard/socify/report/save-document/?tenant={self.tenant_a.slug}', {})
        self.client.post(f'/dashboard/socify/report/save-document/?tenant={self.tenant_b.slug}', {})

        doc_a = ReportDocument.objects.filter(tenant=self.tenant_a).first()
        doc_b = ReportDocument.objects.filter(tenant=self.tenant_b).first()
        self.assertIsNotNone(doc_a)
        self.assertIsNotNone(doc_b)

        self.client.force_login(self.owner_a)
        self.assertEqual(self.client.get(f'/dashboard/reports/{doc_a.id}/download/').status_code, 200)
        resp_b = self.client.get(f'/dashboard/reports/{doc_b.id}/download/', follow=False)
        self.assertIn(resp_b.status_code, (302, 403, 404))
        body_b = resp_b.content.decode('utf-8', errors='replace')
        self.assertNotIn(doc_b.title, body_b)
        self.assertNotIn(self.tenant_b.company_name, body_b)
        if resp_b.status_code == 302:
            self.assertIn('/dashboard/', resp_b.get('Location', ''))

    def test_t3_a4_a7_attribution_and_snapshots_reflected_in_socify_ui(self):
        item = self._create_content_orm(self.tenant_a, title='UI Attribution Sync Reel')
        ContentMetricsSnapshot.objects.create(content=item, views=7777, likes=350, comments=25, shares=15, saves=30)
        AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='click')
        AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='wa_lead')
        AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='closed_won', deal_value=Decimal('4250000'))

        self.client.force_login(self.owner_a)
        resp = self.client.get('/dashboard/socify/')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')
        self._assert_daisyui_lucide(html)
        self.assertIn('UI Attribution Sync Reel', html)
        self.assertTrue(('4.250.000' in html) or ('4,250,000' in html) or ('4250000' in html))

    def test_t3_a4_a8_attribution_roi_consistent_across_api_csv_and_print(self):
        item = self._create_content_orm(self.tenant_a, title='ROI Consistency Item', utm_code='soc-roi-consist')
        ContentMetricsSnapshot.objects.create(content=item, views=5000, likes=250, comments=30, shares=10, saves=10)
        AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='wa_lead')
        AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='closed_won', deal_value=Decimal('3000000'))

        expected_roi = self._calc_expected_roi(5000, 250, 30, 10, 10, 0, 1, 0, 1)
        api = self._api_client(self.owner_a)
        summary_resp = api.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(summary_resp.status_code, 200)
        api_roi = float(self._find_content_attribution(summary_resp.json(), item.id)['roi_score'])
        self.assertAlmostEqual(api_roi, expected_roi, places=2)

        self.client.force_login(self.owner_a)
        csv_resp = self.client.get('/dashboard/socify/report/csv/')
        self.assertEqual(csv_resp.status_code, 200)
        csv_rows = self._assert_csv_safe_and_bom(csv_resp.content)
        csv_text = '\n'.join(','.join(r) for r in csv_rows)
        self.assertIn(f'{expected_roi:.2f}'.rstrip('0').rstrip('.'), csv_text)

        print_resp = self.client.get('/dashboard/socify/report/print/')
        self.assertEqual(print_resp.status_code, 200)
        print_html = print_resp.content.decode('utf-8')
        self._assert_no_emojis(print_html)
        self.assertIn('ROI Consistency Item', print_html)

    def test_t3_a5_a4_batch_extracted_snapshots_immediately_update_roi_summary(self):
        item = self._create_content_orm(self.tenant_a)
        AttributionEvent.objects.create(tenant=self.tenant_a, content=item, event_type='wa_lead')

        api = self._api_client(self.owner_a)
        r_zero = api.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(r_zero.status_code, 200)
        roi_before = float(self._find_content_attribution(r_zero.json(), item.id)['roi_score'])

        confirm_resp = api.post(
            '/api/v1/socify/extractor/confirm/',
            {
                'content_id': item.id,
                'views': 2000,
                'likes': 80,
                'comments': 15,
                'shares': 10,
                'saves': 15,
                'extraction_source': 'ai_screenshot',
            },
            format='json',
        )
        self.assertIn(confirm_resp.status_code, (200, 201))

        r_updated = api.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(r_updated.status_code, 200)
        roi_after = float(self._find_content_attribution(r_updated.json(), item.id)['roi_score'])
        expected = self._calc_expected_roi(2000, 80, 15, 10, 15, 0, 1, 0, 0)
        self.assertAlmostEqual(roi_after, expected, places=2)
        self.assertNotEqual(roi_after, roi_before)

    def test_t3_a2_a7_kanban_status_transitions_render_across_board_and_calendar(self):
        api = self._api_client(self.owner_a)
        r = api.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'instagram',
                'content_pillar': 'studi_kasus',
                'format': 'carousel',
                'title': 'Calendar Kanban Item',
                'hook_text': 'Studi kasus pasien acne scar',
                'status': 'idea',
                'scheduled_date': '2026-12-15',
            },
            format='json',
        )
        self.assertEqual(r.status_code, 201)
        cid = r.json()['id']

        patch_r = api.patch(f'/api/v1/socify/contents/{cid}/', {'status': 'approval'}, format='json')
        self.assertEqual(patch_r.status_code, 200)

        self.client.force_login(self.owner_a)
        ui = self.client.get('/dashboard/socify/')
        self.assertEqual(ui.status_code, 200)
        html = ui.content.decode('utf-8')
        self.assertIn('Calendar Kanban Item', html)
        self.assertTrue(
            any(tok in html for tok in ('2026-12-15', '15 Des 2026', '15 Dec 2026', '15 Desember 2026', '15 December 2026')),
            'Tanggal terjadwal 2026-12-15 (atau format terlokalisasi) harus tampil pada kalender/board.',
        )


# ============================================================================
# TIER 4: REALISTIC END-TO-END WORKLOAD SCENARIOS (6 SCENARIOS)
# ============================================================================


@override_settings(PASSWORD_HASHERS=FAST_TEST_HASHERS)
class Tier4RealWorldScenarioTests(SocifyE2EBaseMixin, TestCase):
    """6 realistic end-to-end agency/SPOC/clinic operational workloads."""

    def test_t4_scenario1_aesthetic_clinic_ramadan_campaign_full_funnel(self):
        api = self._api_client(self.owner_a)
        create_resp = api.post(
            '/api/v1/socify/contents/',
            {
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
                'title': 'Ramadan Skin Prep Laser',
                'hook_text': 'Kulit tetap lembap saat puasa dengan perawatan tepat.',
                'script_body': 'Hook 3 detik -> Penjelasan dokter -> CTA reservasi WhatsApp.',
                'status': 'idea',
                'target_url': 'https://klinikalpha.example.com/ramadan',
            },
            format='json',
        )
        self.assertEqual(create_resp.status_code, 201)
        cid = create_resp.json()['id']
        utm_code = create_resp.json()['utm_code']

        t0 = timezone.now() - timedelta(days=32)
        patch_resp = api.patch(
            f'/api/v1/socify/contents/{cid}/',
            {'status': 'published', 'published_at': t0.isoformat()},
            format='json',
        )
        self.assertEqual(patch_resp.status_code, 200)

        for day_offset, views, likes, comments, shares, saves in (
            (1, 1800, 90, 12, 6, 22),
            (7, 9200, 480, 55, 34, 110),
            (30, 18500, 950, 110, 75, 240),
        ):
            snap_r = api.post(
                f'/api/v1/socify/contents/{cid}/snapshots/',
                {
                    'recorded_at': (t0 + timedelta(days=day_offset)).isoformat(),
                    'views': views,
                    'likes': likes,
                    'comments': comments,
                    'shares': shares,
                    'saves': saves,
                    'avg_watch_time_sec': 16.2,
                    'retention_3s_pct': 61.5,
                    'extraction_source': 'manual',
                },
                format='json',
            )
            self.assertEqual(snap_r.status_code, 201)

        for _ in range(3):
            self.assertEqual(self.client.get(f'/r/{utm_code}/', follow=False).status_code, 302)

        self._post_signed_attribution(self.tenant_a, {'content_id': cid, 'event_type': 'wa_lead', 'lead_phone': '081344455566', 'lead_name': 'Nadia'})
        self._post_signed_attribution(self.tenant_a, {'content_id': cid, 'event_type': 'meeting_booked', 'lead_phone': '081344455566', 'lead_name': 'Nadia'})
        self._post_signed_attribution(self.tenant_a, {'content_id': cid, 'event_type': 'closed_won', 'lead_phone': '081344455566', 'lead_name': 'Nadia', 'deal_value': 3500000})

        summary_r = api.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(summary_r.status_code, 200)
        row = self._find_content_attribution(summary_r.json(), cid)
        expected_roi = self._calc_expected_roi(18500, 950, 110, 75, 240, 3, 1, 1, 1)
        self.assertAlmostEqual(float(row['roi_score']), expected_roi, places=2)

        self.client.force_login(self.owner_a)
        ui_r = self.client.get('/dashboard/socify/')
        self.assertEqual(ui_r.status_code, 200)
        self._assert_daisyui_lucide(ui_r.content.decode('utf-8'))

        print_r = self.client.get('/dashboard/socify/report/print/')
        self.assertEqual(print_r.status_code, 200)
        self._assert_no_emojis(print_r.content.decode('utf-8'))

        csv_r = self.client.get('/dashboard/socify/report/csv/')
        self.assertEqual(csv_r.status_code, 200)
        self._assert_csv_safe_and_bom(csv_r.content)

        save_r = self.client.post('/dashboard/socify/report/save-document/', {})
        self.assertIn(save_r.status_code, (200, 201, 302))
        dash_r = self.client.get('/dashboard/')
        self.assertEqual(dash_r.status_code, 200)
        self.assertIn(ReportDocument.objects.filter(tenant=self.tenant_a).first().title, dash_r.content.decode('utf-8'))

    def test_t4_scenario2_b2b_saas_linkedin_batch_5_screenshots_to_rag_script(self):
        api = self._api_client(self.spoc_admin)
        content_ids = []
        for idx, topic in enumerate(('Corporate Dental Audit', 'Veneer Porcelain Case', 'Aligner ROI Brief')):
            r = api.post(
                f'/api/v1/socify/contents/?tenant={self.tenant_b.slug}',
                {
                    'platform': 'linkedin',
                    'content_pillar': 'studi_kasus',
                    'format': 'carousel',
                    'title': topic,
                    'hook_text': f'Studi kasus B2B {topic} #{idx + 1}',
                    'status': 'published',
                },
                format='json',
            )
            self.assertEqual(r.status_code, 201)
            content_ids.append(r.json()['id'])

        uploads = [self._make_png_file(f'linkedin_corporate_dental_{i}.png') for i in range(5)]
        analyze_r = api.post(
            f'/api/v1/socify/extractor/analyze/?tenant={self.tenant_b.slug}',
            {'files': uploads},
            format='multipart',
        )
        self.assertEqual(analyze_r.status_code, 200)
        entries = self._extract_list(analyze_r.json())
        self.assertEqual(len(entries), 5)

        for idx, entry in enumerate(entries):
            metrics = entry.get('metrics', entry)
            target_id = content_ids[idx % len(content_ids)]
            confirm_r = api.post(
                f'/api/v1/socify/extractor/confirm/?tenant={self.tenant_b.slug}',
                {
                    'content_id': target_id,
                    'views': max(metrics.get('views', 1000), 1500 + idx * 500),
                    'likes': max(metrics.get('likes', 50), 80 + idx * 20),
                    'comments': metrics.get('comments', 10),
                    'shares': metrics.get('shares', 8),
                    'saves': metrics.get('saves', 15),
                    'extraction_source': 'ai_screenshot',
                    'raw_ai_json': metrics,
                },
                format='json',
            )
            self.assertIn(confirm_r.status_code, (200, 201))

        eval_r = api.post(f'/api/v1/socify/strategist/evaluate/?tenant={self.tenant_b.slug}', {}, format='json')
        self.assertEqual(eval_r.status_code, 200)
        self.assertGreaterEqual(BrandInsightMemory.objects.filter(tenant=self.tenant_b).count(), 1)

        gen_r = api.post(
            f'/api/v1/socify/strategist/generate/?tenant={self.tenant_b.slug}',
            {
                'topic': 'Benefit Dental Korporasi',
                'platform': 'linkedin',
                'content_pillar': 'studi_kasus',
                'format': 'carousel',
                'goal': 'meeting_booked',
            },
            format='json',
        )
        self.assertEqual(gen_r.status_code, 200)
        gen = gen_r.json()
        self._assert_no_emojis(json.dumps(gen))

        save_new = api.post(
            f'/api/v1/socify/contents/?tenant={self.tenant_b.slug}',
            {
                'platform': 'linkedin',
                'content_pillar': 'studi_kasus',
                'format': 'carousel',
                'title': (gen.get('title') or gen.get('idea') or 'LinkedIn RAG Script')[:200],
                'hook_text': gen.get('hook') or gen.get('hook_text') or 'Hook RAG LinkedIn',
                'script_body': gen.get('script_body') or '',
                'status': 'scripting',
            },
            format='json',
        )
        self.assertEqual(save_new.status_code, 201)

    def test_t4_scenario3_agency_spoc_multi_tenant_weekly_audit(self):
        item_a = self._create_content_orm(self.tenant_a, title='Weekly Audit Alpha', utm_code='soc-audit-alpha')
        item_b = self._create_content_orm(self.tenant_b, title='Weekly Audit Beta', utm_code='soc-audit-beta')
        ContentMetricsSnapshot.objects.create(content=item_a, views=6000, likes=300)
        ContentMetricsSnapshot.objects.create(content=item_b, views=9000, likes=450)
        AttributionEvent.objects.create(tenant=self.tenant_a, content=item_a, event_type='wa_lead')
        AttributionEvent.objects.create(tenant=self.tenant_b, content=item_b, event_type='closed_won', deal_value=Decimal('7500000'))

        self.client.force_login(self.spoc_admin)
        for tenant_obj, expected_title, forbidden_title in (
            (self.tenant_a, 'Weekly Audit Alpha', 'Weekly Audit Beta'),
            (self.tenant_b, 'Weekly Audit Beta', 'Weekly Audit Alpha'),
        ):
            ui_r = self.client.get(f'/dashboard/socify/?tenant={tenant_obj.slug}')
            self.assertEqual(ui_r.status_code, 200)
            ui_html = ui_r.content.decode('utf-8')
            self.assertIn(expected_title, ui_html)
            self.assertNotIn(forbidden_title, ui_html)

            csv_r = self.client.get(f'/dashboard/socify/report/csv/?tenant={tenant_obj.slug}')
            self.assertEqual(csv_r.status_code, 200)
            rows = self._assert_csv_safe_and_bom(csv_r.content)
            csv_text = '\n'.join(','.join(r) for r in rows)
            self.assertIn(expected_title, csv_text)
            self.assertNotIn(forbidden_title, csv_text)

            save_r = self.client.post(f'/dashboard/socify/report/save-document/?tenant={tenant_obj.slug}', {})
            self.assertIn(save_r.status_code, (200, 201, 302))

        self.assertEqual(ReportDocument.objects.filter(tenant=self.tenant_a).count(), 1)
        self.assertEqual(ReportDocument.objects.filter(tenant=self.tenant_b).count(), 1)

    def test_t4_scenario4_zero_api_screenrecord_extraction_to_strategist_pivot(self):
        item = self._create_content_orm(self.tenant_a, platform='tiktok', title='Low Retention Video')
        api = self._api_client(self.owner_a)

        analyze_r = api.post(
            '/api/v1/socify/extractor/analyze/',
            {'files': [self._make_video_file('low_retention_video.mp4')]},
            format='multipart',
        )
        self.assertEqual(analyze_r.status_code, 200)
        entry = self._extract_list(analyze_r.json())[0]
        self.assertEqual(entry.get('extraction_source'), 'ai_screenrecord')

        confirm_r = api.post(
            '/api/v1/socify/extractor/confirm/',
            {
                'content_id': item.id,
                'views': 1400,
                'likes': 8,
                'comments': 1,
                'shares': 0,
                'saves': 1,
                'avg_watch_time_sec': 2.1,
                'retention_3s_pct': 18.0,
                'extraction_source': 'ai_screenrecord',
                'raw_ai_json': entry.get('metrics', entry),
            },
            format='json',
        )
        self.assertIn(confirm_r.status_code, (200, 201))

        eval_r = api.post('/api/v1/socify/strategist/evaluate/', {}, format='json')
        self.assertEqual(eval_r.status_code, 200)
        self.assertTrue(
            BrandInsightMemory.objects.filter(tenant=self.tenant_a, content=item, performance_tier='underperformer').exists()
        )

        gen_r = api.post(
            '/api/v1/socify/strategist/generate/',
            {'topic': 'Pivot Hook Retensi Tinggi', 'platform': 'tiktok', 'content_pillar': 'edukasi', 'format': 'short'},
            format='json',
        )
        self.assertEqual(gen_r.status_code, 200)
        self._assert_no_emojis(json.dumps(gen_r.json()))

        self.client.force_login(self.owner_a)
        ui_r = self.client.get('/dashboard/socify/')
        self.assertEqual(ui_r.status_code, 200)
        self._assert_daisyui_lucide(ui_r.content.decode('utf-8'))

    def test_t4_scenario5_viral_vanity_vs_niche_high_closing_roi_ranking(self):
        c_viral = self._create_content_orm(self.tenant_a, title='Viral Vanity 100k', utm_code='soc-viral-x')
        ContentMetricsSnapshot.objects.create(content=c_viral, views=100000, likes=500, comments=20, shares=10, saves=10)

        c_niche = self._create_content_orm(self.tenant_a, title='Niche High Closing', utm_code='soc-niche-y')
        ContentMetricsSnapshot.objects.create(content=c_niche, views=2500, likes=180, comments=35, shares=20, saves=45)
        for _ in range(8):
            AttributionEvent.objects.create(tenant=self.tenant_a, content=c_niche, event_type='wa_lead')
        for _ in range(4):
            AttributionEvent.objects.create(tenant=self.tenant_a, content=c_niche, event_type='meeting_booked')
        for _ in range(3):
            AttributionEvent.objects.create(tenant=self.tenant_a, content=c_niche, event_type='closed_won', deal_value=Decimal('5000000'))

        api = self._api_client(self.owner_a)
        resp = api.get('/api/v1/socify/attribution/summary/')
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        row_viral = self._find_content_attribution(data, c_viral.id)
        row_niche = self._find_content_attribution(data, c_niche.id)
        expected_viral = self._calc_expected_roi(100000, 500, 20, 10, 10, 0, 0, 0, 0)
        expected_niche = self._calc_expected_roi(2500, 180, 35, 20, 45, 0, 8, 4, 3)

        self.assertAlmostEqual(float(row_viral['roi_score']), expected_viral, places=2)
        self.assertAlmostEqual(float(row_niche['roi_score']), expected_niche, places=2)
        self.assertGreater(float(row_niche['roi_score']), float(row_viral['roi_score']))
        self.assertGreater(float(row_niche['total_deal_value']), float(row_viral['total_deal_value']))

        self.client.force_login(self.owner_a)
        csv_r = self.client.get('/dashboard/socify/report/csv/')
        self.assertEqual(csv_r.status_code, 200)
        self._assert_csv_safe_and_bom(csv_r.content)
        print_r = self.client.get('/dashboard/socify/report/print/')
        self.assertEqual(print_r.status_code, 200)
        self.assertIn('Niche High Closing', print_r.content.decode('utf-8'))

    def test_t4_scenario6_security_and_rbac_penetration_audit(self):
        item_a = self._create_content_orm(self.tenant_a, title='Penetration Target A', target_url='javascript:alert(99)', post_url='')

        # 1. Anonymous probes
        self.assertEqual(self.client.get('/dashboard/socify/', follow=False).status_code, 302)
        self.assertIn(self._api_client(None).get('/api/v1/socify/contents/').status_code, (401, 403))

        # 2. CREATIVE_LEAD & TECH_LEAD probes (both have is_staff=True)
        for staff_user in (self.creative_lead, self.tech_lead):
            self.client.force_login(staff_user)
            self.assertEqual(self.client.get('/dashboard/socify/').status_code, 403)
            self.assertEqual(self.client.get('/dashboard/socify/report/csv/').status_code, 403)
            self.assertNotIn('/dashboard/socify/', self.client.get('/dashboard/').content.decode('utf-8'))
            self.assertEqual(self._api_client(staff_user).get('/api/v1/socify/contents/').status_code, 403)

        # 3. Unbound OWNER & cross-tenant OWNER_B probes
        self.client.force_login(self.unbound_owner)
        self.assertEqual(self.client.get('/dashboard/socify/').status_code, 403)

        self.client.force_login(self.owner_b)
        self.assertEqual(self.client.get(f'/dashboard/socify/?tenant={self.tenant_a.slug}').status_code, 403)
        self.assertIn(self._api_client(self.owner_b).get(f'/api/v1/socify/contents/{item_a.id}/').status_code, (403, 404))

        # 4. Forged HMAC webhook probe
        bad_webhook = self.client.post(
            '/api/v1/attribution/',
            data=json.dumps({'content_id': item_a.id, 'event_type': 'closed_won', 'deal_value': 999999}).encode('utf-8'),
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_a.slug,
            HTTP_X_TENANT_API_KEY=self.tenant_a.api_key,
            HTTP_X_MDT_SIGNATURE='forged_signature',
        )
        self.assertIn(bad_webhook.status_code, (401, 403))
        self.assertEqual(AttributionEvent.objects.filter(content=item_a, event_type='closed_won').count(), 0)

        # 5. Open-redirect probe on shortlink
        redir = self.client.get(f'/r/{item_a.utm_code}/', follow=False)
        self.assertIn(redir.status_code, (302, 400))
        if redir.status_code == 302:
            self.assertFalse(redir['Location'].lower().startswith('javascript:'))
