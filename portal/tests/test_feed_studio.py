import json
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.utils.html import escape

from portal.models import FeedStudioProject, Tenant, UsageQuota, UserProfile
from portal.seed_data import ensure_seed_data
from portal.services import ai_gateway
from portal.services.motion_feed_skill import MOTION_PRESETS, get_motion_skill_markdown


class FeedStudioTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.estetika = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.dental = Tenant.objects.get(slug='borneo-dental-multi-branch')

    def test_rbac_access_and_prefill_without_api_key_leak(self):
        # Owner can load own tenant feed studio, pre-filled with business config
        self.client.get('/login/demo/dr_hendra/')
        with mock.patch.dict('os.environ', {'GEMINI_API_KEYS': 'SECRET_TEST_KEY_SHOULD_NOT_LEAK'}):
            res = self.client.get('/dashboard/feed-studio/')
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'mdtglass', res.content)
        self.assertIn(b'AI Feed Studio Pro', res.content)
        self.assertIn(escape(self.estetika.company_name).encode(), res.content)
        self.assertNotIn(b'SECRET_TEST_KEY_SHOULD_NOT_LEAK', res.content)

        # Cross-tenant owner rejected with 403
        cross = self.client.get(f'/dashboard/feed-studio/?tenant={self.dental.slug}')
        self.assertEqual(cross.status_code, 403)

        # Unauthorized role (CREATIVE_LEAD) rejected with 403
        creative_user = User.objects.create_user(username='creative_test', password='x')
        UserProfile.objects.create(user=creative_user, role='CREATIVE_LEAD', tenant=None)
        self.client.force_login(creative_user)
        self.assertEqual(self.client.get('/dashboard/feed-studio/').status_code, 403)
        self.assertEqual(
            self.client.post('/api/v1/feed-studio/save/', data='{}', content_type='application/json').status_code,
            403,
        )

        # SPOC_ADMIN can access any active tenant
        self.client.get('/login/demo/fitri_spoc/')
        spoc_res = self.client.get(f'/dashboard/feed-studio/?tenant={self.dental.slug}')
        self.assertEqual(spoc_res.status_code, 200)
        self.assertIn(escape(self.dental.company_name).encode(), spoc_res.content)

    def test_poster_quota_enforcement_and_ai_gateway_routing(self):
        self.client.get('/login/demo/dr_hendra/')
        quota = UsageQuota.objects.get(tenant=self.estetika, is_current=True)
        self.assertEqual(quota.poster_remaining, 12)

        ai_payload = {
            'candidates': [{'content': {'parts': [{'text': json.dumps({
                'bio': 'Bio AI Uji Coba',
                'posts': [
                    {
                        'index': i + 1,
                        'pillar': f'Pillar {i + 1}',
                        'badge': f'BADGE {i + 1}',
                        'headline': f'HEADLINE {i + 1}',
                        'subheadline': 'Sub A | Sub B' if i == 4 else 'Detail konten',
                        'cta': 'KLIK WA',
                        'layoutType': i + 1,
                        'imagePrompt': 'Clean editorial photo',
                        'caption': 'Caption AI',
                        'hashtags': '#estetika #borneo',
                        'motionPreset': 'ken_burns',
                        'motionDirection': 'Zoom in halus 4 detik',
                    }
                    for i in range(9)
                ],
            })}]}}]
        }

        with mock.patch.object(ai_gateway, 'call_gemini_generate_content', return_value=ai_payload) as mock_gw:
            r_batch = self.client.post(
                '/api/v1/feed-studio/generate-batch/',
                data=json.dumps({'brand': {'name': 'Klinik Borneo'}, 'palette': {'primary': '#1C1917'}}),
                content_type='application/json',
            )
        self.assertEqual(r_batch.status_code, 200)
        self.assertTrue(mock_gw.called)
        batch_data = r_batch.json()
        self.assertTrue(batch_data['ok'])
        self.assertEqual(batch_data['quota']['poster_remaining'], 3)
        self.assertTrue(batch_data.get('batch_token'))

        # Second 9-slide batch must be blocked because remaining is 3 (< 9)
        r_blocked = self.client.post(
            '/api/v1/feed-studio/generate-batch/',
            data=json.dumps({'brand': {'name': 'Klinik Borneo'}}),
            content_type='application/json',
        )
        self.assertEqual(r_blocked.status_code, 400)
        self.assertEqual(r_blocked.json()['code'], 'QUOTA_EXCEEDED')
        quota.refresh_from_db()
        self.assertEqual(quota.poster_remaining, 3)

        # Single-slide generation using valid batch_token does NOT double-charge
        with mock.patch.object(ai_gateway, 'call_gemini_generate_content', return_value=None):
            r_reserved = self.client.post(
                '/api/v1/feed-studio/generate-image/',
                data=json.dumps({
                    'slideIndex': 0,
                    'imagePrompt': 'Studio photo',
                    'batch_reserved': True,
                    'batch_token': batch_data['batch_token'],
                }),
                content_type='application/json',
            )
        self.assertEqual(r_reserved.status_code, 200)
        self.assertIsNone(r_reserved.json()['image_url'])
        self.assertEqual(r_reserved.json()['source'], 'procedural_fallback')
        quota.refresh_from_db()
        self.assertEqual(quota.poster_remaining, 3)

        # Spoofed batch_reserved without valid batch_token MUST still consume 1 slot
        with mock.patch.object(ai_gateway, 'call_gemini_generate_content', return_value=None):
            for expected_rem in (2, 1, 0):
                r_single = self.client.post(
                    '/api/v1/feed-studio/generate-image/',
                    data=json.dumps({'slideIndex': 0, 'imagePrompt': 'Single', 'batch_reserved': True}),
                    content_type='application/json',
                )
                self.assertEqual(r_single.status_code, 200)
                self.assertEqual(r_single.json()['quota']['poster_remaining'], expected_rem)

        # When quota reaches 0, single-slide regen is rejected
        r_zero = self.client.post(
            '/api/v1/feed-studio/generate-image/',
            data=json.dumps({'slideIndex': 0, 'imagePrompt': 'Over limit'}),
            content_type='application/json',
        )
        self.assertEqual(r_zero.status_code, 400)
        self.assertEqual(r_zero.json()['code'], 'QUOTA_EXCEEDED')

    def test_motion_feed_skill_and_save_persistence(self):
        self.assertIn('ken_burns', [m['key'] for m in MOTION_PRESETS])
        self.assertIn('kinetic_type', [m['key'] for m in MOTION_PRESETS])
        self.assertIn('Motion Feed Choreography Skill', get_motion_skill_markdown())

        self.client.get('/login/demo/dr_hendra/')
        with mock.patch.object(ai_gateway, 'call_gemini_generate_content', return_value=None):
            r_motion = self.client.post(
                '/api/v1/feed-studio/generate-motion/',
                data=json.dumps({'slideIndex': 2, 'motionPreset': 'kinetic_type', 'slide': {'headline': 'Test'}}),
                content_type='application/json',
            )
        self.assertEqual(r_motion.status_code, 200)
        self.assertEqual(r_motion.json()['motionPreset'], 'kinetic_type')

        # Save customized project without consuming poster quota
        quota_before = UsageQuota.objects.get(tenant=self.estetika, is_current=True).poster_used
        proj = FeedStudioProject.objects.get(tenant=self.estetika)
        slides = list(proj.slides_json)
        slides[0]['headline'] = 'CUSTOM HEADLINE BARU'
        r_save = self.client.post(
            '/api/v1/feed-studio/save/',
            data=json.dumps({
                'brand': {'name': 'Estetika Custom', 'typoStyle': 'editorial'},
                'motion': {'preset': 'parallax_stagger', 'durationSec': 5.0, 'loop': True},
                'posts': slides,
            }),
            content_type='application/json',
        )
        self.assertEqual(r_save.status_code, 200)
        proj.refresh_from_db()
        self.assertEqual(proj.brand_name, 'Estetika Custom')
        self.assertEqual(proj.typo_style, 'editorial')
        self.assertEqual(proj.motion_preset, 'parallax_stagger')
        self.assertEqual(proj.slides_json[0]['headline'], 'CUSTOM HEADLINE BARU')
        self.assertEqual(UsageQuota.objects.get(tenant=self.estetika, is_current=True).poster_used, quota_before)
