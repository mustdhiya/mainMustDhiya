"""
Notifikasi real-time untuk lead baru dari form Landing Page (Free Audit WA / Paid Pilot).
Mengirim peringatan ke WhatsApp internal via WAHA dan/atau Email SMTP bila konfigurasi env tersedia.
Seluruh proses bersifat fail-safe agar pengisian form oleh prospek tidak pernah gagal.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

from django.conf import settings
from django.core.mail import send_mail

from portal.services.waha_direct_engine import (
    DEFAULT_WAHA_API_URL,
    WahaDirectError,
    send_waha_text,
)

logger = logging.getLogger(__name__)


def _to_wa_chat_id(raw_number: str) -> str:
    digits = re.sub(r'[^0-9]', '', (raw_number or '').strip())
    if not digits:
        return ''
    if digits.startswith('0'):
        digits = '62' + digits[1:]
    return f'{digits}@c.us'


def build_lead_alert_message(lead) -> str:
    """Bangun teks notifikasi ringkas dan jelas untuk tim SPOC / Founder MDT."""
    lines = [
        f'[LEAD BARU MUST DHIYA] {lead.get_request_type_display()}',
        f'Owner / PIC : {lead.owner_name}',
        f'Bisnis      : {lead.business_name} ({lead.industry})',
        f'WA Owner    : {lead.whatsapp_number}',
    ]
    if lead.target_cs_whatsapp:
        lines.append(f'WA CS Target: {lead.target_cs_whatsapp}')
    lines.append(f'Paket / CTV : {lead.selected_package_code} / {lead.ctv_keyword}')
    if lead.notes:
        lines.append(f'Catatan     : {lead.notes[:300]}')
    return '\n'.join(lines)


def notify_new_audit_lead(lead) -> dict[str, Any]:
    """
    Kirim notifikasi lead baru ke WAHA (MDT_ALERT_WA_NUMBER) & Email (MDT_ALERT_EMAIL).
    Mengembalikan dict status agar mudah diaudit maupun di-unit-test.
    """
    result: dict[str, Any] = {'wa_sent': False, 'email_sent': False, 'errors': []}
    body_text = build_lead_alert_message(lead)

    wa_target = _to_wa_chat_id(os.environ.get('MDT_ALERT_WA_NUMBER', ''))
    waha_key = (os.environ.get('WAHA_API_KEY') or '').strip()
    if wa_target and waha_key:
        waha_url = (os.environ.get('WAHA_API_URL') or DEFAULT_WAHA_API_URL).strip()
        wa_session = (os.environ.get('MDT_ALERT_WA_SESSION') or 'stiksam').strip() or 'stiksam'
        try:
            send_waha_text(waha_url, waha_key, wa_session, wa_target, body_text, timeout=6)
            result['wa_sent'] = True
        except (WahaDirectError, Exception) as exc:
            logger.warning('Gagal mengirim alert WA lead #%s: %s', getattr(lead, 'id', '-'), exc)
            result['errors'].append(f'wa: {exc}')

    raw_emails = (os.environ.get('MDT_ALERT_EMAIL') or '').strip()
    email_host = getattr(settings, 'EMAIL_HOST', '') or os.environ.get('EMAIL_HOST', '').strip()
    recipients = [addr.strip() for addr in raw_emails.split(',') if addr.strip()]
    if recipients and email_host:
        try:
            send_mail(
                subject=f'[Lead Baru MDT] {lead.business_name} — {lead.selected_package_code}',
                message=body_text,
                from_email=getattr(settings, 'DEFAULT_FROM_EMAIL', 'noreply@mustdhiya.com'),
                recipient_list=recipients,
                fail_silently=False,
            )
            result['email_sent'] = True
        except Exception as exc:
            logger.warning('Gagal mengirim alert email lead #%s: %s', getattr(lead, 'id', '-'), exc)
            result['errors'].append(f'email: {exc}')

    return result
