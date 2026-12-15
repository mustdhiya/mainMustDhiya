"""
Unit tests untuk upgrade WYSIWYG pada AI Feed Studio (/dashboard/feed-studio/):
- Render halaman /dashboard/feed-studio/ (HTTP 200, #wysiwygFormatBar, html-to-image,
  kontrol Undo/Redo/Inline/Pan, zero emoji)
- Isolasi RBAC multi-tenant (HTTP 403 lintas tenant)
- Persistensi semua field WYSIWYG & Visual Grading via POST /api/v1/feed-studio/save/
"""

import json
import re

from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase

from portal.models import FeedStudioProject, Tenant, UsageQuota, UserProfile
from portal.seed_data_packages import seed_subscription_packages
from portal.services.feed_studio_service import get_or_create_feed_project


EMOJI_RE = re.compile(
    '[\U0001F300-\U0001FAFF\U00002702-\U000027B0\U000024C2-\U0001F251]+',
    flags=re.UNICODE,
)


def _create_studio_tenant(slug: str, name: str, owner_username: str):
    packages = seed_subscription_packages()
    tenant, _ = Tenant.objects.get_or_create(
        slug=slug,
        defaults={
            'company_name': name,
            'package': packages['PILOT'],
            'spoc_name': 'SPOC MDT',
            'industry_type': 'Pendidikan Kesehatan',
        },
    )
    UsageQuota.objects.get_or_create(
        tenant=tenant,
        is_current=True,
        defaults={'period_month': 'Desember 2026', 'poster_total': 20},
    )
    owner, _ = User.objects.get_or_create(
        username=owner_username,
        defaults={'email': f'{owner_username}@uji.id'},
    )
    UserProfile.objects.update_or_create(
        user=owner,
        defaults={'role': 'OWNER', 'tenant': tenant},
    )
    return tenant, owner


class FeedStudioWysiwygTests(TestCase):
    def setUp(self):
        self.tenant, self.owner = _create_studio_tenant(
            slug='stiksam-wysiwyg',
            name='STIKSAM WYSIWYG Test',
            owner_username='owner_wysiwyg_1',
        )
        self.other_tenant, self.other_owner = _create_studio_tenant(
            slug='klinik-wysiwyg-other',
            name='Klinik Other WYSIWYG',
            owner_username='owner_wysiwyg_2',
        )

    def test_feed_studio_renders_wysiwyg_bar_and_is_emoji_free(self):
        self.client.force_login(self.owner)
        resp = self.client.get(f'/dashboard/feed-studio/?tenant={self.tenant.slug}')
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')

        for marker in (
            'id="wysiwygFormatBar"',
            'class="studio-faq',
            'toggleWysiwygToolbar()',
            'toggleRightPanel()',
            'toggleLeftSidebar()',
            'toggleAllInspectorFaqs()',
            'flex-nowrap',
            'max-w-[940px]',
            'html-to-image.min.js',
            'feed_studio_styles.js',
            'toggleWysiwygEditMode()',
            'togglePhotoPanMode()',
            'wysiwygUndo()',
            'wysiwygRedo()',
            'resetSelectedSlidePosition()',
        ):
            self.assertIn(marker, html)

        js_path = Path(settings.BASE_DIR) / 'portal' / 'static' / 'portal' / 'js' / 'feed_studio.js'
        js_src = js_path.read_text(encoding='utf-8')
        self.assertIn('artboard-prompt-strip-', js_src)
        self.assertIn('prompt-faq', js_src)
        self.assertIn('openSlidePromptInInspector', js_src)
        self.assertNotIn('buildPromptBlueprintOverlay', js_src)

        self.assertIsNone(
            EMOJI_RE.search(html),
            'Halaman AI Feed Studio tidak boleh mengandung emoji.',
        )

    def test_save_api_persists_all_wysiwyg_and_visual_grading_fields(self):
        self.client.force_login(self.owner)
        project = get_or_create_feed_project(self.tenant)
        posts = list(project.slides_json)
        self.assertEqual(len(posts), 9)

        posts[0].update({
            'headline': 'Kuliah Farmasi Unggul di Kaltim',
            'layoutType': 45,
            'fontScale': 115,
            'textItalic': True,
            'textWeight': 'normal',
            'textUppercase': False,
            'textColor': '#FACC15',
            'textAlign': 'center',
            'headOffsetX': 18,
            'headOffsetY': -12,
            'imageFilter': 'warm',
            'imageBrightness': 112,
            'imageContrast': 108,
            'imageBlur': 2,
            'imageZoom': 120,
            'imagePosition': '35% 25%',
            'imageSource': 'pollinations_ai',
            'imageUrl': 'https://image.pollinations.ai/prompt/editorial-test?width=768&height=960',
        })

        resp = self.client.post(
            '/api/v1/feed-studio/save/',
            data=json.dumps({'posts': posts}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.json().get('ok'))

        refreshed = FeedStudioProject.objects.get(tenant=self.tenant)
        s0 = refreshed.slides_json[0]
        self.assertEqual(s0['headline'], 'Kuliah Farmasi Unggul di Kaltim')
        self.assertEqual(s0['layoutType'], 45)
        self.assertEqual(s0['fontScale'], 115)
        self.assertTrue(s0['textItalic'])
        self.assertEqual(s0['textWeight'], 'normal')
        self.assertFalse(s0['textUppercase'])
        self.assertEqual(s0['textColor'], '#FACC15')
        self.assertEqual(s0['textAlign'], 'center')
        self.assertEqual(s0['headOffsetX'], 18)
        self.assertEqual(s0['headOffsetY'], -12)
        self.assertEqual(s0['imageFilter'], 'warm')
        self.assertEqual(s0['imageBrightness'], 112)
        self.assertEqual(s0['imageContrast'], 108)
        self.assertEqual(s0['imageBlur'], 2)
        self.assertEqual(s0['imageZoom'], 120)
        self.assertEqual(s0['imagePosition'], '35% 25%')
        self.assertEqual(s0['imageSource'], 'pollinations_ai')
        self.assertTrue(s0['imageUrl'].startswith('https://image.pollinations.ai/'))

    def test_rbac_blocks_cross_tenant_owner_403(self):
        self.client.force_login(self.other_owner)
        resp_view = self.client.get(f'/dashboard/feed-studio/?tenant={self.tenant.slug}')
        self.assertEqual(resp_view.status_code, 403)

        resp_save = self.client.post(
            '/api/v1/feed-studio/save/',
            data=json.dumps({'tenant_slug': self.tenant.slug, 'posts': []}),
            content_type='application/json',
        )
        self.assertEqual(resp_save.status_code, 403)

    def test_dashboard_and_studio_modals_have_scroll_shell_and_no_emojis(self):
        self.client.force_login(self.owner)

        resp_dash = self.client.get(f'/dashboard/?tenant={self.tenant.slug}')
        self.assertEqual(resp_dash.status_code, 200)
        dash_html = resp_dash.content.decode('utf-8')
        for marker in (
            'id="businessConfigModal"',
            'id="briefModal"',
            'modal-scroll-shell',
            'modal-scroll-body',
            'min-h-0 flex-1 space-y-3.5 overflow-y-auto',
            'min-h-0 flex-1 space-y-4 overflow-y-auto',
        ):
            self.assertIn(marker, dash_html)
        self.assertIsNone(
            EMOJI_RE.search(dash_html),
            'Halaman /dashboard/ tidak boleh mengandung emoji.',
        )

        resp_studio = self.client.get(f'/dashboard/feed-studio/?tenant={self.tenant.slug}')
        self.assertEqual(resp_studio.status_code, 200)
        studio_html = resp_studio.content.decode('utf-8')
        for marker in ('id="setupModal"', 'modal-scroll-shell', 'modal-scroll-body'):
            self.assertIn(marker, studio_html)

    def test_brida_recommendation_showcase_rendered_and_pii_protected(self):
        for path in ('/', '/portofolio-bukti-tf/'):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)
            html = resp.content.decode('utf-8')
            self.assertIn('000.9.2/2010/II/Litbang/2026', html)
            self.assertIn('surat_rekomendasi_brida_kaltim_riim_2026.png', html)
            self.assertIn('RIIM Startup BRIDA', html)
            self.assertNotIn('6472061012030003', html)
            self.assertIsNone(
                EMOJI_RE.search(html),
                f'Halaman {path} tidak boleh mengandung emoji.',
            )

    def test_landing_wysiwyg_minimalist_and_rbac_persistence(self):
        from portal.models import LandingPageConfig

        # 1. Anonymous user sees minimalist accordions, NO admin WYSIWYG bar, and gets 403 on save
        resp_anon = self.client.get('/')
        self.assertEqual(resp_anon.status_code, 200)
        anon_html = resp_anon.content.decode('utf-8')
        self.assertIn('lp-faq-panel', anon_html)
        self.assertNotIn('id="lpWysiwygBar"', anon_html)
        self.assertNotIn('landing_wysiwyg.js', anon_html)
        self.assertIsNone(EMOJI_RE.search(anon_html))

        resp_anon_save = self.client.post(
            '/api/v1/landing/wysiwyg/save/',
            data=json.dumps({'blocks': {'hero_title': 'Blocked'}, 'hidden_sections': []}),
            content_type='application/json',
        )
        self.assertEqual(resp_anon_save.status_code, 403)

        # 2. Tenant OWNER gets 403 on save
        self.client.force_login(self.owner)
        resp_owner_save = self.client.post(
            '/api/v1/landing/wysiwyg/save/',
            data=json.dumps({'blocks': {'hero_title': 'Blocked Owner'}, 'hidden_sections': []}),
            content_type='application/json',
        )
        self.assertEqual(resp_owner_save.status_code, 403)

        # 3. SUPER_ADMIN sees WYSIWYG bar and can persist changes
        admin_user, _ = User.objects.get_or_create(
            username='admin_landing_wysiwyg',
            defaults={'email': 'admin_lp@uji.id'},
        )
        UserProfile.objects.update_or_create(
            user=admin_user,
            defaults={'role': 'SUPER_ADMIN', 'tenant': self.tenant},
        )
        self.client.force_login(admin_user)

        resp_admin = self.client.get('/')
        self.assertEqual(resp_admin.status_code, 200)
        admin_html = resp_admin.content.decode('utf-8')
        self.assertIn('id="lpWysiwygBar"', admin_html)
        self.assertIn('landing_wysiwyg.js', admin_html)

        resp_save = self.client.post(
            '/api/v1/landing/wysiwyg/save/',
            data=json.dumps({
                'blocks': {'hero_title': 'Departemen Digital Minimalis MDT'},
                'hidden_sections': ['tentang'],
            }),
            content_type='application/json',
        )
        self.assertEqual(resp_save.status_code, 200)
        self.assertTrue(resp_save.json().get('ok'))

        cfg = LandingPageConfig.objects.get(slug='main')
        self.assertEqual(cfg.blocks_json.get('hero_title'), 'Departemen Digital Minimalis MDT')
        self.assertEqual(cfg.hidden_sections_json, ['tentang'])

        # Anonymous visitor immediately sees persisted edit
        self.client.logout()
        resp_updated = self.client.get('/')
        self.assertEqual(resp_updated.status_code, 200)
        self.assertIn('Departemen Digital Minimalis MDT', resp_updated.content.decode('utf-8'))
