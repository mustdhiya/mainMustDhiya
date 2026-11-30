from unittest import mock

from django.test import TestCase

from portal.models import AdSpyItem, Tenant
from portal.services import competitor_research_generator as crg


class CompetitorResearchTests(TestCase):
    def _setup(self):
        self.client.get('/login/demo/fitri_spoc/')
        t = Tenant.objects.filter(is_active=True).first()
        self.assertIsNotNone(t)
        return t

    def test_generate_competitor_fallback_and_render(self):
        t = self._setup()
        before = AdSpyItem.objects.filter(tenant=t).count()
        steps = []
        with mock.patch.object(crg, 'generate_gemini_json', return_value=None):
            summary = crg.generate_competitor_research(
                t,
                progress=lambda *a: steps.append(a),
            )
        self.assertEqual(summary['total_created'], 6)
        self.assertEqual(AdSpyItem.objects.filter(tenant=t).count(), before + 6)
        self.assertTrue(any(s[0] == 'STEP3' and s[1] == 'done' for s in steps))

        r = self.client.get(f'/dashboard/toolkit/?tab=competitor&tenant={t.slug}')
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'Klasifikasi Brand Kompetitor', r.content)
        self.assertIn(b'competitorLiveBanner', r.content)
        self.assertIn(b'Generate Riset Kompetitor AI', r.content)

    def test_competitor_progress_reattach_and_client_forbidden(self):
        t = self._setup()
        r = self.client.get(f'/dashboard/toolkit/competitor/progress/?tenant={t.slug}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()['steps']), 3)

        from portal import toolkit_views as tv
        with tv._COMP_LOCK:
            tv._COMP_STATE[t.id] = tv._fresh_comp_state()
            tv._COMP_STATE[t.id]['status'] = 'running'
        try:
            r_reattach = self.client.post(
                '/dashboard/toolkit/competitor/generate/',
                {'tenant_slug': t.slug},
                HTTP_X_REQUESTED_WITH='fetch',
            )
            self.assertEqual(r_reattach.status_code, 200)
            self.assertEqual(r_reattach.json()['state']['status'], 'running')
            self.assertFalse(r_reattach.json()['started'])
        finally:
            with tv._COMP_LOCK:
                tv._COMP_STATE.pop(t.id, None)

        self.client.get('/login/demo/dr_hendra/')
        r = self.client.post('/dashboard/toolkit/competitor/generate/')
        self.assertEqual(r.status_code, 403)
