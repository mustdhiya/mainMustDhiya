"""
Unit tests untuk:
- TASK 2: Auto-Generator Workflow n8n JSON per Tenant (`n8n_workflow_builder.py`),
  Download JSON endpoint, Auto-Deploy n8n API endpoint, peringatan UI saat config belum lengkap,
  serta isolasi RBAC HTTP 403 antar-tenant.
- TASK 3: Management Command `setup_wa_tenant <tenant_slug>` (auto-register sesi WAHA &
  Production Webhook n8n pada event `message`, plus output link QR Linked Device).
"""

import io
import json
import os
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from portal.models import (
    SubscriptionPackage,
    Tenant,
    UsageQuota,
    UserProfile,
    WhatsAppChannelConfig,
)
from portal.seed_data_packages import seed_subscription_packages
from portal.services.n8n_workflow_builder import (
    build_tenant_n8n_workflow,
    validate_wa_channel_config_for_n8n,
)


def _create_tenant_bundle(slug: str, company_name: str, owner_username: str):
    packages = seed_subscription_packages()
    pkg = packages['PILOT']
    tenant, _ = Tenant.objects.get_or_create(
        slug=slug,
        defaults={
            'company_name': company_name,
            'package': pkg,
            'spoc_name': 'SPOC MDT',
            'api_key': f'apikey-{slug}-123456',
            'webhook_secret': f'secret-{slug}-abcdef',
        },
    )
    UsageQuota.objects.get_or_create(
        tenant=tenant,
        is_current=True,
        defaults={'period_month': 'Desember 2026'},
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


class N8nWorkflowBuilderUnitTests(TestCase):
    def setUp(self):
        self.tenant, self.owner = _create_tenant_bundle(
            slug='stiksam-test',
            company_name='STIKSAM Samarinda',
            owner_username='owner_stiksam_test',
        )
        self.other_tenant, self.other_owner = _create_tenant_bundle(
            slug='klinik-lain-test',
            company_name='Klinik Lain Test',
            owner_username='owner_klinik_lain',
        )
        self.spoc, _ = User.objects.get_or_create(
            username='spoc_n8n_test',
            defaults={'email': 'spoc_n8n@mdt.id', 'is_staff': True},
        )
        UserProfile.objects.update_or_create(
            user=self.spoc,
            defaults={'role': 'SPOC_ADMIN', 'tenant': None},
        )
        self.wa_cfg = WhatsAppChannelConfig.objects.create(
            tenant=self.tenant,
            whatsapp_number='081549511628',
            wa_gateway_provider='WAHA',
            wa_session_name='stiksam-wa',
            flowise_api_url='https://flowise.mustdhiya.com',
            flowise_chatflow_id='cf-stiksam-pmb-2026',
            is_ai_active=True,
            handoff_notify_number='085651245677',
        )

    def test_builder_generates_valid_6_node_workflow_with_tenant_injection(self):
        wf = build_tenant_n8n_workflow(self.tenant, self.wa_cfg)

        self.assertIn('stiksam-test', wf['name'])
        self.assertEqual(len(wf['nodes']), 6)

        nodes_by_type = {n['name']: n for n in wf['nodes']}

        # Node 1: Webhook
        n1 = nodes_by_type['1. Webhook WA Masuk']
        self.assertEqual(n1['type'], 'n8n-nodes-base.webhook')
        self.assertEqual(n1['parameters']['httpMethod'], 'POST')
        self.assertEqual(n1['parameters']['path'], 'wa-stiksam-test')

        # Node 2: IF Anti-Loop & Grup
        n2 = nodes_by_type['2. Filter Anti-Loop & Grup']
        self.assertEqual(n2['type'], 'n8n-nodes-base.if')
        conds = n2['parameters']['conditions']['conditions']
        self.assertEqual(len(conds), 3)
        self.assertIn('fromMe', conds[0]['leftValue'])
        self.assertEqual(conds[0]['rightValue'], False)
        self.assertEqual(conds[1]['rightValue'], '@g.us')
        self.assertEqual(conds[2]['operator']['operation'], 'notEmpty')

        # Node 3: Flowise RAG
        n3 = nodes_by_type['3. Flowise RAG AI Prediction']
        self.assertEqual(
            n3['parameters']['url'],
            'https://flowise.mustdhiya.com/api/v1/prediction/cf-stiksam-pmb-2026',
        )
        self.assertIn('overrideConfig', n3['parameters']['jsonBody'])
        self.assertIn('sessionId', n3['parameters']['jsonBody'])

        # Node 4: Code Node (FRT + Funnel + Handoff + HMAC-SHA256)
        n4 = nodes_by_type['4. Klasifikasi Funnel & Sign HMAC-SHA256']
        js_code = n4['parameters']['jsCode']
        self.assertIn('first_response_time_sec', js_code)
        self.assertIn('SANGAT_TERTARIK', js_code)
        self.assertIn('trigger_handoff', js_code)
        self.assertIn('hmacSha256Hex', js_code)
        self.assertIn(self.tenant.webhook_secret, js_code)

        # Node 5: Balas WA via WAHA
        n5 = nodes_by_type['5. Balas WA via WAHA']
        self.assertEqual(n5['parameters']['url'], 'https://wa.mustdhiya.com/api/sendText')
        self.assertIn('stiksam-wa', n5['parameters']['jsonBody'])

        # Node 6: Sync ke Django Portal
        n6 = nodes_by_type['6. Sync ke Django Portal']
        self.assertEqual(
            n6['parameters']['url'],
            'https://portal.mustdhiya.com/api/v1/cs-wa/webhooks/n8n-sync/',
        )
        headers = {
            h['name']: h['value']
            for h in n6['parameters']['headerParameters']['parameters']
        }
        self.assertEqual(headers['X-Tenant-Slug'], 'stiksam-test')
        self.assertEqual(headers['X-Tenant-API-Key'], self.tenant.api_key)
        self.assertIn('signature', headers['X-MDT-Signature'])

        # Connections chain all 6 nodes
        self.assertIn('1. Webhook WA Masuk', wf['connections'])
        self.assertIn('5. Balas WA via WAHA', wf['connections'])

    def test_builder_supports_evolution_api_provider(self):
        self.wa_cfg.wa_gateway_provider = 'EVOLUTION_API'
        self.wa_cfg.save()
        wf = build_tenant_n8n_workflow(self.tenant, self.wa_cfg)
        node5 = wf['nodes'][4]
        self.assertEqual(node5['name'], '5. Balas WA via Evolution API')
        self.assertIn('/message/sendText/stiksam-wa', node5['parameters']['url'])

    def test_validation_warns_when_chatflow_or_number_missing(self):
        self.wa_cfg.flowise_chatflow_id = ''
        self.wa_cfg.save()
        is_ready, missing, msg = validate_wa_channel_config_for_n8n(self.tenant, self.wa_cfg)
        self.assertFalse(is_ready)
        self.assertEqual(missing, ['flowise_chatflow_id'])
        self.assertIn('Flowise Chatflow ID', msg)

    def test_download_endpoint_returns_valid_json_for_owner_and_spoc(self):
        for user in (self.owner, self.spoc):
            self.client.force_login(user)
            resp = self.client.get(f'/dashboard/cs-wa-funnel/n8n-workflow/download/?tenant={self.tenant.slug}')
            self.assertEqual(resp.status_code, 200)
            self.assertIn('attachment; filename="n8n_wa_cs_stiksam-test.json"', resp['Content-Disposition'])
            data = json.loads(resp.content.decode('utf-8'))
            self.assertEqual(data['nodes'][0]['parameters']['path'], 'wa-stiksam-test')
            self.assertIn('cf-stiksam-pmb-2026', data['nodes'][2]['parameters']['url'])

    def test_download_redirects_with_warning_when_config_incomplete(self):
        self.wa_cfg.whatsapp_number = ''
        self.wa_cfg.save()
        self.client.force_login(self.owner)
        resp = self.client.get(f'/dashboard/cs-wa-funnel/n8n-workflow/download/?tenant={self.tenant.slug}')
        self.assertEqual(resp.status_code, 302)
        # Dashboard menampilkan peringatan rapi
        dash = self.client.get(f'/dashboard/cs-wa-funnel/?tenant={self.tenant.slug}')
        self.assertEqual(dash.status_code, 200)
        self.assertIn(b'Download Workflow n8n (.json)', dash.content)
        self.assertIn(b'Nomor WA CS', dash.content)

    def test_rbac_blocks_cross_tenant_owner_with_403(self):
        self.client.force_login(self.other_owner)
        resp_dl = self.client.get(f'/dashboard/cs-wa-funnel/n8n-workflow/download/?tenant={self.tenant.slug}')
        self.assertEqual(resp_dl.status_code, 403)

        resp_deploy = self.client.post(f'/dashboard/cs-wa-funnel/n8n-workflow/deploy/?tenant={self.tenant.slug}')
        self.assertEqual(resp_deploy.status_code, 403)

    @patch.dict(os.environ, {'N8N_API_URL': 'https://n8n.mustdhiya.com', 'N8N_API_KEY': 'test-n8n-key'})
    @patch('portal.services.n8n_workflow_builder.urllib.request.urlopen')
    def test_auto_deploy_to_n8n_api_posts_workflow(self, mock_urlopen):
        fake_resp = MagicMock()
        fake_resp.status = 200
        fake_resp.read.return_value = json.dumps({'id': 'wf-999', 'name': 'MDT CS WA AI'}).encode('utf-8')
        fake_resp.__enter__.return_value = fake_resp
        mock_urlopen.return_value = fake_resp

        self.client.force_login(self.spoc)
        # Button muncul di UI ketika env aktif
        dash = self.client.get(f'/dashboard/cs-wa-funnel/?tenant={self.tenant.slug}')
        self.assertIn(b'Deploy Otomatis ke n8n', dash.content)

        resp = self.client.post(f'/dashboard/cs-wa-funnel/n8n-workflow/deploy/?tenant={self.tenant.slug}')
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(mock_urlopen.called)
        req_sent = mock_urlopen.call_args[0][0]
        self.assertEqual(req_sent.full_url, 'https://n8n.mustdhiya.com/api/v1/workflows')
        self.assertEqual(req_sent.get_header('X-n8n-api-key'), 'test-n8n-key')


class SetupWaTenantCommandTests(TestCase):
    def setUp(self):
        self.tenant, _ = _create_tenant_bundle(
            slug='stiksam-wa-cmd',
            company_name='STIKSAM Command Test',
            owner_username='owner_cmd_test',
        )
        WhatsAppChannelConfig.objects.create(
            tenant=self.tenant,
            whatsapp_number='081549511628',
            wa_gateway_provider='WAHA',
            wa_session_name='stiksam-session',
            flowise_chatflow_id='cf-stiksam',
        )

    @patch('portal.management.commands.setup_wa_tenant.urllib.request.urlopen')
    def test_setup_wa_tenant_calls_waha_and_registers_n8n_webhook(self, mock_urlopen):
        fake_resp = MagicMock()
        fake_resp.status = 201
        fake_resp.read.return_value = json.dumps({'name': 'stiksam-session', 'status': 'SCAN_QR_CODE'}).encode('utf-8')
        fake_resp.__enter__.return_value = fake_resp
        mock_urlopen.return_value = fake_resp

        out = io.StringIO()
        call_command(
            'setup_wa_tenant',
            'stiksam-wa-cmd',
            waha_url='https://wa.mustdhiya.com',
            waha_api_key='waha-secret-123',
            n8n_base_url='https://n8n.mustdhiya.com',
            stdout=out,
        )

        self.assertTrue(mock_urlopen.called)
        req_sent = mock_urlopen.call_args[0][0]
        self.assertEqual(req_sent.full_url, 'https://wa.mustdhiya.com/api/sessions/start')
        self.assertEqual(req_sent.get_header('X-api-key'), 'waha-secret-123')

        sent_payload = json.loads(req_sent.data.decode('utf-8'))
        self.assertEqual(sent_payload['name'], 'stiksam-session')
        self.assertEqual(
            sent_payload['config']['webhooks'],
            [{'url': 'https://n8n.mustdhiya.com/webhook/wa-stiksam-wa-cmd', 'events': ['message']}],
        )

        output_text = out.getvalue()
        self.assertIn('https://wa.mustdhiya.com/api/stiksam-session/auth/qr?format=image', output_text)
        self.assertIn('6281549511628', output_text)
        self.assertIn('Linked Devices', output_text)

    def test_setup_wa_tenant_unknown_slug_raises_command_error(self):
        with self.assertRaises(CommandError):
            call_command('setup_wa_tenant', 'slug-tidak-ada', dry_run=True)


class WahaDirectEngineAndBotControlTests(TestCase):
    def setUp(self):
        self.tenant, self.owner = _create_tenant_bundle(
            slug='stiksam-direct',
            company_name='STIKSAM Direct Test',
            owner_username='owner_direct_test',
        )
        self.other_tenant, self.other_owner = _create_tenant_bundle(
            slug='klinik-other-direct',
            company_name='Klinik Other Direct',
            owner_username='owner_other_direct',
        )
        self.wa_cfg = WhatsAppChannelConfig.objects.create(
            tenant=self.tenant,
            whatsapp_number='081254888102',
            wa_gateway_provider='WAHA',
            wa_session_name='stiksam',
            flowise_api_url='https://flowise.mustdhiya.com',
            flowise_chatflow_id='eca4525d-01bf-4f4b-8c64-0dff41662085',
            is_ai_active=True,
        )

    @patch('portal.services.waha_direct_engine.send_waha_text')
    @patch('portal.services.waha_direct_engine.call_flowise_prediction')
    def test_direct_webhook_replies_and_auto_pauses_when_user_confirms_admin(self, mock_flowise, mock_send):
        from portal.models import WhatsAppLead, WhatsAppMessageLog

        # Turn 1: User asks UKT -> Flowise offers to connect to Admin PMB
        mock_flowise.return_value = {
            'text': 'Untuk rincian biaya UKT, apakah Kakak ingin saya arahkan untuk terhubung dengan Admin PMB sekarang?'
        }
        mock_send.return_value = {'id': 'msg-1'}

        resp1 = self.client.post(
            f'/api/v1/cs-wa/waha-direct/{self.tenant.slug}/',
            data=json.dumps({
                'event': 'message',
                'payload': {
                    'from': '279748450234374@lid',
                    'fromMe': False,
                    'body': 'Berapa biaya UKT D3 Farmasi?',
                    '_data': {'notifyName': 'Minaa'},
                },
            }),
            content_type='application/json',
        )
        self.assertEqual(resp1.status_code, 200)
        d1 = resp1.json()
        self.assertEqual(d1['action'], 'replied_direct')
        self.assertTrue(d1['offered_handoff'])

        lead = WhatsAppLead.objects.get(tenant=self.tenant, phone_number='279748450234374')
        self.assertEqual(lead.display_name, 'Minaa')
        self.assertEqual(lead.handoff_status, 'PERLU_DI_UP')
        self.assertFalse(lead.is_ai_paused)

        # Turn 2: User confirms "ok" -> auto-flagged admin_chat_confirmed & bot paused!
        mock_flowise.reset_mock()
        mock_send.reset_mock()
        resp2 = self.client.post(
            f'/api/v1/cs-wa/waha-direct/{self.tenant.slug}/',
            data=json.dumps({
                'event': 'message',
                'payload': {
                    'from': '279748450234374@lid',
                    'fromMe': False,
                    'body': 'ok',
                },
            }),
            content_type='application/json',
        )
        self.assertEqual(resp2.status_code, 200)
        d2 = resp2.json()
        self.assertEqual(d2['action'], 'admin_confirmed_bot_paused')
        self.assertTrue(d2['admin_chat_confirmed'])
        self.assertTrue(d2['is_ai_paused'])
        self.assertFalse(mock_flowise.called)  # Flowise tidak dipanggil lagi

        lead.refresh_from_db()
        self.assertTrue(lead.admin_chat_confirmed)
        self.assertTrue(lead.is_ai_paused)

        # Turn 3: Follow-up message while paused -> logged, bot stays completely silent
        mock_send.reset_mock()
        resp3 = self.client.post(
            f'/api/v1/cs-wa/waha-direct/{self.tenant.slug}/',
            data=json.dumps({
                'event': 'message',
                'payload': {
                    'from': '279748450234374@lid',
                    'fromMe': False,
                    'body': 'Halo admin saya tunggu ya',
                },
            }),
            content_type='application/json',
        )
        self.assertEqual(resp3.json()['action'], 'paused_per_session')
        self.assertFalse(mock_send.called)
        self.assertTrue(WhatsAppMessageLog.objects.filter(lead=lead, message_text='Halo admin saya tunggu ya').exists())

    def test_global_stop_start_and_per_session_toggle_with_rbac_403(self):
        from portal.models import WhatsAppLead

        lead = WhatsAppLead.objects.create(
            tenant=self.tenant,
            phone_number='628111222333',
            display_name='Budi',
            admin_chat_confirmed=True,
            is_ai_paused=False,
        )

        # Filter tabs work
        self.client.force_login(self.owner)
        resp_tab = self.client.get(f'/dashboard/cs-wa-funnel/?tenant={self.tenant.slug}&status=ADMIN_CONFIRMED')
        self.assertEqual(resp_tab.status_code, 200)
        self.assertIn(b'Minta Admin Asli', resp_tab.content)
        self.assertIn(b'Hentikan Semua Bot', resp_tab.content)

        # Per-session toggle by own owner
        r_toggle = self.client.post(f'/api/v1/cs-wa/leads/{lead.id}/toggle-ai/', data='{}', content_type='application/json')
        self.assertEqual(r_toggle.status_code, 200)
        lead.refresh_from_db()
        self.assertTrue(lead.is_ai_paused)

        # Global stop_all & start_all
        r_stop = self.client.post(f'/dashboard/cs-wa-funnel/bot-control/global/?tenant={self.tenant.slug}', {'action': 'stop_all'})
        self.assertEqual(r_stop.status_code, 302)
        self.wa_cfg.refresh_from_db()
        self.assertFalse(self.wa_cfg.is_ai_active)

        r_start = self.client.post(f'/dashboard/cs-wa-funnel/bot-control/global/?tenant={self.tenant.slug}', {'action': 'start_all'})
        self.assertEqual(r_start.status_code, 302)
        self.wa_cfg.refresh_from_db()
        lead.refresh_from_db()
        self.assertTrue(self.wa_cfg.is_ai_active)
        self.assertFalse(lead.is_ai_paused)

        # Cross-tenant owner gets 403
        self.client.force_login(self.other_owner)
        r_403 = self.client.post(f'/api/v1/cs-wa/leads/{lead.id}/toggle-ai/', data='{}', content_type='application/json')
        self.assertEqual(r_403.status_code, 403)

