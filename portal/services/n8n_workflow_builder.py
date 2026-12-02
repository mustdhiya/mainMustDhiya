"""
Auto-Generator Workflow n8n JSON per Tenant + Optional Auto-Deploy via n8n REST API.

Menghasilkan file n8n Workflow JSON valid (6 node) yang sudah terisi otomatis dengan:
- Webhook unik `/webhook/wa-<tenant.slug>` (POST)
- Filter Anti-Loop (`fromMe == false`) & Abaikan Grup (`@g.us`)
- HTTP Request ke Flowise RAG (`/api/v1/prediction/<flowise_chatflow_id>`)
- Code Node: hitung `first_response_time_sec`, klasifikasi funnel (`MENJAWAB` / `TERTARIK` /
  `SANGAT_TERTARIK`), deteksi `trigger_handoff`, dan sign `X-MDT-Signature` (HMAC-SHA256)
- HTTP Request balas WhatsApp via WAHA atau Evolution API (`<wa_session_name>`)
- HTTP Request sinkronisasi ke Django Portal (`/api/v1/cs-wa/webhooks/n8n-sync/`)
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any


DEFAULT_PORTAL_BASE_URL = 'https://portal.mustdhiya.com'
DEFAULT_WAHA_BASE_URL = 'https://wa.mustdhiya.com'
DEFAULT_FLOWISE_API_URL = 'https://flowise.mustdhiya.com'


class N8nDeployError(Exception):
    """Error saat melakukan push workflow ke n8n REST API."""


def validate_wa_channel_config_for_n8n(tenant, wa_cfg) -> tuple[bool, list[str], str]:
    """
    Memvalidasi kelengkapan konfigurasi WA & Flowise sebelum generate/download workflow n8n.
    Mengembalikan tuple: (is_ready, missing_fields, warning_message).
    """
    missing: list[str] = []
    if wa_cfg is None:
        missing = ['whatsapp_number', 'flowise_chatflow_id']
    else:
        if not (wa_cfg.whatsapp_number or '').strip():
            missing.append('whatsapp_number')
        if not (wa_cfg.flowise_chatflow_id or '').strip():
            missing.append('flowise_chatflow_id')

    if not missing:
        return True, [], ''

    labels = {
        'whatsapp_number': 'Nomor WA CS',
        'flowise_chatflow_id': 'Flowise Chatflow ID',
    }
    readable = ' dan '.join(labels[m] for m in missing)
    warning = (
        f'Lengkapi {readable} pada form Konfigurasi Gateway WA & AI CS terlebih dahulu '
        f'sebelum mengunduh atau men-deploy workflow n8n untuk {tenant.company_name}.'
    )
    return False, missing, warning


def is_n8n_api_configured() -> bool:
    """True jika N8N_API_URL dan N8N_API_KEY keduanya terisi di environment."""
    return bool(
        (os.environ.get('N8N_API_URL') or '').strip()
        and (os.environ.get('N8N_API_KEY') or '').strip()
    )


def _build_node4_code_js(tenant_webhook_secret: str) -> str:
    """
    Menyusun kode JavaScript untuk Node 4 (Code Node) di n8n:
    - Hitung `first_response_time_sec`
    - Klasifikasi `funnel_status` & deteksi `trigger_handoff`
    - Sign `X-MDT-Signature` dengan `crypto.createHmac('sha256', secret)`
    """
    secret_literal = json.dumps(tenant_webhook_secret)
    return f"""const crypto = require('crypto');

const webhookItem = $('1. Webhook WA Masuk').first().json || {{}};
const body = webhookItem.body || webhookItem;
const flowise = $input.first().json || {{}};

// Normalisasi payload dari WAHA maupun Evolution API
const wahaPayload = body.payload || {{}};
const evoData = body.data || {{}};
const evoKey = evoData.key || {{}};

const rawChatId = String(
  wahaPayload.from ||
  evoKey.remoteJid ||
  body.from ||
  body.phone_number ||
  ''
);
const phoneNumber = rawChatId
  .replace(/@c\\.us$/i, '')
  .replace(/@s\\.whatsapp\\.net$/i, '')
  .replace(/[^0-9]/g, '');

const displayName = String(
  wahaPayload._data?.notifyName ||
  wahaPayload.notifyName ||
  evoData.pushName ||
  body.display_name ||
  phoneNumber ||
  'Prospek WA'
);

const userMessage = String(
  wahaPayload.body ||
  evoData.message?.conversation ||
  evoData.message?.extendedTextMessage?.text ||
  body.user_message ||
  body.text ||
  ''
).trim();

const aiReply = String(
  flowise.text ||
  flowise.answer ||
  flowise.response ||
  'Terima kasih telah menghubungi kami. Pesan Anda sedang diteruskan ke tim Admin.'
).trim();

// 1. Hitung first_response_time_sec (selisih waktu terima webhook vs selesai Flowise)
const receivedMs = Number(
  webhookItem._receivedAtMs ||
  (wahaPayload.timestamp ? Number(wahaPayload.timestamp) * 1000 : 0) ||
  (typeof $execution !== 'undefined' && $execution.startedAt ? Date.parse($execution.startedAt) : 0) ||
  Date.now()
);
const elapsedSec = Math.max(1, Math.round((Date.now() - receivedMs) / 1000));
const firstResponseTimeSec = Number.isFinite(elapsedSec) && elapsedSec < 3600 ? elapsedSec : 5;

// 2. Klasifikasi funnel_status berbasis kata kunci
const msgLower = userMessage.toLowerCase();
const replyLower = aiReply.toLowerCase();

const sangatTertarikKeywords = [
  'daftar sekarang', 'cara daftar', 'link daftar', 'transfer', 'rekening',
  'bayar', 'biaya pendaftaran', 'jadwal ujian', 'pmb.stiksam', 'mau daftar',
  'langsung daftar', 'booking', 'deal', 'invoice'
];
const tertarikKeywords = [
  'biaya', 'harga', 'ukt', 'dpp', 'gratispol', 'beasiswa', 'syarat',
  'prodi', 'jurusan', 'farmasi', 'gizi', 'apoteker', 'jadwal', 'paket',
  'brosur', 'akreditasi', 'rpl', 'kelas karyawan'
];

let funnelStatus = 'MENJAWAB';
if (sangatTertarikKeywords.some((kw) => msgLower.includes(kw))) {{
  funnelStatus = 'SANGAT_TERTARIK';
}} else if (tertarikKeywords.some((kw) => msgLower.includes(kw))) {{
  funnelStatus = 'TERTARIK';
}}

// 3. Deteksi trigger_handoff jika balasan AI mengalihkan ke Admin PMB / Human Handoff
const handoffPhrases = [
  'admin pmb', 'hubungi admin', 'diteruskan ke admin', 'eskalasi',
  'human handoff', 'perlu_di_up', 'tim admin kami', 'konfirmasi langsung ke admin'
];
const triggerHandoff = handoffPhrases.some((phrase) => replyLower.includes(phrase));

const confidenceScore = typeof flowise.confidence_score === 'number'
  ? flowise.confidence_score
  : (triggerHandoff ? 0.65 : 0.92);

const payloadObj = {{
  phone_number: phoneNumber,
  display_name: displayName,
  user_message: userMessage,
  ai_reply: aiReply,
  funnel_status: funnelStatus,
  confidence_score: confidenceScore,
  trigger_handoff: triggerHandoff,
  first_response_time_sec: firstResponseTimeSec,
  source_channel: body.source_channel || 'ORGANIC',
  lead_metadata: {{
    wa_chat_id: rawChatId,
    gateway_event: body.event || 'message'
  }},
  n8n_execution_id: typeof $execution !== 'undefined' ? String($execution.id || '') : ''
}};

// 4. Sign HMAC-SHA256 untuk X-MDT-Signature
const rawBody = JSON.stringify(payloadObj);
const secret = {secret_literal};
const signature = crypto.createHmac('sha256', secret).update(rawBody).digest('hex');

return [{{
  json: {{
    chatId: rawChatId || (phoneNumber ? `${{phoneNumber}}@c.us` : ''),
    phoneNumber,
    replyText: aiReply,
    payloadObj,
    rawBody,
    signature
  }}
}}];
"""


def build_tenant_n8n_workflow(
    tenant,
    wa_cfg,
    portal_base_url: str | None = None,
    waha_base_url: str | None = None,
) -> dict[str, Any]:
    """
    Menghasilkan dictionary n8n Workflow JSON valid (6 node) untuk tenant tertentu.
    """
    resolved_portal = (
        portal_base_url
        or os.environ.get('MDT_PORTAL_BASE_URL')
        or DEFAULT_PORTAL_BASE_URL
    ).strip().rstrip('/')
    resolved_waha = (
        waha_base_url
        or os.environ.get('WAHA_API_URL')
        or DEFAULT_WAHA_BASE_URL
    ).strip().rstrip('/')

    flowise_api_url = (
        (wa_cfg.flowise_api_url if wa_cfg else '')
        or DEFAULT_FLOWISE_API_URL
    ).strip().rstrip('/')
    flowise_chatflow_id = (wa_cfg.flowise_chatflow_id if wa_cfg else '').strip()
    wa_session_name = (
        (wa_cfg.wa_session_name if wa_cfg else '').strip()
        or tenant.slug
    )
    gateway_provider = (wa_cfg.wa_gateway_provider if wa_cfg else 'WAHA') or 'WAHA'
    tenant_webhook_secret = (tenant.webhook_secret or tenant.api_key or '').strip()

    webhook_path = f'wa-{tenant.slug}'
    flowise_prediction_url = f'{flowise_api_url}/api/v1/prediction/{flowise_chatflow_id}'
    django_sync_url = f'{resolved_portal}/api/v1/cs-wa/webhooks/n8n-sync/'

    # Node 5: Balas WA via WAHA atau Evolution API
    if gateway_provider == 'EVOLUTION_API':
        wa_reply_node_name = '5. Balas WA via Evolution API'
        wa_reply_params: dict[str, Any] = {
            'method': 'POST',
            'url': f'{resolved_waha}/message/sendText/{wa_session_name}',
            'sendHeaders': True,
            'headerParameters': {
                'parameters': [
                    {'name': 'Content-Type', 'value': 'application/json'},
                    {'name': 'apikey', 'value': '={{ $env.EVOLUTION_API_KEY || $env.WAHA_API_KEY || "" }}'},
                ],
            },
            'sendBody': True,
            'specifyBody': 'json',
            'jsonBody': '={{ JSON.stringify({ number: $json.phoneNumber, text: $json.replyText }) }}',
            'options': {},
        }
    else:
        wa_reply_node_name = '5. Balas WA via WAHA'
        wa_reply_params = {
            'method': 'POST',
            'url': f'{resolved_waha}/api/sendText',
            'sendHeaders': True,
            'headerParameters': {
                'parameters': [
                    {'name': 'Content-Type', 'value': 'application/json'},
                    {'name': 'X-Api-Key', 'value': '={{ $env.WAHA_API_KEY || "" }}'},
                ],
            },
            'sendBody': True,
            'specifyBody': 'json',
            'jsonBody': (
                f'={{{{ JSON.stringify({{ session: {json.dumps(wa_session_name)}, '
                f'chatId: $json.chatId, text: $json.replyText }}) }}}}'
            ),
            'options': {},
        }

    nodes = [
        # Node 1: Webhook
        {
            'parameters': {
                'httpMethod': 'POST',
                'path': webhook_path,
                'responseMode': 'onReceived',
                'options': {},
            },
            'id': f'mdt-node-webhook-{tenant.slug}',
            'name': '1. Webhook WA Masuk',
            'type': 'n8n-nodes-base.webhook',
            'typeVersion': 2,
            'position': [220, 300],
            'webhookId': f'webhook-wa-{tenant.slug}',
        },
        # Node 2: IF Anti-Loop (fromMe == false & abaikan grup @g.us)
        {
            'parameters': {
                'conditions': {
                    'options': {
                        'caseSensitive': False,
                        'leftValue': '',
                        'typeValidation': 'loose',
                    },
                    'conditions': [
                        {
                            'id': 'cond-anti-loop-from-me',
                            'leftValue': '={{ Boolean($json.body?.payload?.fromMe ?? $json.body?.data?.key?.fromMe ?? $json.fromMe ?? false) }}',
                            'rightValue': False,
                            'operator': {
                                'type': 'boolean',
                                'operation': 'equals',
                            },
                        },
                        {
                            'id': 'cond-ignore-group-chat',
                            'leftValue': '={{ String($json.body?.payload?.from ?? $json.body?.data?.key?.remoteJid ?? $json.from ?? "") }}',
                            'rightValue': '@g.us',
                            'operator': {
                                'type': 'string',
                                'operation': 'notContains',
                            },
                        },
                    ],
                    'combinator': 'and',
                },
                'options': {},
            },
            'id': f'mdt-node-if-antiloop-{tenant.slug}',
            'name': '2. Filter Anti-Loop & Grup',
            'type': 'n8n-nodes-base.if',
            'typeVersion': 2,
            'position': [480, 300],
        },
        # Node 3: HTTP Request -> Flowise RAG
        {
            'parameters': {
                'method': 'POST',
                'url': flowise_prediction_url,
                'sendHeaders': True,
                'headerParameters': {
                    'parameters': [
                        {'name': 'Content-Type', 'value': 'application/json'},
                    ],
                },
                'sendBody': True,
                'specifyBody': 'json',
                'jsonBody': (
                    '={{ JSON.stringify({ '
                    'question: $json.body?.payload?.body || $json.body?.data?.message?.conversation || $json.body?.user_message || "", '
                    'overrideConfig: { sessionId: String($json.body?.payload?.from || $json.body?.data?.key?.remoteJid || $json.body?.phone_number || "anon").replace(/@.+$/, "") } '
                    '}) }}'
                ),
                'options': {},
            },
            'id': f'mdt-node-flowise-{tenant.slug}',
            'name': '3. Flowise RAG AI Prediction',
            'type': 'n8n-nodes-base.httpRequest',
            'typeVersion': 4.2,
            'position': [740, 280],
        },
        # Node 4: Code Node -> Klasifikasi Funnel & Sign HMAC-SHA256
        {
            'parameters': {
                'jsCode': _build_node4_code_js(tenant_webhook_secret),
            },
            'id': f'mdt-node-code-hmac-{tenant.slug}',
            'name': '4. Klasifikasi Funnel & Sign HMAC-SHA256',
            'type': 'n8n-nodes-base.code',
            'typeVersion': 2,
            'position': [1000, 280],
        },
        # Node 5: HTTP Request -> Balas WA via WAHA/Evolution
        {
            'parameters': wa_reply_params,
            'id': f'mdt-node-reply-wa-{tenant.slug}',
            'name': wa_reply_node_name,
            'type': 'n8n-nodes-base.httpRequest',
            'typeVersion': 4.2,
            'position': [1260, 280],
        },
        # Node 6: HTTP Request -> Sync ke Django Portal
        {
            'parameters': {
                'method': 'POST',
                'url': django_sync_url,
                'sendHeaders': True,
                'headerParameters': {
                    'parameters': [
                        {'name': 'Content-Type', 'value': 'application/json'},
                        {'name': 'X-Tenant-Slug', 'value': tenant.slug},
                        {'name': 'X-Tenant-API-Key', 'value': tenant.api_key},
                        {
                            'name': 'X-MDT-Signature',
                            'value': "={{ $('4. Klasifikasi Funnel & Sign HMAC-SHA256').first().json.signature }}",
                        },
                    ],
                },
                'sendBody': True,
                'contentType': 'raw',
                'rawContentType': 'application/json',
                'body': "={{ $('4. Klasifikasi Funnel & Sign HMAC-SHA256').first().json.rawBody }}",
                'options': {},
            },
            'id': f'mdt-node-sync-django-{tenant.slug}',
            'name': '6. Sync ke Django Portal',
            'type': 'n8n-nodes-base.httpRequest',
            'typeVersion': 4.2,
            'position': [1520, 280],
        },
    ]

    connections = {
        '1. Webhook WA Masuk': {
            'main': [[{'node': '2. Filter Anti-Loop & Grup', 'type': 'main', 'index': 0}]],
        },
        '2. Filter Anti-Loop & Grup': {
            'main': [
                [{'node': '3. Flowise RAG AI Prediction', 'type': 'main', 'index': 0}],
                [],
            ],
        },
        '3. Flowise RAG AI Prediction': {
            'main': [[{'node': '4. Klasifikasi Funnel & Sign HMAC-SHA256', 'type': 'main', 'index': 0}]],
        },
        '4. Klasifikasi Funnel & Sign HMAC-SHA256': {
            'main': [[{'node': wa_reply_node_name, 'type': 'main', 'index': 0}]],
        },
        wa_reply_node_name: {
            'main': [[{'node': '6. Sync ke Django Portal', 'type': 'main', 'index': 0}]],
        },
    }

    return {
        'name': f'MDT CS WA AI — {tenant.company_name} ({tenant.slug})',
        'nodes': nodes,
        'connections': connections,
        'settings': {
            'executionOrder': 'v1',
        },
        'meta': {
            'templateCredsSetupCompleted': True,
            'mdt_tenant_slug': tenant.slug,
            'mdt_webhook_path': f'/webhook/{webhook_path}',
            'mdt_wa_session_name': wa_session_name,
            'mdt_gateway_provider': gateway_provider,
        },
    }


def deploy_workflow_to_n8n(
    workflow: dict[str, Any],
    api_url: str | None = None,
    api_key: str | None = None,
    timeout: int = 15,
) -> dict[str, Any]:
    """
    Push langsung workflow JSON ke n8n REST API (`POST /api/v1/workflows`).
    Membutuhkan env `N8N_API_URL` dan `N8N_API_KEY` (atau parameter eksplisit).
    """
    resolved_url = (api_url or os.environ.get('N8N_API_URL') or '').strip().rstrip('/')
    resolved_key = (api_key or os.environ.get('N8N_API_KEY') or '').strip()

    if not resolved_url or not resolved_key:
        raise N8nDeployError(
            'Konfigurasi N8N_API_URL dan N8N_API_KEY belum tersedia di environment server.'
        )

    endpoint = f'{resolved_url}/api/v1/workflows'
    # n8n REST API menerima field name, nodes, connections, settings
    payload = {
        'name': workflow.get('name', 'MDT CS WA Workflow'),
        'nodes': workflow.get('nodes', []),
        'connections': workflow.get('connections', {}),
        'settings': workflow.get('settings', {'executionOrder': 'v1'}),
    }
    raw_data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(
        endpoint,
        data=raw_data,
        method='POST',
        headers={
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'X-N8N-API-KEY': resolved_key,
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode('utf-8', errors='replace')
            return json.loads(body) if body else {'status': resp.status}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode('utf-8', errors='replace')[:300]
        raise N8nDeployError(
            f'n8n API menolak workflow (HTTP {exc.code}): {err_body}'
        ) from exc
    except urllib.error.URLError as exc:
        raise N8nDeployError(
            f'Gagal menghubungi n8n API ({endpoint}): {exc.reason}'
        ) from exc
