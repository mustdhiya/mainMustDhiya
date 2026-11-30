from decimal import Decimal
import io
import json
import os
import re
import struct
from unittest.mock import MagicMock, patch
import urllib.error

from PIL import Image, PngImagePlugin
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from .models import (
    AttributionEvent,
    BrandInsightMemory,
    ContentItem,
    ContentMetricsSnapshot,
    SubscriptionPackage,
    Tenant,
    UserProfile,
)
from .seed_data import ensure_seed_data


EMOJI_TEST_RE = re.compile(r'[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0E\uFE0F\u200D\u20E3]')
FAST_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']


class SocifyAITestBaseMixin:
    def setUp(self):
        super().setUp()
        ensure_seed_data()

        self.pkg_growth, _ = SubscriptionPackage.objects.get_or_create(
            code='GROWTH',
            defaults={
                'name': 'Growth Package',
                'tagline': 'Paket Growth untuk Klinik',
                'monthly_price_idr': 7500000,
                'monthly_content_quota': 24,
                'monthly_ai_tokens_quota': 500000,
                'sla_response_hours': 12,
                'is_highlighted': True,
            },
        )

        self.tenant_a = Tenant.objects.create(
            company_name='Klinik Estetika Alpha',
            slug='ai-clinic-alpha',
            industry_type='Klinik Kesehatan & Kecantikan',
            whatsapp_business_number='+62 811-1111-1001',
            package=self.pkg_growth,
            business_description='Layanan Laser Pico dan Skin Barrier Repair berbasis dokter.',
            target_audience='Wanita profesional usia 25-45 tahun.',
            brand_voice='Profesional, Edukatif & Empatik',
            marketing_strategy='Edukasi berbasis bukti klinis menuju konsultasi WhatsApp.',
            content_guidelines='Fokus edukasi dokter tanpa klaim instan berlebihan.',
            is_onboarding_completed=False,
            is_active=True,
        )

        self.tenant_b = Tenant.objects.create(
            company_name='Borneo Dental Beta',
            slug='ai-dental-beta',
            industry_type='Klinik Gigi & Korporasi',
            whatsapp_business_number='+62 811-2222-1002',
            package=self.pkg_growth,
            business_description='Klinik gigi modern layanan veneer, aligner, dan corporate dental care.',
            target_audience='Eksekutif muda dan HR korporasi.',
            brand_voice='Modern, Terpercaya & Informatif',
            marketing_strategy='Studi kasus pasien menuju jadwal konsultasi.',
            content_guidelines='Tampilkan proses steril dan edukasi preventif.',
            is_onboarding_completed=True,
            is_active=True,
        )

        self.tenant_inactive = Tenant.objects.create(
            company_name='Klinik Nonaktif Gamma',
            slug='ai-inactive-gamma',
            industry_type='Klinik Umum',
            package=self.pkg_growth,
            is_active=False,
        )

        self.spoc_admin = self._make_user('ai_spoc', 'SPOC_ADMIN', tenant=None, is_staff=True)
        self.owner_a = self._make_user('ai_owner_a', 'OWNER', tenant=self.tenant_a)
        self.owner_b = self._make_user('ai_owner_b', 'OWNER', tenant=self.tenant_b)
        self.unbound_owner = self._make_user('ai_unbound', 'OWNER', tenant=None)
        self.inactive_owner = self._make_user('ai_inactive_owner', 'OWNER', tenant=self.tenant_inactive)
        self.creative_lead = self._make_user('ai_creative', 'CREATIVE_LEAD', tenant=None, is_staff=True)
        self.tech_lead = self._make_user('ai_tech', 'TECH_LEAD', tenant=None, is_staff=True)

    def _make_user(self, username, role, tenant=None, is_staff=False, is_superuser=False):
        user = User.objects.create_user(
            username=username,
            email=f'{username}@socify.test',
            password='mdt2026_test_password',
            is_staff=is_staff,
            is_superuser=is_superuser,
        )
        UserProfile.objects.create(user=user, tenant=tenant, role=role, job_title=role)
        return user

    def _api(self, user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user=user)
        return client

    def _make_image(self, name='ig_insight.png', fmt='PNG', size=(320, 480), color=(240, 238, 232), png_text=None):
        img = Image.new('RGB', size, color=color)
        buf = io.BytesIO()
        if fmt == 'PNG' and png_text:
            meta = PngImagePlugin.PngInfo()
            for k, v in png_text.items():
                meta.add_text(k, v)
            img.save(buf, format='PNG', pnginfo=meta)
        else:
            img.save(buf, format=fmt)
        ctype = f"image/{'jpeg' if fmt == 'JPEG' else fmt.lower()}"
        return SimpleUploadedFile(name, buf.getvalue(), content_type=ctype)

    def _make_mp4(self, name='tiktok_screenrecord.mp4', extra=b''):
        payload = b'\x00\x00\x00\x18ftypmp42' + extra + (b'\x00' * 1024)
        return SimpleUploadedFile(name, payload, content_type='video/mp4')

    def _make_webm(self, name='yt_screenrecord.webm'):
        payload = b'\x1a\x45\xdf\xa3' + (b'\x00' * 1024)
        return SimpleUploadedFile(name, payload, content_type='video/webm')

    def _assert_no_emojis(self, text: str):
        matches = EMOJI_TEST_RE.findall(text or '')
        self.assertEqual(matches, [], f'Emoji terlarang terdeteksi: {matches!r}')


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class SocifyExtractorTests(SocifyAITestBaseMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.analyze_url = reverse('portal:socify_extractor_analyze')
        self.confirm_url = reverse('portal:socify_extractor_confirm')

    def test_analyze_single_png_screenshot_offline(self):
        item = ContentItem.objects.create(
            tenant=self.tenant_a,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            title='Promo Laser Pico',
            hook_text='Kenali manfaat Laser Pico untuk flek membandel',
        )
        resp = self._api(self.owner_a).post(
            self.analyze_url,
            {'files': [self._make_image('ig_promo_laser_pico_0.png')]},
            format='multipart',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['analysis_mode'], 'local_offline_fallback')
        self.assertEqual(data['count'], 1)
        entry = data['results'][0]
        self.assertEqual(entry['extraction_source'], 'ai_screenshot')
        metrics = entry['metrics']
        for key in ('views', 'likes', 'comments', 'shares', 'saves', 'avg_watch_time_sec', 'retention_3s_pct'):
            self.assertIn(key, metrics)
        self.assertGreater(metrics['views'], 0)
        self.assertIn('raw_ai_json', entry)
        self.assertEqual(entry['raw_ai_json']['mode'], 'local_offline_fallback')
        self.assertTrue(any(c['content_id'] == item.id for c in entry['candidates']))

    def test_analyze_five_mixed_images_batch(self):
        ContentItem.objects.create(
            tenant=self.tenant_a,
            platform='instagram',
            content_pillar='edukasi',
            format='carousel',
            title='Batch Konten Edukasi',
            hook_text='Panduan perawatan harian',
        )
        uploads = [
            self._make_image('ig_batch_0.png', fmt='PNG', color=(210, 210, 210)),
            self._make_image('ig_batch_1.jpg', fmt='JPEG', color=(220, 215, 210)),
            self._make_image('ig_batch_2.jpeg', fmt='JPEG', color=(205, 220, 215)),
            self._make_image('ig_batch_3.webp', fmt='WEBP', color=(190, 200, 210)),
            self._make_image('ig_batch_4.png', fmt='PNG', color=(230, 235, 240)),
        ]
        resp = self._api(self.spoc_admin).post(
            f'{self.analyze_url}?tenant={self.tenant_a.slug}',
            {'files': uploads},
            format='multipart',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['count'], 5)
        self.assertEqual(len(data['results']), 5)
        for entry in data['results']:
            self.assertEqual(entry['extraction_source'], 'ai_screenshot')

    def test_analyze_screenrecord_mp4_and_webm(self):
        ContentItem.objects.create(
            tenant=self.tenant_a,
            platform='tiktok',
            content_pillar='edukasi',
            format='short',
            title='TikTok Insight Record',
            hook_text='Tips kulit sehat',
        )
        resp = self._api(self.owner_a).post(
            self.analyze_url,
            {'files': [self._make_mp4('tiktok_insight.mp4'), self._make_webm('yt_insight.webm')]},
            format='multipart',
        )
        self.assertEqual(resp.status_code, 200)
        results = resp.json()['results']
        self.assertEqual(len(results), 2)
        for entry in results:
            self.assertEqual(entry['extraction_source'], 'ai_screenrecord')
            self.assertEqual(entry['file_type'], 'video')
            self.assertIn('video_meta', entry['raw_ai_json'])

    def test_analyze_parses_labeled_png_text_hints(self):
        img = self._make_image(
            'ig_hinted_insight.png',
            png_text={'Description': 'views=12.5k likes=840 comments=45 shares=30 saves=120 retention_3s_pct=64.5'},
        )
        resp = self._api(self.owner_a).post(self.analyze_url, {'files': [img]}, format='multipart')
        self.assertEqual(resp.status_code, 200)
        metrics = resp.json()['results'][0]['metrics']
        self.assertEqual(metrics['views'], 12500)
        self.assertEqual(metrics['likes'], 840)
        self.assertEqual(metrics['comments'], 45)
        self.assertEqual(metrics['shares'], 30)
        self.assertEqual(metrics['saves'], 120)
        self.assertAlmostEqual(metrics['retention_3s_pct'], 64.5, places=2)

    def test_analyze_boundary_rejections_return_400(self):
        api = self._api(self.owner_a)

        # 0 files
        self.assertEqual(api.post(self.analyze_url, {}, format='multipart').status_code, 400)

        # >5 files
        six_files = [self._make_image(f'too_many_{i}.png') for i in range(6)]
        self.assertEqual(api.post(self.analyze_url, {'files': six_files}, format='multipart').status_code, 400)

        # Disallowed extension
        bad_exe = SimpleUploadedFile('payload.exe', b'MZ\x90\x00', content_type='application/octet-stream')
        self.assertEqual(api.post(self.analyze_url, {'files': [bad_exe]}, format='multipart').status_code, 400)

        # Empty file
        empty_png = SimpleUploadedFile('empty.png', b'', content_type='image/png')
        self.assertEqual(api.post(self.analyze_url, {'files': [empty_png]}, format='multipart').status_code, 400)

        # Corrupted PNG bytes
        corrupt_png = SimpleUploadedFile('broken.png', b'NOT_A_PNG_BYTES_12345', content_type='image/png')
        r_corrupt = api.post(self.analyze_url, {'files': [corrupt_png]}, format='multipart')
        self.assertEqual(r_corrupt.status_code, 400)

        # PNG bytes disguised with .jpg extension -> magic/format mismatch 400
        png_as_jpg = self._make_image('disguised.png', fmt='PNG')
        disguised = SimpleUploadedFile('disguised.jpg', png_as_jpg.read(), content_type='image/jpeg')
        self.assertEqual(api.post(self.analyze_url, {'files': [disguised]}, format='multipart').status_code, 400)

    def test_analyze_mov_with_mvhd_duration(self):
        ftyp = b'\x00\x00\x00\x14ftypqt  \x00\x00\x02\x00'
        mvhd_body = struct.pack('>B3sIIII', 0, b'\x00\x00\x00', 0, 0, 1000, 18500) + (b'\x00' * 16)
        mvhd = struct.pack('>I4s', 8 + len(mvhd_body), b'mvhd') + mvhd_body
        moov = struct.pack('>I4s', 8 + len(mvhd), b'moov') + mvhd
        mov_file = SimpleUploadedFile('ig_screenrecord.mov', ftyp + moov, content_type='video/quicktime')

        resp = self._api(self.owner_a).post(self.analyze_url, {'files': [mov_file]}, format='multipart')
        self.assertEqual(resp.status_code, 200)
        entry = resp.json()['results'][0]
        self.assertEqual(entry['extraction_source'], 'ai_screenrecord')
        self.assertAlmostEqual(entry['raw_ai_json']['video_meta']['duration_sec'], 18.5, places=2)

    def test_fuzzy_matching_ranks_same_tenant_best_and_isolates_other_tenant(self):
        match_item = ContentItem.objects.create(
            tenant=self.tenant_a,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            title='Panduan Skin Barrier Malam',
            hook_text='Panduan Skin Barrier Malam untuk kulit sensitif',
        )
        ContentItem.objects.create(
            tenant=self.tenant_a,
            platform='youtube',
            content_pillar='edukasi',
            format='video',
            title='Jadwal Dokter Klinik',
            hook_text='Informasi jadwal praktik dokter',
        )
        other_tenant_item = ContentItem.objects.create(
            tenant=self.tenant_b,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            title='Panduan Skin Barrier Malam',
            hook_text='Panduan Skin Barrier Malam identik di tenant lain',
        )

        resp = self._api(self.owner_a).post(
            self.analyze_url,
            {'files': [self._make_image('ig_panduan_skin_barrier_malam.png')]},
            format='multipart',
        )
        self.assertEqual(resp.status_code, 200)
        candidates = resp.json()['results'][0]['candidates']
        self.assertGreaterEqual(len(candidates), 1)
        self.assertEqual(candidates[0]['content_id'], match_item.id)
        self.assertFalse(any(c['content_id'] == other_tenant_item.id for c in candidates))

    def test_confirm_quick_review_persists_snapshot_and_validates_bounds(self):
        item = ContentItem.objects.create(
            tenant=self.tenant_a,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            title='Laser Rejuvenation',
            hook_text='Hook laser',
        )
        api = self._api(self.owner_a)
        raw_json = {'mode': 'local_offline_fallback', 'views': 4200}
        resp = api.post(
            self.confirm_url,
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
        self.assertEqual(resp.status_code, 201)
        snap = ContentMetricsSnapshot.objects.get(content=item)
        self.assertEqual(snap.views, 4200)
        self.assertEqual(snap.likes, 210)
        self.assertEqual(snap.extraction_source, 'ai_screenshot')
        self.assertEqual(snap.raw_ai_json, raw_json)

        # Reject boolean metric & out-of-range retention
        bad_bool = api.post(
            self.confirm_url,
            {'content_id': item.id, 'views': True, 'extraction_source': 'ai_screenshot'},
            format='json',
        )
        self.assertEqual(bad_bool.status_code, 400)

        bad_ret = api.post(
            self.confirm_url,
            {'content_id': item.id, 'views': 100, 'retention_3s_pct': 150.0, 'extraction_source': 'ai_screenshot'},
            format='json',
        )
        self.assertEqual(bad_ret.status_code, 400)

        bad_int32 = api.post(
            self.confirm_url,
            {'content_id': item.id, 'views': 2147483648, 'extraction_source': 'ai_screenshot'},
            format='json',
        )
        self.assertEqual(bad_int32.status_code, 400)

        bad_raw_json_str = api.post(
            self.confirm_url,
            {'content_id': item.id, 'views': 100, 'raw_ai_json': '{not-valid-json', 'extraction_source': 'ai_screenshot'},
            format='json',
        )
        self.assertEqual(bad_raw_json_str.status_code, 400)

        ok_raw_json_str = api.post(
            self.confirm_url,
            {
                'content_id': item.id,
                'views': 4500,
                'extraction_source': 'ai_screenshot',
                'raw_ai_json': json.dumps({'mode': 'local_offline_fallback', 'views': 4500}),
            },
            format='multipart',
        )
        self.assertEqual(ok_raw_json_str.status_code, 201)

        # Cross-tenant content_id blocked
        item_b = ContentItem.objects.create(
            tenant=self.tenant_b,
            platform='tiktok',
            content_pillar='edukasi',
            format='short',
            hook_text='Konten Tenant B',
        )
        cross_resp = api.post(
            self.confirm_url,
            {'content_id': item_b.id, 'views': 500, 'extraction_source': 'ai_screenshot'},
            format='json',
        )
        self.assertEqual(cross_resp.status_code, 403)
        self.assertEqual(ContentMetricsSnapshot.objects.filter(content=item_b).count(), 0)

    def test_analyze_mocked_external_llm_and_timeout_fallback(self):
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            'choices': [{
                'message': {
                    'content': json.dumps({
                        'views': 9876,
                        'likes': 543,
                        'comments': 32,
                        'shares': 19,
                        'saves': 88,
                        'avg_watch_time_sec': 16.4,
                        'retention_3s_pct': 67.2,
                        'detected_platform': 'instagram',
                        'topic_hint': 'Promo Laser',
                    })
                }
            }]
        }).encode('utf-8')
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_response
        mock_cm.__exit__.return_value = False

        with patch.dict(os.environ, {'SOCIFY_LLM_API_KEY': 'test-key-123'}), \
                patch('portal.services.socify_extractor.urllib.request.urlopen', return_value=mock_cm):
            resp = self._api(self.owner_a).post(
                self.analyze_url,
                {'files': [self._make_image('ig_laser.png')]},
                format='multipart',
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.json()
            self.assertEqual(data['analysis_mode'], 'external_llm')
            self.assertEqual(data['results'][0]['metrics']['views'], 9876)

        with patch.dict(os.environ, {'SOCIFY_LLM_API_KEY': 'test-key-123'}), \
                patch('portal.services.socify_extractor.urllib.request.urlopen', side_effect=urllib.error.URLError('timeout')):
            resp_fb = self._api(self.owner_a).post(
                self.analyze_url,
                {'files': [self._make_image('ig_laser.png')]},
                format='multipart',
            )
            self.assertEqual(resp_fb.status_code, 200)
            self.assertEqual(resp_fb.json()['analysis_mode'], 'local_offline_fallback')


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class SocifyStrategistEvaluateTests(SocifyAITestBaseMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.evaluate_url = reverse('portal:socify_strategist_evaluate')

    def test_evaluate_classifies_top_average_underperformer_and_upserts_cleanly(self):
        c_top = ContentItem.objects.create(
            tenant=self.tenant_a, platform='instagram', content_pillar='studi_kasus',
            format='reels', title='Top Closing Content', hook_text='3 Bukti Nyata Perawatan Dokter',
        )
        ContentMetricsSnapshot.objects.create(
            content=c_top, views=20000, likes=1200, comments=200, shares=150, saves=250, retention_3s_pct=65.0,
        )
        for _ in range(3):
            AttributionEvent.objects.create(
                tenant=self.tenant_a, content=c_top, event_type='closed_won', deal_value=Decimal('2500000'),
            )

        c_mid = ContentItem.objects.create(
            tenant=self.tenant_a, platform='instagram', content_pillar='edukasi',
            format='carousel', title='Average Performer Content', hook_text='Tips Perawatan Harian',
        )
        ContentMetricsSnapshot.objects.create(
            content=c_mid, views=4000, likes=120, comments=15, shares=10, saves=15, retention_3s_pct=42.0,
        )

        c_low = ContentItem.objects.create(
            tenant=self.tenant_a, platform='tiktok', content_pillar='hard_sell',
            format='short', title='Underperformer Content', hook_text='Diskon Klinik Bulan Ini',
        )
        ContentMetricsSnapshot.objects.create(
            content=c_low, views=1500, likes=10, comments=2, shares=1, saves=2, retention_3s_pct=18.0,
        )

        api = self._api(self.owner_a)
        r1 = api.post(self.evaluate_url, {}, format='json')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()['evaluated_count'], 3)

        tiers = set(BrandInsightMemory.objects.filter(tenant=self.tenant_a).values_list('performance_tier', flat=True))
        self.assertEqual(tiers, {'top_performer', 'average', 'underperformer'})

        # Idempotent second evaluation updates cleanly without duplicates
        r2 = api.post(self.evaluate_url, {}, format='json')
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(BrandInsightMemory.objects.filter(tenant=self.tenant_a).count(), 3)
        for mem in BrandInsightMemory.objects.filter(tenant=self.tenant_a):
            self._assert_no_emojis(mem.insight_summary + '\n' + mem.hook_pattern + '\n' + mem.recommended_action)

    def test_evaluate_distinguishes_viral_vanity_from_niche_high_closing(self):
        c_vanity = ContentItem.objects.create(
            tenant=self.tenant_a, platform='tiktok', content_pillar='edukasi',
            format='short', title='Viral Vanity Video', hook_text='Konten Hiburan Viral',
        )
        ContentMetricsSnapshot.objects.create(
            content=c_vanity, views=100000, likes=350, comments=50, shares=50, saves=50, retention_3s_pct=28.0,
        )

        c_niche = ContentItem.objects.create(
            tenant=self.tenant_a, platform='instagram', content_pillar='studi_kasus',
            format='reels', title='Niche High Closing', hook_text='Konsultasi Dokter Spesialis',
        )
        ContentMetricsSnapshot.objects.create(
            content=c_niche, views=600, likes=32, comments=6, shares=4, saves=8, retention_3s_pct=62.0,
        )
        AttributionEvent.objects.create(tenant=self.tenant_a, content=c_niche, event_type='wa_lead')
        AttributionEvent.objects.create(tenant=self.tenant_a, content=c_niche, event_type='wa_lead')
        AttributionEvent.objects.create(
            tenant=self.tenant_a, content=c_niche, event_type='closed_won', deal_value=Decimal('5000000'),
        )

        resp = self._api(self.owner_a).post(self.evaluate_url, {}, format='json')
        self.assertEqual(resp.status_code, 200)

        mem_vanity = BrandInsightMemory.objects.get(tenant=self.tenant_a, content=c_vanity)
        mem_niche = BrandInsightMemory.objects.get(tenant=self.tenant_a, content=c_niche)
        self.assertEqual(mem_niche.performance_tier, 'top_performer')
        self.assertEqual(mem_vanity.performance_tier, 'underperformer')
        self.assertGreater(mem_niche.roi_score, mem_vanity.roi_score)

    def test_evaluate_empty_tenant_and_zero_views_or_no_snapshot_no_crash(self):
        # Empty tenant
        r_empty = self._api(self.owner_b).post(self.evaluate_url, {}, format='json')
        self.assertEqual(r_empty.status_code, 200)
        self.assertEqual(r_empty.json()['evaluated_count'], 0)
        self.assertEqual(BrandInsightMemory.objects.filter(tenant=self.tenant_b).count(), 0)

        # Draft item without snapshot or events -> skipped cleanly
        ContentItem.objects.create(
            tenant=self.tenant_b, platform='instagram', content_pillar='edukasi',
            format='reels', title='Draft Only', hook_text='Draft hook',
        )
        # Item with 0 views snapshot -> no ZeroDivisionError
        c_zero = ContentItem.objects.create(
            tenant=self.tenant_b, platform='instagram', content_pillar='edukasi',
            format='reels', title='Zero Views Item', hook_text='Zero views hook',
        )
        ContentMetricsSnapshot.objects.create(content=c_zero, views=0, likes=0)

        r_safe = self._api(self.owner_b).post(self.evaluate_url, {}, format='json')
        self.assertEqual(r_safe.status_code, 200)
        self.assertEqual(r_safe.json()['skipped_count'], 1)
        self.assertEqual(r_safe.json()['evaluated_count'], 1)

        # Invalid content_ids -> 400
        r_bad = self._api(self.owner_b).post(self.evaluate_url, {'content_ids': [True]}, format='json')
        self.assertEqual(r_bad.status_code, 400)

        # Cross-tenant content_ids are ignored/isolated cleanly
        other_item = ContentItem.objects.create(
            tenant=self.tenant_a, platform='instagram', content_pillar='edukasi',
            format='reels', title='Other Tenant Item', hook_text='Other hook',
        )
        ContentMetricsSnapshot.objects.create(content=other_item, views=5000, likes=300)
        r_iso = self._api(self.owner_b).post(self.evaluate_url, {'content_ids': [other_item.id]}, format='json')
        self.assertEqual(r_iso.status_code, 200)
        self.assertEqual(r_iso.json()['evaluated_count'], 0)
        self.assertFalse(BrandInsightMemory.objects.filter(tenant=self.tenant_b, content=other_item).exists())


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class SocifyStrategistGenerateAndZeroEmojiTests(SocifyAITestBaseMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.generate_url = reverse('portal:socify_strategist_generate')

    def test_generate_uses_business_dna_and_memory_offline_even_when_onboarding_false(self):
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

        resp = self._api(self.owner_a).post(
            self.generate_url,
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
        self.assertEqual(data['mode'], 'local_rag_fallback')
        self.assertTrue(data['idea_title'])
        self.assertEqual(data['idea_title'], data['title'])
        self.assertTrue(data['hook_text'])
        self.assertEqual(data['hook_text'], data['hook'])
        self.assertIn('Klinik Estetika Alpha', data['script_body'])
        self.assertEqual(len(data['grounded_memories']), 2)
        self._assert_no_emojis(json.dumps(data, ensure_ascii=False))

    def test_generate_supports_all_platform_pillar_format_combinations(self):
        api = self._api(self.spoc_admin)
        combos = [
            ('instagram', 'edukasi', 'reels'),
            ('tiktok', 'studi_kasus', 'short'),
            ('youtube', 'hard_sell', 'video'),
            ('linkedin', 'edukasi', 'carousel'),
        ]
        for platform, pillar, fmt in combos:
            resp = api.post(
                f'{self.generate_url}?tenant={self.tenant_b.slug}',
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
            self.assertEqual(data['platform'], platform)
            self.assertEqual(data['content_pillar'], pillar)
            self.assertEqual(data['format'], fmt)
            self.assertTrue(data['script_body'].strip())
            self._assert_no_emojis(json.dumps(data, ensure_ascii=False))

    def test_generate_rejects_invalid_inputs_400(self):
        api = self._api(self.owner_a)
        resp = api.post(
            self.generate_url,
            {'topic': '', 'platform': 'myspace', 'content_pillar': 'invalid', 'format': 'gif'},
            format='json',
        )
        self.assertEqual(resp.status_code, 400)

        # Emoji-only topic becomes empty after stripping -> 400
        resp_emoji = api.post(
            self.generate_url,
            {'topic': '\U0001F525\u2728', 'platform': 'instagram', 'content_pillar': 'edukasi', 'format': 'reels'},
            format='json',
        )
        self.assertEqual(resp_emoji.status_code, 400)

    def test_generate_works_with_zero_memories(self):
        self.assertEqual(BrandInsightMemory.objects.filter(tenant=self.tenant_b).count(), 0)
        resp = self._api(self.owner_b).post(
            self.generate_url,
            {'topic': 'Veneer Porcelain Natural', 'platform': 'instagram', 'content_pillar': 'edukasi', 'format': 'reels'},
            format='json',
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['mode'], 'local_rag_fallback')
        self.assertEqual(data['grounded_memories'], [])
        self.assertIn('Borneo Dental Beta', data['script_body'])
        self._assert_no_emojis(json.dumps(data, ensure_ascii=False))

    def test_generate_strips_emojis_from_dna_topic_memory_and_mocked_llm(self):
        self.tenant_a.business_description = 'Klinik Glowing \U0001F525\u2728 Terbaik'
        self.tenant_a.save(update_fields=['business_description'])
        BrandInsightMemory.objects.create(
            tenant=self.tenant_a,
            performance_tier='top_performer',
            hook_pattern='Rahasia Glowing \U0001F680',
            insight_summary='Performa tinggi \u2705',
            recommended_action='Lanjutkan pola ini \U0001F4A1',
            roi_score=55.0,
        )

        # Offline fallback with emoji inputs
        r_local = self._api(self.owner_a).post(
            self.generate_url,
            {
                'topic': 'Perawatan Wajah \U0001F525\u2728',
                'platform': 'instagram',
                'content_pillar': 'edukasi',
                'format': 'reels',
            },
            format='json',
        )
        self.assertEqual(r_local.status_code, 200)
        self._assert_no_emojis(json.dumps(r_local.json(), ensure_ascii=False))

        # Mocked external LLM returning emojis + timeout fallback
        mock_response = MagicMock()
        mock_response.read.return_value = json.dumps({
            'choices': [{
                'message': {
                    'content': json.dumps({
                        'idea_title': 'Ide Glowing \U0001F680\u2728',
                        'hook_text': 'Stop lakukan ini \U0001F525',
                        'script_body': 'Isi skrip klinis \U0001F4A1 terstruktur.',
                        'cta': 'Klik WhatsApp sekarang \u2705',
                    })
                }
            }]
        }).encode('utf-8')
        mock_cm = MagicMock()
        mock_cm.__enter__.return_value = mock_response
        mock_cm.__exit__.return_value = False

        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-openai-key'}), \
                patch('portal.services.socify_strategist.urllib.request.urlopen', return_value=mock_cm):
            r_llm = self._api(self.owner_a).post(
                self.generate_url,
                {'topic': 'Skin Barrier \u2728', 'platform': 'instagram', 'content_pillar': 'edukasi', 'format': 'reels'},
                format='json',
            )
            self.assertEqual(r_llm.status_code, 200)
            self.assertEqual(r_llm.json()['mode'], 'external_llm')
            self._assert_no_emojis(json.dumps(r_llm.json(), ensure_ascii=False))

        with patch.dict(os.environ, {'OPENAI_API_KEY': 'test-openai-key'}), \
                patch('portal.services.socify_strategist.urllib.request.urlopen', side_effect=TimeoutError('timed out')):
            r_fb = self._api(self.owner_a).post(
                self.generate_url,
                {'topic': 'Skin Barrier', 'platform': 'instagram', 'content_pillar': 'edukasi', 'format': 'reels'},
                format='json',
            )
            self.assertEqual(r_fb.status_code, 200)
            self.assertEqual(r_fb.json()['mode'], 'local_rag_fallback')


@override_settings(PASSWORD_HASHERS=FAST_HASHERS)
class SocifyAIRBACAndTenantIsolationTests(SocifyAITestBaseMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.analyze_url = reverse('portal:socify_extractor_analyze')
        self.confirm_url = reverse('portal:socify_extractor_confirm')
        self.evaluate_url = reverse('portal:socify_strategist_evaluate')
        self.generate_url = reverse('portal:socify_strategist_generate')

        self.item_a = ContentItem.objects.create(
            tenant=self.tenant_a,
            platform='instagram',
            content_pillar='edukasi',
            format='reels',
            title='Item Alpha',
            hook_text='Hook Alpha',
        )
        self.item_b = ContentItem.objects.create(
            tenant=self.tenant_b,
            platform='tiktok',
            content_pillar='edukasi',
            format='short',
            title='Item Beta',
            hook_text='Hook Beta',
        )

    def _call_endpoint(self, client, ep_name: str, query_suffix: str = '', tenant_slug_body: str = '', content_id: int = None):
        if ep_name == 'analyze':
            return client.post(
                f'{self.analyze_url}{query_suffix}',
                {'files': [self._make_image('rb_test.png')]},
                format='multipart',
            )
        if ep_name == 'confirm':
            body = {
                'content_id': content_id or self.item_a.id,
                'views': 1000,
                'extraction_source': 'ai_screenshot',
            }
            if tenant_slug_body:
                body['tenant_slug'] = tenant_slug_body
            return client.post(f'{self.confirm_url}{query_suffix}', body, format='json')
        if ep_name == 'evaluate':
            body = {'tenant_slug': tenant_slug_body} if tenant_slug_body else {}
            return client.post(f'{self.evaluate_url}{query_suffix}', body, format='json')
        body = {'topic': 'RBAC Test', 'platform': 'instagram'}
        if tenant_slug_body:
            body['tenant_slug'] = tenant_slug_body
        return client.post(f'{self.generate_url}{query_suffix}', body, format='json')

    def test_unauthenticated_and_non_spoc_roles_blocked(self):
        endpoints = ('analyze', 'confirm', 'evaluate', 'generate')

        # Unauthenticated
        anon = self._api(None)
        for ep in endpoints:
            resp = self._call_endpoint(anon, ep)
            self.assertIn(resp.status_code, (401, 403))

        # Blocked roles
        for user in (self.creative_lead, self.tech_lead, self.unbound_owner, self.inactive_owner):
            client = self._api(user)
            for ep in endpoints:
                resp = self._call_endpoint(client, ep)
                self.assertEqual(resp.status_code, 403, f'{user.username} should get 403 on {ep}')

    def test_cross_tenant_owner_blocked_and_same_tenant_allowed(self):
        owner_a_client = self._api(self.owner_a)
        for ep in ('analyze', 'confirm', 'evaluate', 'generate'):
            # Cross-tenant via ?tenant=
            r_q = self._call_endpoint(owner_a_client, ep, query_suffix=f'?tenant={self.tenant_b.slug}')
            self.assertEqual(r_q.status_code, 403)

            # Same-tenant allowed
            r_ok = self._call_endpoint(owner_a_client, ep, content_id=self.item_a.id)
            expected = 201 if ep == 'confirm' else 200
            self.assertEqual(r_ok.status_code, expected)

        # Cross-tenant via JSON tenant_slug
        for ep in ('confirm', 'evaluate', 'generate'):
            r_body = self._call_endpoint(owner_a_client, ep, tenant_slug_body=self.tenant_b.slug, content_id=self.item_b.id)
            self.assertEqual(r_body.status_code, 403)

    def test_spoc_admin_cross_tenant_and_unknown_slug_404(self):
        spoc = self._api(self.spoc_admin)
        for ep in ('analyze', 'confirm', 'evaluate', 'generate'):
            r_b = self._call_endpoint(
                spoc,
                ep,
                query_suffix=f'?tenant={self.tenant_b.slug}',
                content_id=self.item_b.id,
            )
            self.assertEqual(r_b.status_code, 201 if ep == 'confirm' else 200)

            r_404 = self._call_endpoint(
                spoc,
                ep,
                query_suffix='?tenant=non-existent-tenant-slug',
                content_id=self.item_b.id,
            )
            self.assertEqual(r_404.status_code, 404)
