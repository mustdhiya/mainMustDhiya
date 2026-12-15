import json
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import (
    InstructionTicket,
    OmnichannelCSConfig,
    OmnichannelChatSession,
    ReportDocument,
    RevisionLog,
    SubscriptionPackage,
    Tenant,
    UsageQuota,
    WhatsAppLead,
    WhatsAppMessageLog,
    ContentToolkitProfile,
    AdSpyItem,
    ToolkitContentPlan,
)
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

    def test_owner_business_and_marketing_dna_configuration_flow(self):
        self.client.force_login(self.owner_user)
        res = self.client.post(reverse('portal:update_business_config'), {
            'tenant_slug': self.tenant.slug,
            'company_name': 'Klinik Estetika & Derma Borneo Utama',
            'industry_type': 'Klinik Kecantikan & Dermatologi Medis',
            'business_description': 'Klinik estetika medis berizin dengan fokus Laser Pico & Skin Barrier Repair.',
            'target_audience': 'Wanita & Pria 24-45 tahun di Samarinda & Balikpapan.',
            'brand_voice': 'Profesional, Edukatif & Empatik',
            'marketing_strategy': 'Edukasi perawatan dokter Sp.DVE dan arahkan semua CTA ke reservasi WhatsApp AI.',
            'content_guidelines': 'Reels 30-45 detik hook masalah kulit, carousel 7 slide bersih, dilarang overclaim.',
            'visual_identity_notes': 'Warm Beige, Champagne Gold & Deep Charcoal',
            'next_action': 'open_brief',
        })
        self.assertEqual(res.status_code, 302)
        self.assertIn('open_brief=1', res['Location'])

        self.tenant.refresh_from_db()
        self.assertTrue(self.tenant.is_onboarding_completed)
        self.assertTrue(self.tenant.has_business_dna)
        self.assertIn('Laser Pico', self.tenant.business_description)
        self.assertIn('Reels 30-45 detik', self.tenant.content_guidelines)


class OmnichannelAICSTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.owner_estetika = User.objects.get(username='dr_hendra')
        self.owner_dental = User.objects.get(username='drg_maya')
        self.spoc_user = User.objects.get(username='fitri_spoc')
        self.tenant_estetika = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.tenant_dental = Tenant.objects.get(slug='borneo-dental-multi-branch')

    def _assert_no_emojis(self, html_text: str):
        for ch in html_text:
            code = ord(ch)
            self.assertFalse(
                0x1F300 <= code <= 0x1FAFF or 0x2600 <= code <= 0x27BF,
                f"Found disallowed emoji/symbol character {repr(ch)} (U+{code:04X}) in rendered UI",
            )

    def test_seed_data_creates_six_channels_and_audit_sessions_idempotently(self):
        ensure_seed_data()
        expected_channels = {'WHATSAPP', 'TELEGRAM', 'INSTAGRAM', 'SHOPEE', 'TOKOPEDIA', 'TIKTOK'}
        est_configs = OmnichannelCSConfig.objects.filter(tenant=self.tenant_estetika)
        dnt_configs = OmnichannelCSConfig.objects.filter(tenant=self.tenant_dental)

        self.assertEqual(est_configs.count(), 6)
        self.assertEqual(dnt_configs.count(), 6)
        self.assertEqual(set(est_configs.values_list('channel', flat=True)), expected_channels)
        self.assertEqual(set(dnt_configs.values_list('channel', flat=True)), expected_channels)

        est_sessions = OmnichannelChatSession.objects.filter(tenant=self.tenant_estetika)
        self.assertEqual(est_sessions.count(), 6)
        self.assertEqual(est_sessions.filter(status='ONGOING').count(), 3)
        self.assertEqual(est_sessions.filter(status='COMPLETED').count(), 3)
        self.assertEqual(est_sessions.filter(needs_follow_up=True, follow_up_resolved=False).count(), 3)
        self.assertEqual(est_sessions.filter(follow_up_resolved=True).count(), 1)

    def test_six_channel_config_persistence_via_portal_ui(self):
        self.client.force_login(self.owner_estetika)
        channels = ['WHATSAPP', 'TELEGRAM', 'INSTAGRAM', 'SHOPEE', 'TOKOPEDIA', 'TIKTOK']

        for idx, ch in enumerate(channels, start=1):
            res = self.client.post(reverse('portal:omnichannel_config_update'), {
                'tenant_slug': self.tenant_estetika.slug,
                'channel': ch,
                'is_enabled': 'on' if idx % 2 == 1 else '',
                'use_business_dna': 'on',
                'auto_reply_mode': 'HYBRID_DRAFT' if idx % 2 == 0 else 'AI_AUTO',
                'channel_identifier': f'id-{ch.lower()}-{idx}',
                'ai_persona_prompt': f'Persona khusus {ch}',
                'greeting_message': f'Halo dari {ch}',
                'fallback_message': f'Eskalasi dari {ch}',
                'follow_up_keywords': f'kw{idx},promo',
                'escalation_target': f'PIC {ch}',
                'sla_target_minutes': str(1.0 + idx * 0.1),
            })
            self.assertEqual(res.status_code, 302)

        for idx, ch in enumerate(channels, start=1):
            cfg = OmnichannelCSConfig.objects.get(tenant=self.tenant_estetika, channel=ch)
            self.assertEqual(cfg.is_enabled, idx % 2 == 1)
            self.assertEqual(cfg.channel_identifier, f'id-{ch.lower()}-{idx}')
            self.assertEqual(cfg.ai_persona_prompt, f'Persona khusus {ch}')
            self.assertEqual(cfg.auto_reply_mode, 'HYBRID_DRAFT' if idx % 2 == 0 else 'AI_AUTO')

    def test_session_audit_counts_ongoing_completed_perlu_di_up_and_filters(self):
        self.client.force_login(self.owner_estetika)

        res = self.client.get(reverse('portal:dashboard'), {
            'omni_channel': 'SHOPEE',
            'omni_status': 'COMPLETED',
            'omni_followup': 'needs',
        })
        self.assertEqual(res.status_code, 200)
        counts = res.context['omnichannel_counts']
        self.assertEqual(counts['total'], 6)
        self.assertEqual(counts['ongoing'], 3)
        self.assertEqual(counts['completed'], 3)
        self.assertEqual(counts['needs_follow_up'], 3)
        self.assertEqual(counts['follow_up_resolved'], 1)

        filtered = list(res.context['omnichannel_sessions'])
        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].external_session_id, 'SHP-EST-2611-03')

        # Ensure ticket ?status=DONE filter does not collide with ?omni_status=ONGOING
        res_combined = self.client.get(reverse('portal:dashboard'), {
            'status': 'DONE',
            'omni_status': 'ONGOING',
        })
        self.assertEqual(res_combined.status_code, 200)
        self.assertTrue(all(t.status == 'DONE' for t in res_combined.context['tickets']))
        self.assertTrue(all(s.status == 'ONGOING' for s in res_combined.context['omnichannel_sessions']))

    def test_local_ui_simulation_and_session_update_actions(self):
        self.client.force_login(self.owner_estetika)

        sim_res = self.client.post(reverse('portal:omnichannel_simulate'), {
            'tenant_slug': self.tenant_estetika.slug,
            'channel': 'TIKTOK',
            'status': 'ONGOING',
            'customer_name': 'Lina Oktavia',
            'customer_handle': '@linaoktavia',
            'message': 'Kak mau tanya promo cicilan laser bulan ini',
        })
        self.assertEqual(sim_res.status_code, 302)

        session = OmnichannelChatSession.objects.get(
            tenant=self.tenant_estetika,
            channel='TIKTOK',
            customer_name='Lina Oktavia',
        )
        self.assertEqual(session.source, 'SIMULATION')
        self.assertEqual(session.status, 'ONGOING')
        self.assertTrue(session.needs_follow_up)
        self.assertFalse(session.follow_up_resolved)
        self.assertGreaterEqual(len(session.transcript_json), 2)

        # Quick action: complete + resolve_follow_up
        self.client.post(reverse('portal:omnichannel_session_update', args=[session.id]), {'action': 'complete'})
        session.refresh_from_db()
        self.assertEqual(session.status, 'COMPLETED')
        self.assertIsNotNone(session.ended_at)

        self.client.post(reverse('portal:omnichannel_session_update', args=[session.id]), {'action': 'resolve_follow_up'})
        session.refresh_from_db()
        self.assertTrue(session.needs_follow_up)
        self.assertTrue(session.follow_up_resolved)

        # Modal update with staff_reply & unchecking follow-up flags
        self.client.post(reverse('portal:omnichannel_session_update', args=[session.id]), {
            'update_follow_up_flags': '1',
            'status': 'ONGOING',
            'follow_up_reason': 'Sudah dijawab manual oleh admin',
            'staff_reply': 'Halo Kak Lina, promo cicilan 0% sudah kami kirim via DM.',
        })
        session.refresh_from_db()
        self.assertEqual(session.status, 'ONGOING')
        self.assertIsNone(session.ended_at)
        self.assertFalse(session.needs_follow_up)
        self.assertFalse(session.follow_up_resolved)
        self.assertEqual(session.transcript_json[-1]['role'], 'STAFF')

    def test_webhook_endpoint_auth_create_update_and_status_codes(self):
        url = reverse('portal:api_omnichannel_webhook')

        # 405 on GET
        self.assertEqual(self.client.get(url).status_code, 405)

        # 401 when missing token or wrong token
        self.assertEqual(
            self.client.post(url, data=json.dumps({'tenant_slug': 'klinik-estetika-borneo'}), content_type='application/json').status_code,
            401,
        )
        with override_settings(OMNICHANNEL_WEBHOOK_SECRET='secret-prod-123'):
            self.assertEqual(
                self.client.post(
                    url,
                    data=json.dumps({'tenant_slug': 'klinik-estetika-borneo'}),
                    content_type='application/json',
                    HTTP_X_MDT_WEBHOOK_TOKEN='wrong-token',
                ).status_code,
                401,
            )

            # 400 on malformed JSON and non-dict JSON
            self.assertEqual(
                self.client.post(
                    url,
                    data='{bad json',
                    content_type='application/json',
                    HTTP_X_MDT_WEBHOOK_TOKEN='secret-prod-123',
                ).status_code,
                400,
            )
            self.assertEqual(
                self.client.post(
                    url,
                    data=json.dumps(['not', 'an', 'object']),
                    content_type='application/json',
                    HTTP_X_MDT_WEBHOOK_TOKEN='secret-prod-123',
                ).status_code,
                400,
            )

            # 404 unknown tenant
            res_404 = self.client.post(
                url,
                data=json.dumps({'tenant_slug': 'unknown-tenant', 'channel': 'WHATSAPP', 'session_id': 'S1', 'message': 'hi'}),
                content_type='application/json',
                HTTP_X_MDT_WEBHOOK_TOKEN='secret-prod-123',
            )
            self.assertEqual(res_404.status_code, 404)

            # 403 inactive tenant
            self.tenant_dental.is_active = False
            self.tenant_dental.save(update_fields=['is_active'])
            res_403 = self.client.post(
                url,
                data=json.dumps({'tenant_slug': self.tenant_dental.slug, 'channel': 'WHATSAPP', 'session_id': 'S1', 'message': 'hi'}),
                content_type='application/json',
                HTTP_X_MDT_WEBHOOK_TOKEN='secret-prod-123',
            )
            self.assertEqual(res_403.status_code, 403)
            self.tenant_dental.is_active = True
            self.tenant_dental.save(update_fields=['is_active'])

            # 400 invalid channel / status / timestamp
            self.assertEqual(
                self.client.post(
                    url,
                    data=json.dumps({'tenant_slug': self.tenant_estetika.slug, 'channel': 'INVALID_CH', 'session_id': 'S1', 'message': 'hi'}),
                    content_type='application/json',
                    HTTP_X_MDT_WEBHOOK_TOKEN='secret-prod-123',
                ).status_code,
                400,
            )
            self.assertEqual(
                self.client.post(
                    url,
                    data=json.dumps({'tenant_slug': self.tenant_estetika.slug, 'channel': 'SHOPEE', 'session_id': 'S1', 'message': 'hi', 'status': 'BOGUS'}),
                    content_type='application/json',
                    HTTP_X_MDT_WEBHOOK_TOKEN='secret-prod-123',
                ).status_code,
                400,
            )

            # 201 Created
            res_201 = self.client.post(
                url,
                data=json.dumps({
                    'tenant_slug': self.tenant_estetika.slug,
                    'channel': 'TELEGRAM',
                    'session_id': 'TG-WEBHOOK-900',
                    'customer_name': 'Fajar Nugroho',
                    'customer_handle': '@fajar_n',
                    'message': 'Halo, saya mau booking jadwal laser.',
                    'ai_reply': 'Baik Pak Fajar, kami catat permintaan jadwalnya.',
                    'status': 'ONGOING',
                    'perlu_di_up': True,
                    'follow_up_reason': 'Booking jadwal laser',
                }),
                content_type='application/json',
                HTTP_X_MDT_WEBHOOK_TOKEN='secret-prod-123',
            )
            self.assertEqual(res_201.status_code, 201)
            body_201 = res_201.json()
            self.assertTrue(body_201['ok'])
            self.assertEqual(body_201['action'], 'created')
            self.assertEqual(body_201['audit_counts']['total'], 7)
            self.assertEqual(body_201['audit_counts']['needs_follow_up'], 4)

            # 200 Updated via Bearer header
            res_200 = self.client.post(
                url,
                data=json.dumps({
                    'tenant_slug': self.tenant_estetika.slug,
                    'channel': 'TELEGRAM',
                    'session_id': 'TG-WEBHOOK-900',
                    'message': 'Terima kasih, sudah dikonfirmasi.',
                    'status': 'COMPLETED',
                }),
                content_type='application/json',
                HTTP_AUTHORIZATION='Bearer secret-prod-123',
            )
            self.assertEqual(res_200.status_code, 200)
            self.assertEqual(res_200.json()['action'], 'updated')
            self.assertEqual(res_200.json()['session']['status'], 'COMPLETED')

        # Fail-closed when DEBUG=False and no explicit secret configured
        with override_settings(DEBUG=False, OMNICHANNEL_WEBHOOK_SECRET=''):
            res_fail_closed = self.client.post(
                url,
                data=json.dumps({'tenant_slug': self.tenant_estetika.slug, 'channel': 'WHATSAPP', 'session_id': 'S-FC', 'message': 'test'}),
                content_type='application/json',
                HTTP_X_MDT_WEBHOOK_TOKEN='mdt-dev-omnichannel-webhook-secret',
            )
            self.assertEqual(res_fail_closed.status_code, 401)

    def test_drf_omnichannel_apis_and_multi_tenant_isolation(self):
        self.client.force_login(self.owner_estetika)

        cfg_res = self.client.get(reverse('portal:api_omnichannel_configs'))
        self.assertEqual(cfg_res.status_code, 200)
        cfg_data = cfg_res.json()
        self.assertEqual(len(cfg_data), 6)
        self.assertTrue(all(item['tenant_slug'] == self.tenant_estetika.slug for item in cfg_data))
        self.assertTrue(all('webhook_secret' not in item for item in cfg_data))

        sess_res = self.client.get(reverse('portal:api_omnichannel_sessions'))
        self.assertEqual(sess_res.status_code, 200)
        sess_data = sess_res.json()
        self.assertEqual(len(sess_data), 6)
        self.assertTrue(all(item['tenant_slug'] == self.tenant_estetika.slug for item in sess_data))

        # Cross-tenant DRF PATCH blocked (403)
        dental_session = OmnichannelChatSession.objects.filter(tenant=self.tenant_dental).first()
        cross_patch = self.client.patch(
            reverse('portal:api_omnichannel_session_detail', args=[dental_session.id]),
            data=json.dumps({'status': 'COMPLETED'}),
            content_type='application/json',
        )
        self.assertEqual(cross_patch.status_code, 403)

        # Cross-tenant HTML POST blocked (403)
        cross_html_post = self.client.post(reverse('portal:omnichannel_config_update'), {
            'tenant_slug': self.tenant_dental.slug,
            'channel': 'WHATSAPP',
            'is_enabled': 'on',
        })
        self.assertEqual(cross_html_post.status_code, 403)

        cross_sess_post = self.client.post(
            reverse('portal:omnichannel_session_update', args=[dental_session.id]),
            {'action': 'complete'},
        )
        self.assertEqual(cross_sess_post.status_code, 403)

        # Internal SPOC can filter across tenants
        self.client.force_login(self.spoc_user)
        spoc_res = self.client.get(reverse('portal:api_omnichannel_sessions'), {'tenant': self.tenant_dental.slug})
        self.assertEqual(spoc_res.status_code, 200)
        self.assertEqual(len(spoc_res.json()), 2)

    def test_xss_escaping_and_zero_emojis_in_omnichannel_ui(self):
        xss_payload = "<script>alert('xss')</script>"
        OmnichannelChatSession.objects.create(
            tenant=self.tenant_estetika,
            channel='WHATSAPP',
            external_session_id='WA-XSS-TEST',
            customer_name=xss_payload,
            customer_handle='@xss',
            status='ONGOING',
            needs_follow_up=True,
            follow_up_reason=xss_payload,
            last_message_preview=xss_payload,
            transcript_json=[
                {'role': 'CUSTOMER', 'sender': xss_payload, 'text': xss_payload, 'timestamp': '2026-11-19T10:00:00Z'}
            ],
            source='SIMULATION',
        )
        self.client.force_login(self.owner_estetika)
        res = self.client.get(reverse('portal:dashboard'))
        self.assertEqual(res.status_code, 200)
        html = res.content.decode('utf-8')
        self.assertNotIn(xss_payload, html)
        self.assertIn("&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;", html)
        self.assertIn('id="omnichannel-cs"', html)
        self._assert_no_emojis(html)

    def test_n8n_workflow_json_schema_and_no_hardcoded_secrets(self):
        json_path = Path(settings.BASE_DIR) / 'n8n' / 'omnichannel_ai_cs_webhook_n8n_mustdhiya.json'
        self.assertTrue(json_path.exists())
        raw_text = json_path.read_text(encoding='utf-8')
        workflow = json.loads(raw_text)

        nodes = workflow.get('nodes', [])
        self.assertEqual(len(nodes), 6)
        node_types = [n.get('type') for n in nodes]
        self.assertIn('n8n-nodes-base.webhook', node_types)
        self.assertIn('n8n-nodes-base.code', node_types)
        self.assertIn('n8n-nodes-base.if', node_types)
        self.assertIn('n8n-nodes-base.httpRequest', node_types)
        self.assertIn('n8n-nodes-base.respondToWebhook', node_types)

        for ch in ['WHATSAPP', 'TELEGRAM', 'INSTAGRAM', 'SHOPEE', 'TOKOPEDIA', 'TIKTOK']:
            self.assertIn(ch, raw_text)

        self.assertIn('$env.MDT_PORTAL_BASE_URL', raw_text)
        self.assertIn('$env.MDT_OMNICHANNEL_WEBHOOK_SECRET', raw_text)
        self.assertNotIn('mdt-dev-omnichannel-webhook-secret', raw_text)


class CSWAFunnelAndN8nFlowiseTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.owner_estetika = User.objects.get(username='dr_hendra')
        self.owner_dental = User.objects.get(username='drg_maya')
        self.spoc_user = User.objects.get(username='fitri_spoc')
        self.creative_user = User.objects.get(username='creative_lead')
        self.tenant_estetika = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.tenant_dental = Tenant.objects.get(slug='borneo-dental-multi-branch')

    def _assert_no_emojis(self, html_text: str):
        for ch in html_text:
            code = ord(ch)
            self.assertFalse(
                0x1F300 <= code <= 0x1FAFF or 0x2600 <= code <= 0x27BF,
                f"Found disallowed emoji/symbol {repr(ch)} (U+{code:04X})",
            )

    def _sign_body(self, secret: str, raw_bytes: bytes) -> str:
        import hashlib
        import hmac
        return hmac.new(secret.encode('utf-8'), raw_bytes, hashlib.sha256).hexdigest()

    def test_n8n_webhook_hmac_validation_progressive_funnel_and_metadata_merge(self):
        url = reverse('portal:api_cs_wa_n8n_sync')
        payload = {
            'phone_number': '0812-3456-7890',
            'display_name': 'Aulia Putri',
            'user_message': 'Halo kak, saya lulusan gap year mau tanya S1 Farmasi dan Gratispol.',
            'ai_reply': 'Halo Kak Aulia! S1 Farmasi tersedia dan bisa ikut program Gratispol.',
            'funnel_status': 'TERTARIK',
            'confidence_score': 0.94,
            'first_response_time_sec': 27,
            'source_channel': 'OUTREACH_SMK',
            'lead_metadata': {'segmen': 'gap_year', 'prodi': 'S1 Farmasi'},
            'n8n_execution_id': 'exec-101',
        }
        raw_body = json.dumps(payload).encode('utf-8')

        # 1. Missing signature -> 401
        res_no_sig = self.client.post(
            url,
            data=raw_body,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_estetika.slug,
        )
        self.assertEqual(res_no_sig.status_code, 401)

        # 2. Invalid HMAC signature -> 403
        res_bad_sig = self.client.post(
            url,
            data=raw_body,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_estetika.slug,
            HTTP_X_TENANT_API_KEY=self.tenant_estetika.api_key,
            HTTP_X_MDT_SIGNATURE='deadbeefinvalid',
        )
        self.assertEqual(res_bad_sig.status_code, 403)

        # 3. Valid HMAC signature -> 201 Created
        sig = self._sign_body(self.tenant_estetika.webhook_secret, raw_body)
        res_ok = self.client.post(
            url,
            data=raw_body,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_estetika.slug,
            HTTP_X_TENANT_API_KEY=self.tenant_estetika.api_key,
            HTTP_X_MDT_SIGNATURE=sig,
        )
        self.assertEqual(res_ok.status_code, 201)
        lead = WhatsAppLead.objects.get(tenant=self.tenant_estetika, phone_number='6281234567890')
        self.assertEqual(lead.funnel_status, 'TERTARIK')
        self.assertEqual(lead.handoff_status, 'AI_HANDLED')
        self.assertEqual(lead.first_response_time_sec, 27)
        self.assertEqual(lead.lead_metadata, {'segmen': 'gap_year', 'prodi': 'S1 Farmasi'})
        self.assertEqual(lead.message_logs.count(), 2)

        # 4. Second message: FRT should stay 27, metadata merges, funnel cannot downgrade
        payload2 = {
            'phone_number': '6281234567890',
            'user_message': 'Minta link daftar & rekening pembayaran ya kak',
            'ai_reply': 'Baik Kak, berikut link pendaftaran resmi.',
            'funnel_status': 'SANGAT_TERTARIK',
            'first_response_time_sec': 99,
            'lead_metadata': {'gratispol_eligible': True},
            'n8n_execution_id': 'exec-102',
        }
        raw_body2 = json.dumps(payload2).encode('utf-8')
        sig2 = self._sign_body(self.tenant_estetika.webhook_secret, raw_body2)
        res_ok2 = self.client.post(
            url,
            data=raw_body2,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_estetika.slug,
            HTTP_X_MDT_SIGNATURE=sig2,
        )
        self.assertEqual(res_ok2.status_code, 200)
        lead.refresh_from_db()
        self.assertEqual(lead.funnel_status, 'SANGAT_TERTARIK')
        self.assertEqual(lead.first_response_time_sec, 27)
        self.assertEqual(lead.lead_metadata['gratispol_eligible'], True)
        self.assertEqual(lead.lead_metadata['prodi'], 'S1 Farmasi')

    def test_low_confidence_auto_escalation_and_resolve_handoff(self):
        url = reverse('portal:api_cs_wa_n8n_sync')
        payload = {
            'phone_number': '6281999888777',
            'display_name': 'Rizky Pratama',
            'user_message': 'Apakah KTP Kaltim 3 tahun bisa keringanan khusus?',
            'ai_reply': 'Saya teruskan pertanyaan ini ke admin/SPOC kami ya Kak.',
            'confidence_score': 0.72,
            'first_response_time_sec': 45,
        }
        raw_body = json.dumps(payload).encode('utf-8')
        sig = self._sign_body(self.tenant_estetika.webhook_secret, raw_body)
        res = self.client.post(
            url,
            data=raw_body,
            content_type='application/json',
            HTTP_X_TENANT_SLUG=self.tenant_estetika.slug,
            HTTP_X_MDT_SIGNATURE=sig,
        )
        self.assertEqual(res.status_code, 201)
        lead = WhatsAppLead.objects.get(tenant=self.tenant_estetika, phone_number='6281999888777')
        self.assertEqual(lead.handoff_status, 'PERLU_DI_UP')

        # Resolve handoff
        self.client.force_login(self.owner_estetika)
        resolve_res = self.client.post(
            reverse('portal:api_cs_wa_resolve_handoff', args=[lead.id]),
            data=json.dumps({'human_reply': 'Sudah kami jelaskan syarat KTP Kaltim 3 tahun.'}),
            content_type='application/json',
        )
        self.assertEqual(resolve_res.status_code, 200)
        lead.refresh_from_db()
        self.assertEqual(lead.handoff_status, 'RESOLVED')
        self.assertTrue(lead.message_logs.filter(sender='HUMAN_AGENT').exists())

    def test_multi_tenant_http_403_isolation_on_verify_closing_and_dashboard(self):
        lead_estetika = WhatsAppLead.objects.filter(tenant=self.tenant_estetika).exclude(funnel_status='CLOSING').first()
        self.assertIsNotNone(lead_estetika)

        # Cross-tenant OWNER -> HTTP 403
        self.client.force_login(self.owner_dental)
        cross_res = self.client.post(reverse('portal:api_cs_wa_verify_closing', args=[lead_estetika.id]))
        self.assertEqual(cross_res.status_code, 403)

        # Cross-tenant dashboard URL -> HTTP 403
        cross_dash = self.client.get(reverse('portal:cs_wa_funnel'), {'tenant': self.tenant_estetika.slug})
        self.assertEqual(cross_dash.status_code, 403)

        # CREATIVE_LEAD (not SPOC_ADMIN or OWNER) -> HTTP 403 on verify-closing
        self.client.force_login(self.creative_user)
        creative_res = self.client.post(reverse('portal:api_cs_wa_verify_closing', args=[lead_estetika.id]))
        self.assertEqual(creative_res.status_code, 403)

        # Same-tenant OWNER -> HTTP 200 and updates CLOSING
        self.client.force_login(self.owner_estetika)
        ok_res = self.client.post(reverse('portal:api_cs_wa_verify_closing', args=[lead_estetika.id]))
        self.assertEqual(ok_res.status_code, 200)
        lead_estetika.refresh_from_db()
        self.assertEqual(lead_estetika.funnel_status, 'CLOSING')
        self.assertEqual(lead_estetika.verified_by, self.owner_estetika)
        self.assertIsNotNone(lead_estetika.verified_closing_at)

    def test_cs_wa_funnel_dashboard_and_report_exports_render_cleanly(self):
        self.client.force_login(self.owner_estetika)

        dash_res = self.client.get(reverse('portal:cs_wa_funnel'))
        self.assertEqual(dash_res.status_code, 200)
        dash_html = dash_res.content.decode('utf-8')
        self.assertIn('CS WA Lead Funnel', dash_html)
        self.assertIn('Perlu Di-Up', dash_html)
        self._assert_no_emojis(dash_html)

        print_res = self.client.get(reverse('portal:cs_wa_report_print'))
        self.assertEqual(print_res.status_code, 200)
        print_html = print_res.content.decode('utf-8')
        self.assertIn('Laporan Riset', print_html)
        self._assert_no_emojis(print_html)

        csv_res = self.client.get(reverse('portal:cs_wa_report_csv'))
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn('text/csv', csv_res['Content-Type'])
        csv_text = csv_res.content.decode('utf-8')
        self.assertIn('LAPORAN RISET & INOVASI CS WHATSAPP AI', csv_text)


class ContentToolkitAndAdSpyTests(TestCase):
    def setUp(self):
        ensure_seed_data()
        self.owner_estetika = User.objects.get(username='dr_hendra')
        self.owner_dental = User.objects.get(username='drg_maya')
        self.spoc_user = User.objects.get(username='fitri_spoc')
        self.creative_user = User.objects.get(username='creative_lead')
        self.tenant_estetika = Tenant.objects.get(slug='klinik-estetika-borneo')
        self.tenant_dental = Tenant.objects.get(slug='borneo-dental-multi-branch')

    def _assert_no_emojis(self, html_text: str):
        for ch in html_text:
            code = ord(ch)
            self.assertFalse(
                0x1F300 <= code <= 0x1FAFF or 0x2600 <= code <= 0x27BF,
                f"Found disallowed emoji/symbol {repr(ch)} (U+{code:04X})",
            )

    def test_subscribed_owner_can_view_published_toolkit_and_adspy_across_tabs_zero_emojis(self):
        self.client.force_login(self.owner_estetika)
        for tab in ('overview', 'explorer', 'trending', 'product', 'competitor', 'toolkit', 'collections'):
            res = self.client.get(reverse('portal:toolkit_dashboard'), {'tab': tab})
            self.assertEqual(res.status_code, 200)
            html = res.content.decode('utf-8')
            self.assertIn('ADSPY INTELLIGENCE', html)
            self._assert_no_emojis(html)

        print_res = self.client.get(reverse('portal:toolkit_report_print'))
        self.assertEqual(print_res.status_code, 200)
        self._assert_no_emojis(print_res.content.decode('utf-8'))

        csv_res = self.client.get(reverse('portal:toolkit_report_csv'))
        self.assertEqual(csv_res.status_code, 200)
        self.assertIn('THE ULTIMATE CONTENT TOOLKIT & ADSPY INTELLIGENCE REPORT', csv_res.content.decode('utf-8'))

    def test_owner_blocked_from_admin_analysis_actions_and_cross_tenant_403(self):
        self.client.force_login(self.owner_estetika)
        # Cross-tenant view -> 403
        self.assertEqual(
            self.client.get(reverse('portal:toolkit_dashboard'), {'tenant': self.tenant_dental.slug}).status_code,
            403,
        )
        # Admin-only analysis mutations -> 403 for OWNER
        self.assertEqual(
            self.client.post(reverse('portal:toolkit_profile_update'), {'action': 'auto_analyze'}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('portal:toolkit_ad_save'), {'ad_title': 'Test', 'advertiser_name': 'Adv'}).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('portal:toolkit_tracker_save'), {'action': 'recompute_verdicts'}).status_code,
            403,
        )

    def test_admin_can_run_auto_and_manual_analysis_and_publish_to_client(self):
        self.client.force_login(self.creative_user)

        # 1. Admin auto-analyze Ikigai & ICP
        res_auto_prof = self.client.post(
            f"{reverse('portal:toolkit_profile_update')}?tenant={self.tenant_dental.slug}",
            {'action': 'auto_analyze'},
        )
        self.assertEqual(res_auto_prof.status_code, 302)
        prof = ContentToolkitProfile.objects.get(tenant=self.tenant_dental)
        self.assertEqual(prof.analysis_mode, 'AUTO')
        self.assertTrue(bool(prof.niche_final))

        # 2. Admin adds ad & runs auto AI analyzer
        res_ad = self.client.post(
            f"{reverse('portal:toolkit_ad_save')}?tenant={self.tenant_dental.slug}",
            {
                'action': 'auto_analyze',
                'ad_title': 'Aligner Transparan Cicilan 0%',
                'advertiser_name': 'OrthoBright ID',
                'platform': 'META',
                'ad_format': 'VIDEO',
                'niche': 'Dental',
                'active_days': '21',
                'creative_variations': '5',
                'cta_count': '2',
                'is_trending': 'on',
                'is_published_to_client': 'on',
            },
        )
        self.assertEqual(res_ad.status_code, 302)
        ad = AdSpyItem.objects.get(tenant=self.tenant_dental, ad_title='Aligner Transparan Cicilan 0%')
        self.assertEqual(ad.analysis_source, 'AUTO_AI')
        self.assertGreater(ad.product_opportunity_score, 0)
        self.assertTrue(bool(ad.ai_hook))

        # 3. Admin adds Performance Tracker & auto-computes Verdict
        res_tr = self.client.post(
            f"{reverse('portal:toolkit_tracker_save')}?tenant={self.tenant_dental.slug}",
            {
                'topic': 'Edukasi Clear Aligner 30 Detik',
                'funnel_layer': 'AUTHORITY',
                'views': '10000',
                'saves': '700',
                'is_published_to_client': 'on',
            },
        )
        self.assertEqual(res_tr.status_code, 302)
        plan = ToolkitContentPlan.objects.get(tenant=self.tenant_dental, topic='Edukasi Clear Aligner 30 Detik')
        self.assertEqual(plan.save_rate_pct, 7.0)

        # 4. Subscribed Owner sees published ad and can generate similar ad & toggle collection
        self.client.force_login(self.owner_dental)
        dash_html = self.client.get(reverse('portal:toolkit_dashboard'), {'tab': 'explorer'}).content.decode('utf-8')
        self.assertIn('Aligner Transparan Cicilan 0%', dash_html)

        sim_res = self.client.post(
            reverse('portal:api_toolkit_ad_analyze', args=[ad.id]),
            data=json.dumps({'mode': 'similar'}),
            content_type='application/json',
        )
        self.assertEqual(sim_res.status_code, 200)
        self.assertIn('KONSEP ORIGINAL', sim_res.json()['ai_similar_ad_concept'])

        col_res = self.client.post(reverse('portal:api_toolkit_ad_toggle_collection', args=[ad.id]))
        self.assertEqual(col_res.status_code, 200)
        ad.refresh_from_db()
        self.assertTrue(ad.is_saved_collection)

    def test_gemini_multi_key_failover_automatically_uses_backup_key(self):
        import io
        import os
        import urllib.error
        from unittest.mock import patch
        from .services.ai_gateway import generate_gemini_json, get_gemini_api_keys

        class _FakeResp:
            def __init__(self, body_bytes):
                self._body = body_bytes

            def read(self):
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        calls = []

        def _mock_urlopen(req, timeout=12.0):
            key = req.headers.get('X-goog-api-key') or req.headers.get('x-goog-api-key')
            calls.append(key)
            if key == 'key-1':
                raise urllib.error.HTTPError(req.full_url, 429, 'Quota exceeded', {}, io.BytesIO(b''))
            if key == 'key-2':
                raise urllib.error.URLError('Temporary network error')
            payload = {
                'candidates': [
                    {'content': {'parts': [{'text': '{"niche_final": "Klinik Estetika Modern"}'}]}}
                ]
            }
            return _FakeResp(json.dumps(payload).encode('utf-8'))

        with patch.dict(os.environ, {'GEMINI_API_KEYS': 'key-1, key-2, key-3', 'GEMINI_API_KEY': 'key-2'}):
            self.assertEqual(get_gemini_api_keys(), ['key-1', 'key-2', 'key-3'])
            with patch('urllib.request.urlopen', side_effect=_mock_urlopen):
                result = generate_gemini_json('Test failover')

        self.assertEqual(calls, ['key-1', 'key-2', 'key-3'])
        self.assertEqual(result, {'niche_final': 'Klinik Estetika Modern'})


class PortalThemeConsistencyTests(TestCase):
    """Verify Warm Alabaster Glassmorphism shell, print consistency, and zero emojis across portal pages."""

    def setUp(self):
        ensure_seed_data()
        self.spoc_user = User.objects.get(username='fitri_spoc')
        self.owner_estetika = User.objects.get(username='dr_hendra')
        self.tenant_estetika = Tenant.objects.get(slug='klinik-estetika-borneo')

    def _assert_no_emojis(self, html_text: str):
        for ch in html_text:
            code = ord(ch)
            self.assertFalse(
                0x1F300 <= code <= 0x1FAFF
                or 0x2600 <= code <= 0x27BF
                or 0xFE00 <= code <= 0xFE0F
                or code == 0x200D,
                f"Found disallowed emoji/symbol character {repr(ch)} (U+{code:04X})",
            )

    def test_all_dashboards_share_warm_alabaster_shell_and_zero_divergent_classes(self):
        dashboard_urls = [
            reverse('portal:dashboard'),
            reverse('portal:toolkit_dashboard'),
            reverse('portal:socify_dashboard'),
            reverse('portal:cs_wa_funnel'),
        ]
        sub_dashboard_urls = dashboard_urls[1:]

        required_shell_tokens = [
            'data-theme="mdtglass"',
            'drawer lg:drawer-open',
            'id="dashboard-drawer"',
            'glass-navbar',
            'rounded-2xl',
            'glass-surface',
            'glass-elevated',
            'glass-recessed',
            'champagne-ribbon',
            'btn-charcoal-luxury',
            'data-lucide=',
            'mdt_logo_icon.png',
            'Must Dhiya',
            'id="sidebarMenu"',
            reverse('portal:logout'),
            'PT Mustdhiya Teknologi Indonesia',
        ]
        disallowed_tokens = [
            'id="portal-drawer"',
            'for="portal-drawer"',
            'bg-[#FAF8F5]',
            'hero-showcase-dark',
            'div-bento-card',
            'sm:grid-cols-24',
        ]

        for user in (self.spoc_user, self.owner_estetika):
            self.client.force_login(user)
            for url in dashboard_urls:
                res = self.client.get(url)
                self.assertEqual(res.status_code, 200, f"Expected HTTP 200 for {user.username} on {url}")
                html = res.content.decode('utf-8')
                self._assert_no_emojis(html)
                for token in required_shell_tokens:
                    self.assertIn(token, html, f"Missing token {token!r} for {user.username} on {url}")

            for url in sub_dashboard_urls:
                res = self.client.get(url)
                html = res.content.decode('utf-8')
                self.assertIn('bg-white/60', html, f"Missing sidebar bg-white/60 on {url}")
                self.assertIn('backdrop-blur-xl', html, f"Missing sidebar backdrop-blur-xl on {url}")
                for bad in disallowed_tokens:
                    self.assertNotIn(bad, html, f"Found disallowed token {bad!r} on {url}")

    def test_sub_dashboard_interactive_anchors_and_tenant_switcher_preserved(self):
        self.client.force_login(self.spoc_user)

        # Toolkit anchors & admin modals + tenant switcher
        tk_html = self.client.get(reverse('portal:toolkit_dashboard')).content.decode('utf-8')
        for anchor in (
            'id="tenantSelect"',
            'id="adAnalyzerModal"',
            'id="adminAddAdModal"',
            'id="adminManualProfileModal"',
            'id="adminAddTrackerModal"',
            reverse('portal:toolkit_report_print'),
            reverse('portal:toolkit_report_csv'),
            reverse('portal:cs_wa_funnel'),
            reverse('portal:socify_dashboard'),
        ):
            self.assertIn(anchor, tk_html)

        # Socify anchors & modal + tenant switcher
        soc_html = self.client.get(reverse('portal:socify_dashboard')).content.decode('utf-8')
        for anchor in (
            'id="tenantSelect"',
            'id="socify-attribution"',
            'id="socify-timeseries"',
            'id="socify-extractor"',
            'id="socify-kanban"',
            'id="socify-strategist"',
            'id="newContentModal"',
            reverse('portal:socify_report_print'),
            reverse('portal:socify_report_csv'),
            reverse('portal:toolkit_dashboard'),
            reverse('portal:cs_wa_funnel'),
        ):
            self.assertIn(anchor, soc_html)

        # CS WA Funnel anchors & modal + tenant switcher + cross-links
        cs_html = self.client.get(reverse('portal:cs_wa_funnel')).content.decode('utf-8')
        for anchor in (
            'id="tenantSelect"',
            'id="leadChatModal"',
            'data-owner-sidebar="v2"',
            reverse('portal:cs_wa_report_print'),
            reverse('portal:cs_wa_report_csv'),
            reverse('portal:socify_dashboard'),
            reverse('portal:feed_studio'),
        ):
            self.assertIn(anchor, cs_html)

    def test_all_print_reports_share_warm_alabaster_theme_and_print_rules(self):
        print_urls = [
            reverse('portal:toolkit_report_print'),
            reverse('portal:socify_report_print'),
            reverse('portal:cs_wa_report_print'),
        ]
        required_print_tokens = [
            'data-theme="mdtglass"',
            'glass-navbar',
            'champagne-ribbon',
            'glass-elevated',
            'glass-recessed',
            'btn-charcoal-luxury',
            'mdt_logo_icon.png',
            'data-lucide=',
            '@page',
            '@media print',
            'backdrop-filter: none',
            'window.print()',
            'PT Mustdhiya Teknologi Indonesia',
        ]

        for user in (self.spoc_user, self.owner_estetika):
            self.client.force_login(user)
            for url in print_urls:
                res = self.client.get(url)
                self.assertEqual(res.status_code, 200, f"Expected HTTP 200 for {user.username} on {url}")
                html = res.content.decode('utf-8')
                self._assert_no_emojis(html)
                for token in required_print_tokens:
                    self.assertIn(token, html, f"Missing print token {token!r} on {url}")
                self.assertNotIn('text-blue-', html, f"Found off-palette text-blue- class on {url}")




