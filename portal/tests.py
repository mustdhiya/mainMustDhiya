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


