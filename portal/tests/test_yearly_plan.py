from unittest import mock

from django.test import TestCase

from portal.models import Tenant, ToolkitContentPlan
from portal.services import yearly_content_generator as ycg


class YearlyPlanTests(TestCase):
    def _setup(self):
        self.client.get('/login/demo/fitri_spoc/')
        t = Tenant.objects.filter(is_active=True).first()
        self.assertIsNotNone(t)
        return t

    def test_generate_fallback_roadmap_and_tracker(self):
        t = self._setup()
        calls = []
        with mock.patch.object(ycg, 'generate_gemini_json', return_value=None):
            summary = ycg.generate_yearly_content_plan(t, progress=lambda *a: calls.append(a))
        self.assertEqual(summary['total_created'], 156)
        self.assertEqual(ToolkitContentPlan.objects.filter(tenant=t).exclude(batch_id='').count(), 156)
        self.assertEqual(sum(1 for c in calls if c[1] == 'done'), 4)

        for tab, needle in (('yearly', b'Bulan 1'), ('overview', b'Peta Jalan Konten'), ('toolkit', b'Fase Peta Jalan')):
            r = self.client.get(f'/dashboard/toolkit/?tab={tab}&tenant={t.slug}')
            self.assertEqual(r.status_code, 200)
            self.assertIn(needle, r.content, tab)
        r = self.client.get(f'/dashboard/toolkit/?tab=toolkit&tenant={t.slug}')
        self.assertIn(b'BELUM POSTING', r.content)
        self.assertIn(b'trackerPhaseFilter', r.content)
        self.assertIn(b'yearlyLiveBanner', r.content)

    def test_progress_endpoint_and_client_forbidden(self):
        t = self._setup()
        r = self.client.get(f'/dashboard/toolkit/yearly/progress/?tenant={t.slug}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()['phases']), 4)

        from portal import toolkit_views as tv
        with tv._GEN_LOCK:
            tv._GEN_STATE[t.id] = tv._fresh_state()
            tv._GEN_STATE[t.id]['status'] = 'running'
        try:
            r_reattach = self.client.post(
                '/dashboard/toolkit/yearly/generate/',
                {'tenant_slug': t.slug},
                HTTP_X_REQUESTED_WITH='fetch',
            )
            self.assertEqual(r_reattach.status_code, 200)
            self.assertEqual(r_reattach.json()['state']['status'], 'running')
            self.assertFalse(r_reattach.json()['started'])
        finally:
            with tv._GEN_LOCK:
                tv._GEN_STATE.pop(t.id, None)

        self.client.get('/login/demo/dr_hendra/')
        r = self.client.post('/dashboard/toolkit/yearly/generate/')
        self.assertEqual(r.status_code, 403)
