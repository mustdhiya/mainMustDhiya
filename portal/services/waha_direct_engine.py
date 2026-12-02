"""
Direct WAHA -> Django -> Flowise -> WAHA Engine (Zero n8n Required).

Menangani seluruh alur CS WhatsApp AI langsung di dalam web app Django:
1. Menerima webhook langsung dari WAHA (`POST /api/v1/cs-wa/waha-direct/<tenant_slug>/`).
2. Menyaring anti-loop (`fromMe == true`), grup (`@g.us`), dan pesan kosong.
3. Mendeteksi apakah bot sebelumnya menawarkan pengalihan ke Admin asli dan prospek
   mengonfirmasi ingin chat dengan Admin asli (`admin_chat_confirmed = True`,
   `is_ai_paused = True`, `handoff_status = 'PERLU_DI_UP'`).
4. Mematuhi saklar Global (`wa_cfg.is_ai_active`) dan Per-Sesi (`lead.is_ai_paused`):
   bila dijeda dari web dashboard, pesan user tetap dicatat ke database tetapi bot
   TIDAK membalas agar Admin asli bisa mengambil alih percakapan dengan tenang.
5. Memanggil Flowise RAG langsung, mengirim balasan via WAHA `/api/sendText`,
   dan menyimpan log percakapan + FRT + status funnel ke database secara atomik.
"""

from __future__ import annotations

import json
import logging
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any

from django.db import transaction
from django.utils import timezone

from portal.models import (
    Tenant,
    WhatsAppChannelConfig,
    WhatsAppLead,
    WhatsAppMessageLog,
)

logger = logging.getLogger(__name__)

DEFAULT_PORTAL_BASE_URL = 'https://mustdhiya.com'
DEFAULT_WAHA_API_URL = 'https://wa.mustdhiya.com'
DEFAULT_FLOWISE_API_URL = 'https://flowise.mustdhiya.com'

HANDOFF_OFFER_PHRASES = (
    'admin pmb',
    'hubungi admin',
    'menghubungi admin',
    'menghubungkan kakak dengan admin',
    'menyambungkan kakak',
    'terhubung dengan admin',
    'arahkan untuk terhubung',
    'diteruskan ke admin',
    'konfirmasi langsung dari admin',
    'konfirmasi langsung ke admin',
    'human handoff',
    'perlu_di_up',
    'eskalasi',
)

EXPLICIT_HUMAN_REQUEST_PHRASES = (
    'chat admin',
    'chat dengan admin',
    'bicara dengan admin',
    'admin asli',
    'cs asli',
    'orang asli',
    'petugas asli',
    'hubungkan ke admin',
    'sambungkan ke admin',
    'minta admin',
    'mau sama admin',
    'langsung ke admin',
)

AFFIRMATIVE_CONFIRMATIONS = {
    'ya', 'iya', 'iy', 'yap', 'yup', 'y',
    'ok', 'oke', 'okey', 'okay', 'sip', 'siap',
    'boleh', 'mau', 'setuju', 'lanjut', 'gas',
    'silakan', 'silahkan', 'tolong', 'hubungkan',
    'sambungkan', 'yes', 'baik', 'iya mau', 'ya mau',
    'mau kak', 'boleh kak', 'oke kak', 'ok kak', 'iya kak', 'ya kak',
    'tolong hubungkan', 'hubungkan saja', 'mau dong',
}

SANGAT_TERTARIK_KEYWORDS = (
    'daftar sekarang', 'cara daftar', 'link daftar', 'transfer', 'rekening',
    'bayar', 'biaya pendaftaran', 'jadwal ujian', 'pmb.stiksam', 'mau daftar',
    'langsung daftar', 'booking', 'deal', 'invoice',
)

TERTARIK_KEYWORDS = (
    'biaya', 'harga', 'ukt', 'dpp', 'gratispol', 'beasiswa', 'syarat',
    'prodi', 'jurusan', 'farmasi', 'gizi', 'apoteker', 'jadwal', 'paket',
    'brosur', 'akreditasi', 'rpl', 'kelas karyawan',
)


class WahaDirectError(Exception):
    """Error komunikasi langsung dengan WAHA atau Flowise."""


def detect_admin_handoff_offer(ai_text: str) -> bool:
    lower = (ai_text or '').strip().lower()
    if not lower:
        return False
    return any(phrase in lower for phrase in HANDOFF_OFFER_PHRASES)


def detect_user_admin_confirmation(user_text: str, last_ai_text: str = '') -> bool:
    """
    True jika:
    1. User secara eksplisit meminta chat dengan admin/orang asli, ATAU
    2. Balasan AI sebelumnya menawarkan pengalihan ke Admin asli DAN user menjawab
       konfirmasi singkat positif ("ya", "ok", "mau", "boleh", "hubungkan", dst.).
    """
    cleaned = re.sub(r'[^\w\s]', '', (user_text or '').strip().lower())
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    if not cleaned:
        return False

    if any(phrase in cleaned for phrase in EXPLICIT_HUMAN_REQUEST_PHRASES):
        return True

    if detect_admin_handoff_offer(last_ai_text):
        if cleaned in AFFIRMATIVE_CONFIRMATIONS:
            return True
        if len(cleaned) <= 32 and any(
            cleaned.startswith(prefix)
            for prefix in ('ya ', 'iya ', 'ok ', 'oke ', 'mau ', 'boleh ', 'siap ', 'tolong ')
        ):
            return True

    return False


def classify_funnel_status(user_text: str) -> str:
    lower = (user_text or '').lower()
    if any(kw in lower for kw in SANGAT_TERTARIK_KEYWORDS):
        return 'SANGAT_TERTARIK'
    if any(kw in lower for kw in TERTARIK_KEYWORDS):
        return 'TERTARIK'
    return 'MENJAWAB'


def _http_json(url: str, payload: dict[str, Any], method: str = 'POST', headers: dict[str, str] | None = None, timeout: int = 20) -> dict[str, Any]:
    raw_data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req_headers = {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
    }
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=raw_data, method=method, headers=req_headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode('utf-8', errors='replace')
            return json.loads(body) if body else {'status': resp.status}
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode('utf-8', errors='replace')[:300]
        raise WahaDirectError(f'HTTP {exc.code} dari {url}: {err_body}') from exc
    except urllib.error.URLError as exc:
        raise WahaDirectError(f'Gagal menghubungi {url}: {exc.reason}') from exc


def call_flowise_prediction(
    flowise_api_url: str,
    chatflow_id: str,
    question: str,
    session_id: str,
    timeout: int = 25,
) -> dict[str, Any]:
    base = (flowise_api_url or DEFAULT_FLOWISE_API_URL).strip().rstrip('/')
    endpoint = f'{base}/api/v1/prediction/{chatflow_id.strip()}'
    return _http_json(
        endpoint,
        {
            'question': question,
            'overrideConfig': {'sessionId': session_id},
        },
        method='POST',
        timeout=timeout,
    )


def send_waha_text(
    waha_url: str,
    waha_api_key: str,
    session_name: str,
    chat_id: str,
    text: str,
    timeout: int = 15,
) -> dict[str, Any]:
    endpoint = f'{waha_url.rstrip("/")}/api/sendText'
    headers = {'X-Api-Key': waha_api_key} if waha_api_key else {}
    return _http_json(
        endpoint,
        {
            'session': session_name,
            'chatId': chat_id,
            'text': text,
        },
        method='POST',
        headers=headers,
        timeout=timeout,
    )


def bind_waha_direct_webhook(
    tenant: Tenant,
    wa_cfg: WhatsAppChannelConfig,
    portal_base_url: str | None = None,
    waha_url: str | None = None,
    waha_api_key: str | None = None,
) -> dict[str, Any]:
    """
    Mengarahkan webhook sesi WAHA milik tenant LANGSUNG ke endpoint Django Portal
    (`/api/v1/cs-wa/waha-direct/<tenant.slug>/`) tanpa perlu n8n dan tanpa logout QR.
    """
    resolved_portal = (
        portal_base_url
        or os.environ.get('MDT_PORTAL_BASE_URL')
        or DEFAULT_PORTAL_BASE_URL
    ).strip().rstrip('/')
    # Pastikan memakai domain aktif mustdhiya.com bila env tidak di-override
    if resolved_portal == 'https://portal.mustdhiya.com':
        resolved_portal = DEFAULT_PORTAL_BASE_URL

    resolved_waha = (
        waha_url
        or os.environ.get('WAHA_API_URL')
        or DEFAULT_WAHA_API_URL
    ).strip().rstrip('/')
    resolved_key = (
        waha_api_key
        or os.environ.get('WAHA_API_KEY')
        or ''
    ).strip()

    session_name = (wa_cfg.wa_session_name or tenant.slug).strip() or tenant.slug
    direct_webhook_url = f'{resolved_portal}/api/v1/cs-wa/waha-direct/{tenant.slug}/'
    headers = {'X-Api-Key': resolved_key} if resolved_key else {}
    config_payload = {
        'config': {
            'webhooks': [
                {
                    'url': direct_webhook_url,
                    'events': ['message'],
                }
            ],
        },
    }

    # Coba PUT /api/sessions/{session} (update live tanpa memutus sesi WORKING)
    try:
        res = _http_json(
            f'{resolved_waha}/api/sessions/{session_name}',
            config_payload,
            method='PUT',
            headers=headers,
            timeout=15,
        )
        return {'webhook_url': direct_webhook_url, 'session': session_name, 'method': 'PUT', 'response': res}
    except WahaDirectError:
        # Fallback jika sesi belum dibuat: POST /api/sessions/start
        res = _http_json(
            f'{resolved_waha}/api/sessions/start',
            {'name': session_name, **config_payload},
            method='POST',
            headers=headers,
            timeout=15,
        )
        return {'webhook_url': direct_webhook_url, 'session': session_name, 'method': 'POST', 'response': res}


def process_direct_waha_event(tenant: Tenant, raw_event: dict[str, Any]) -> dict[str, Any]:
    """
    Pemroses utama event webhook WAHA langsung di Django (tanpa n8n).
    Mengembalikan dict ringkasan hasil (`action`, `lead_id`, `ai_replied`, `is_ai_paused`, dst.).
    """
    started_ts = time.monotonic()
    payload = raw_event.get('payload') if isinstance(raw_event.get('payload'), dict) else raw_event

    # 1. Anti-loop: abaikan pesan dari diri sendiri
    if bool(payload.get('fromMe')):
        return {'ok': True, 'action': 'ignored_from_me'}

    raw_chat_id = str(payload.get('from') or raw_event.get('from') or '').strip()
    if not raw_chat_id or '@g.us' in raw_chat_id.lower() or 'status@broadcast' in raw_chat_id.lower():
        return {'ok': True, 'action': 'ignored_group_or_broadcast'}

    user_message = str(payload.get('body') or raw_event.get('body') or '').strip()
    if not user_message:
        return {'ok': True, 'action': 'ignored_empty_body'}

    phone_number = re.sub(r'[^0-9]', '', re.sub(r'@.+$', '', raw_chat_id))
    if not phone_number:
        return {'ok': True, 'action': 'ignored_invalid_phone'}

    nested_data = payload.get('_data') if isinstance(payload.get('_data'), dict) else {}
    display_name = str(
        nested_data.get('notifyName')
        or payload.get('notifyName')
        or raw_event.get('display_name')
        or phone_number
    ).strip()[:120]

    wa_cfg = WhatsAppChannelConfig.objects.filter(tenant=tenant).first()
    funnel_candidate = classify_funnel_status(user_message)

    with transaction.atomic():
        lead, _ = WhatsAppLead.objects.get_or_create(
            tenant=tenant,
            phone_number=phone_number,
            defaults={
                'display_name': display_name,
                'funnel_status': funnel_candidate,
                'handoff_status': 'AI_HANDLED',
                'source_channel': 'ORGANIC',
                'lead_metadata': {'wa_chat_id': raw_chat_id},
            },
        )
        if display_name and (not lead.display_name or lead.display_name == lead.phone_number):
            lead.display_name = display_name

        # Naikkan rank funnel bila prospek makin serius (jangan turun dari CLOSING)
        if WhatsAppLead.FUNNEL_RANK.get(funnel_candidate, 1) > WhatsAppLead.FUNNEL_RANK.get(lead.funnel_status, 1):
            lead.funnel_status = funnel_candidate

        meta = dict(lead.lead_metadata or {})
        meta['wa_chat_id'] = raw_chat_id
        lead.lead_metadata = meta

        # Cek balasan AI terakhir untuk mendeteksi konfirmasi chat Admin asli
        last_ai_msg = (
            WhatsAppMessageLog.objects.filter(lead=lead, sender='AI')
            .order_by('-timestamp', '-id')
            .values_list('message_text', flat=True)
            .first()
            or ''
        )
        confirmed_admin = detect_user_admin_confirmation(user_message, last_ai_msg)

        # Catat pesan USER masuk
        WhatsAppMessageLog.objects.create(
            lead=lead,
            sender='USER',
            message_text=user_message,
        )

        # Jika user mengonfirmasi mau chat Admin asli -> tandai & jeda bot otomatis!
        if confirmed_admin:
            lead.admin_chat_confirmed = True
            lead.handoff_status = 'PERLU_DI_UP'
            lead.is_ai_paused = True
            meta['admin_chat_confirmed_at'] = timezone.now().isoformat()
            meta['admin_confirm_message'] = user_message[:200]
            lead.lead_metadata = meta

        lead.save()

    # 2. Cek apakah bot dijeda secara GLOBAL (saklar tenant) atau PER-SESI (lead.is_ai_paused)
    if wa_cfg is None or not wa_cfg.is_ai_active:
        return {
            'ok': True,
            'action': 'paused_global',
            'lead_id': lead.id,
            'ai_replied': False,
            'is_ai_paused': lead.is_ai_paused,
            'admin_chat_confirmed': lead.admin_chat_confirmed,
        }

    if lead.is_ai_paused:
        # Jika baru saja mengonfirmasi chat Admin, kirim 1 pesan penutup singkat lalu bot diam
        if confirmed_admin:
            handoff_ack = (
                'Baik, Kak. Sesi AI saya jeda terlebih dahulu agar Admin asli kami '
                'dapat langsung membalas dan membantu Kakak di chat ini.'
            )
            waha_url = (os.environ.get('WAHA_API_URL') or DEFAULT_WAHA_API_URL).strip()
            waha_key = (os.environ.get('WAHA_API_KEY') or '').strip()
            session_name = (wa_cfg.wa_session_name or tenant.slug).strip() or tenant.slug
            try:
                send_waha_text(waha_url, waha_key, session_name, raw_chat_id, handoff_ack)
                WhatsAppMessageLog.objects.create(
                    lead=lead,
                    sender='AI',
                    message_text=handoff_ack,
                )
            except WahaDirectError as exc:
                logger.warning('Gagal kirim ack handoff WAHA untuk %s: %s', lead.phone_number, exc)
            return {
                'ok': True,
                'action': 'admin_confirmed_bot_paused',
                'lead_id': lead.id,
                'ai_replied': True,
                'is_ai_paused': True,
                'admin_chat_confirmed': True,
            }

        return {
            'ok': True,
            'action': 'paused_per_session',
            'lead_id': lead.id,
            'ai_replied': False,
            'is_ai_paused': True,
            'admin_chat_confirmed': lead.admin_chat_confirmed,
        }

    # 3. Panggil Flowise RAG langsung
    if not (wa_cfg.flowise_chatflow_id or '').strip():
        return {
            'ok': False,
            'action': 'missing_flowise_chatflow_id',
            'lead_id': lead.id,
            'ai_replied': False,
        }

    try:
        flowise_res = call_flowise_prediction(
            flowise_api_url=wa_cfg.flowise_api_url or DEFAULT_FLOWISE_API_URL,
            chatflow_id=wa_cfg.flowise_chatflow_id,
            question=user_message,
            session_id=phone_number,
        )
    except WahaDirectError as exc:
        logger.error('Flowise prediction gagal untuk tenant %s: %s', tenant.slug, exc)
        return {
            'ok': False,
            'action': 'flowise_error',
            'error': str(exc),
            'lead_id': lead.id,
            'ai_replied': False,
        }

    ai_reply = str(
        flowise_res.get('text')
        or flowise_res.get('answer')
        or flowise_res.get('response')
        or ''
    ).strip()
    if not ai_reply:
        return {
            'ok': True,
            'action': 'empty_flowise_reply',
            'lead_id': lead.id,
            'ai_replied': False,
        }

    # 4. Kirim balasan langsung lewat WAHA
    waha_url = (os.environ.get('WAHA_API_URL') or DEFAULT_WAHA_API_URL).strip()
    waha_key = (os.environ.get('WAHA_API_KEY') or '').strip()
    session_name = (wa_cfg.wa_session_name or tenant.slug).strip() or tenant.slug
    try:
        send_waha_text(waha_url, waha_key, session_name, raw_chat_id, ai_reply)
    except WahaDirectError as exc:
        logger.error('Gagal kirim balasan WAHA untuk tenant %s: %s', tenant.slug, exc)
        return {
            'ok': False,
            'action': 'waha_send_error',
            'error': str(exc),
            'lead_id': lead.id,
            'ai_replied': False,
        }

    elapsed_sec = max(1, int(round(time.monotonic() - started_ts)))
    offered_handoff = detect_admin_handoff_offer(ai_reply)

    with transaction.atomic():
        WhatsAppMessageLog.objects.create(
            lead=lead,
            sender='AI',
            message_text=ai_reply,
        )
        if lead.first_response_time_sec is None:
            lead.first_response_time_sec = elapsed_sec
        if offered_handoff and lead.handoff_status == 'AI_HANDLED':
            lead.handoff_status = 'PERLU_DI_UP'
        lead.save()

    return {
        'ok': True,
        'action': 'replied_direct',
        'lead_id': lead.id,
        'ai_replied': True,
        'frt_sec': elapsed_sec,
        'offered_handoff': offered_handoff,
        'is_ai_paused': lead.is_ai_paused,
        'admin_chat_confirmed': lead.admin_chat_confirmed,
    }
