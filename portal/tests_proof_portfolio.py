import re
from pathlib import Path
from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from portal.models import Tenant
from portal.seed_data import ensure_seed_data
from portal.services.mustdhiya_proof_catalog import (
    PARTNER_LOGOS,
    PORTFOLIO_PROJECTS,
    VERIFIED_PROJECT_TRANSFERS,
    get_proof_and_revenue_context,
)


EMOJI_REGEX = re.compile(
    "["
    "\U0001F300-\U0001F5FF"
    "\U0001F600-\U0001F64F"
    "\U0001F680-\U0001F6FF"
    "\U0001F900-\U0001F9FF"
    "\U0001FA70-\U0001FAFF"
    "\U00002702-\U000027B0"
    "]",
    flags=re.UNICODE,
)


class ProofPortfolioTests(TestCase):
    """Memverifikasi integritas katalog pendapatan, bukti transfer, portofolio, dan tema UI."""

    def setUp(self):
        ensure_seed_data()

    def test_all_cataloged_static_files_exist_on_disk(self):
        static_root = Path(settings.BASE_DIR) / 'portal' / 'static'
        ctx = get_proof_and_revenue_context(Tenant.objects.filter(is_active=True).select_related('package'))

        for row in VERIFIED_PROJECT_TRANSFERS:
            self.assertTrue((static_root / row['static_path']).exists(), f"Missing transfer proof: {row['static_path']}")

        for proj in PORTFOLIO_PROJECTS:
            self.assertTrue((static_root / proj['logo_path']).exists(), f"Missing logo: {proj['logo_path']}")
            self.assertTrue((static_root / proj['preview_path']).exists(), f"Missing preview: {proj['preview_path']}")

        for partner in PARTNER_LOGOS:
            self.assertTrue((static_root / partner['logo']).exists(), f"Missing partner logo: {partner['logo']}")

        for item in ctx['bimbel_2025_proofs'][:10] + ctx['bimbel_2024_proofs'][:10] + ctx['certificates'][:10]:
            self.assertTrue((static_root / item['static_path']).exists(), f"Missing scanned asset: {item['static_path']}")

    def test_revenue_ledger_totals_are_exact_without_double_counting(self):
        active_tenants = Tenant.objects.filter(is_active=True).select_related('package')
        ctx = get_proof_and_revenue_context(active_tenants=active_tenants)
        summary = ctx['revenue_summary']

        self.assertEqual(summary['verified_project_cash_in'], 55545978)
        self.assertEqual(summary['verified_project_cash_in_display'], 'Rp 55.545.978')
        self.assertEqual(summary['verified_infra_outlay'], 7506641)
        self.assertEqual(summary['verified_gross_project_flow'], 63052619)
        self.assertEqual(summary['historical_revenue_headline'], 'Rp 60.000.000+')
        # Nilai kontrak Arbansyah ditampilkan terpisah dari kas terverifikasi (tidak digandakan)
        self.assertEqual(summary['arbansyah_contract_value'], 60000000)
        self.assertEqual(summary['arbansyah_contract_value_display'], 'Rp 60.000.000')
        self.assertEqual(summary['arbansyah_verified_amount_display'], 'Rp 19.015.978')
        self.assertGreaterEqual(summary['bimbel_2025_count'], 40)
        self.assertGreaterEqual(summary['bimbel_2024_count'], 30)
        self.assertGreater(summary['active_ddaas_mrr'], 0)

    def test_landing_and_proof_portfolio_pages_render_and_are_emoji_free(self):
        for route_name in ['portal:landing', 'portal:proof_portfolio']:
            resp = self.client.get(reverse(route_name))
            self.assertEqual(resp.status_code, 200)
            html = resp.content.decode('utf-8')
            self.assertIn('data-theme="mdtglass"', html)
            self.assertIn('Rp 60.000.000+', html)
            self.assertIn('Rp 55.545.978', html)
            self.assertIn('Rp 60.000.000', html)
            self.assertIn('Rp 19.015.978', html)
            self.assertIn('bmg.co.id', html)
            self.assertIsNone(EMOJI_REGEX.search(html), f"Found disallowed emoji in {route_name}")
