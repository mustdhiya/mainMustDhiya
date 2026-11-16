from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import InstructionTicket, ReportDocument, RevisionLog, SubscriptionPackage, Tenant, UsageQuota
from .seed_data import ensure_seed_data


class MDTDigitalDepartmentPortalTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.owner_user = User.objects.get(username='dr_hendra')
        self.spoc_user = User.objects.get(username='fitri_spoc')
        self.tenant = Tenant.objects.get(slug='klinik-estetika-borneo')

    def _assert_no_emojis(self, html_text: str):
        for ch in html_text:
            code = ord(ch)
            # Check Unicode emoji blocks (Emoticons, Misc Symbols & Pictographs, Transport/Map, Supplemental Symbols)
            self.assertFalse(
                0x1F300 <= code <= 0x1FAFF or 0x2600 <= code <= 0x27BF,
                f"Found disallowed emoji/symbol character {repr(ch)} (U+{code:04X}) in rendered UI",
            )

    def test_landing_page_renders_all_strategic_elements_and_glass_design(self):
        response = self.client.get(reverse('portal:landing'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        # Hero Headline & Sub-headline
        self.assertIn('Satu Departemen Operasional Digital Matang', content)
        self.assertIn('CS WhatsApp AI &lt;2 Menit', content)
        # Trust Badges
        self.assertIn('Binaan BRIDA Provinsi Kaltim', content)
        self.assertIn('FST UMKT', content)
        self.assertIn('1609260063203', content)
        self.assertIn('TOP 3.000 Founders Arena 2026', content)
        # 4 Pricing Packages
        self.assertIn('Paid Pilot 14-Hari', content)
        self.assertIn('Starter Package', content)
        self.assertIn('Growth Package', content)
        self.assertIn('Business Package', content)
        # DaisyUI, Lucide Icons & Glassmorphism
        self.assertIn('daisyui', content)
        self.assertIn('data-lucide=', content)
        self.assertIn('data-theme="mdtglass"', content)
        self._assert_no_emojis(content)

    def test_login_and_report_print_pages_have_no_emojis(self):
        login_res = self.client.get(reverse('portal:login'))
        self.assertEqual(login_res.status_code, 200)
        self._assert_no_emojis(login_res.content.decode('utf-8'))

        self.client.force_login(self.owner_user)
        report = ReportDocument.objects.filter(tenant=self.tenant).first()
        rep_res = self.client.get(reverse('portal:download_report', args=[report.id]))
        self.assertEqual(rep_res.status_code, 200)
        self._assert_no_emojis(rep_res.content.decode('utf-8'))

    def test_multi_tenant_dashboard_and_initial_quota_values(self):
        self.client.force_login(self.owner_user)
        response = self.client.get(reverse('portal:dashboard'))
        self.assertEqual(response.status_code, 200)
        content = response.content.decode('utf-8')
        self.assertIn('id="virtual-office"', content)
        self.assertIn('id="officeParticleCanvas"', content)
        self.assertIn('id="officeTaskDock"', content)
        self.assertIn('agent-cs-ai', content)
        self.assertIn('Tugas yang Sudah Diberikan', content)
        self.assertIn('id="briefModal"', content)
        self.assertIn('ticket-modal-', content)
        self.assertIn('role="tablist"', content)
        self.assertIn('data-lucide=', content)
        self._assert_no_emojis(content)

        quota = self.tenant.current_quota
        # Sesuai spesifikasi: Sisa 12 dari 20 Poster, Sisa 4 dari 8 Video, SLA 1.2 Menit, Uptime 99.9%
        self.assertEqual(quota.poster_remaining, 12)
        self.assertEqual(quota.poster_total, 20)
        self.assertEqual(quota.video_remaining, 4)
        self.assertEqual(quota.video_total, 8)
        self.assertAlmostEqual(quota.wa_response_avg_minutes, 1.2)
        self.assertAlmostEqual(quota.wa_uptime_percent, 99.9)

    def test_automatic_quota_deduction_when_ticket_status_becomes_done(self):
        quota_before = self.tenant.current_quota
        initial_poster_remaining = quota_before.poster_remaining

        ticket = InstructionTicket.objects.create(
            tenant=self.tenant,
            created_by=self.owner_user,
            division='MEDIA_CONTENT',
            quota_category='POSTER',
            title='Poster Edukasi Skin Barrier Baru',
            description='Desain poster 1 slide untuk feed Instagram',
            priority='NORMAL',
            status='SUBMITTED',
        )
        self.assertFalse(ticket.quota_deducted)

        # Ubah status menjadi DONE -> kuota harus otomatis berkurang 1
        ticket.status = 'DONE'
        ticket.save()

        quota_after = UsageQuota.objects.get(pk=quota_before.pk)
        self.assertTrue(ticket.quota_deducted)
        self.assertEqual(quota_after.poster_remaining, initial_poster_remaining - 1)

        # Pastikan idempoten (save ulang pada status DONE tidak memotong kuota 2 kali)
        ticket.save()
        quota_recheck = UsageQuota.objects.get(pk=quota_before.pk)
        self.assertEqual(quota_recheck.poster_remaining, initial_poster_remaining - 1)

    def test_revision_guardrail_triggers_change_order_above_two_revisions(self):
        ticket = InstructionTicket.objects.create(
            tenant=self.tenant,
            created_by=self.owner_user,
            division='MEDIA_CONTENT',
            quota_category='VIDEO',
            title='Video Reels Testimoni Pasien',
            description='Durasi 30 detik',
            status='INTERNAL_REVIEW',
        )
        RevisionLog.objects.create(ticket=ticket, requested_by=self.owner_user, revision_number=1, notes='Revisi 1')
        RevisionLog.objects.create(ticket=ticket, requested_by=self.owner_user, revision_number=2, notes='Revisi 2')
        ticket.refresh_from_db()
        self.assertEqual(ticket.revision_count, 2)
        self.assertFalse(ticket.is_change_order)

        RevisionLog.objects.create(ticket=ticket, requested_by=self.owner_user, revision_number=3, notes='Revisi 3 Over Limit')
        ticket.refresh_from_db()
        self.assertEqual(ticket.revision_count, 3)
        self.assertTrue(ticket.is_change_order)

    def test_rest_api_endpoints(self):
        pkg_res = self.client.get(reverse('portal:api_packages'))
        self.assertEqual(pkg_res.status_code, 200)
        self.assertEqual(len(pkg_res.json()), 4)

        self.client.force_login(self.spoc_user)
        quota_res = self.client.get(reverse('portal:api_quotas'))
        self.assertEqual(quota_res.status_code, 200)
        self.assertGreaterEqual(len(quota_res.json()), 2)

    def test_dashboard_status_filter_and_spoc_leads(self):
        self.client.force_login(self.spoc_user)
        res = self.client.get(reverse('portal:dashboard'), {'tenant': self.tenant.slug, 'status': 'DONE'})
        self.assertEqual(res.status_code, 200)
        self.assertTrue(all(t.status == 'DONE' for t in res.context['tickets']))
        self.assertIn('id="leads"', res.content.decode('utf-8'))

    def test_dashboard_forms_create_ticket_and_revision(self):
        self.client.force_login(self.owner_user)
        res = self.client.post(reverse('portal:create_ticket'), {
            'division': 'CS_AI', 'quota_category': 'AUTO', 'priority': 'NORMAL',
            'title': 'Update jam operasional', 'description': 'Buka 08.00-21.00',
        })
        self.assertEqual(res.status_code, 302)
        ticket = InstructionTicket.objects.get(title='Update jam operasional')
        self.assertEqual(ticket.quota_category, 'NONE')

        self.client.post(reverse('portal:request_revision', args=[ticket.id]), {'revision_notes': 'Ubah jam'})
        ticket.refresh_from_db()
        self.assertEqual(ticket.revision_count, 1)
