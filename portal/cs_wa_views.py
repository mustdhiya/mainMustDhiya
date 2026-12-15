import csv
import hashlib
import hmac
import json
import os
import re
from collections import Counter
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Avg, Q
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    OmnichannelCSConfig,
    Tenant,
    WhatsAppChannelConfig,
    WhatsAppLead,
    WhatsAppMessageLog,
    normalize_wa_e164,
)
from .permissions import (
    IsAuthenticatedTenantOrMDTStaff,
    get_user_role,
    is_internal_mdt_user,
)
from .demo_guard import ensure_seed_data_guarded, block_if_production
from .services.n8n_workflow_builder import (
    N8nDeployError,
    build_tenant_n8n_workflow,
    deploy_workflow_to_n8n,
    is_n8n_api_configured,
    validate_wa_channel_config_for_n8n,
)
from .services.waha_direct_engine import (
    DEFAULT_WAHA_API_URL,
    WahaDirectError,
    bind_waha_direct_webhook,
    process_direct_waha_event,
    send_waha_text,
)


def _resolve_portal_tenant(request):
    """
    Resolve tenant aktif dengan isolasi RBAC multi-tenant ketat (HTTP 403 jika lintas tenant).
    """
    ensure_seed_data_guarded()
    is_internal = is_internal_mdt_user(request.user)
    profile = getattr(request.user, 'profile', None)
    user_tenant = getattr(profile, 'tenant', None)
    requested_slug = (request.GET.get('tenant') or '').strip()

    if is_internal:
        accessible_tenants = list(Tenant.objects.filter(is_active=True).order_by('company_name'))
        active_tenant = None
        if requested_slug:
            active_tenant = Tenant.objects.filter(slug=requested_slug, is_active=True).first()
        if not active_tenant:
            active_tenant = accessible_tenants[0] if accessible_tenants else None
        return active_tenant, accessible_tenants, True, None

    if not user_tenant:
        return None, [], False, HttpResponseForbidden('Akun Anda belum terhubung ke Tenant manapun.')

    if requested_slug and requested_slug != user_tenant.slug:
        return None, [user_tenant], False, HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Anda tidak memiliki izin mengakses data tenant lain.'
        )

    return user_tenant, [user_tenant], False, None


def _verify_hmac_signature(secret: str, raw_body: bytes, signature_header: str) -> bool:
    if not secret or not signature_header:
        return False
    provided = signature_header.strip()
    if provided.lower().startswith('sha256='):
        provided = provided.split('=', 1)[1].strip()
    expected = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.lower(), provided.lower())


def _parse_bool(val, default=False):
    if val is None:
        return default
    if isinstance(val, bool):
        return val
    if isinstance(val, (int, float)):
        return bool(val)
    if isinstance(val, str):
        return val.strip().lower() in ('true', '1', 'yes', 'ya', 'on')
    return default


def _build_funnel_analytics(tenant: Tenant) -> dict:
    """
    Menghitung metrik 4-Stage Funnel, SLA FRT, distribusi jam masuk (bukti jam malam),
    serta breakdown source_channel & lead_metadata untuk Dashboard dan Laporan Riset & Inovasi.
    """
    all_leads = list(WhatsAppLead.objects.filter(tenant=tenant).order_by('-updated_at', '-id'))
    total_leads = len(all_leads)

    counts = {
        'MENJAWAB': sum(1 for l in all_leads if l.funnel_status == 'MENJAWAB'),
        'TERTARIK': sum(1 for l in all_leads if l.funnel_status == 'TERTARIK'),
        'SANGAT_TERTARIK': sum(1 for l in all_leads if l.funnel_status == 'SANGAT_TERTARIK'),
        'CLOSING': sum(1 for l in all_leads if l.funnel_status == 'CLOSING'),
        'PERLU_DI_UP': sum(1 for l in all_leads if l.handoff_status == 'PERLU_DI_UP'),
        'ADMIN_CONFIRMED': sum(1 for l in all_leads if l.admin_chat_confirmed),
        'BOT_PAUSED': sum(1 for l in all_leads if l.is_ai_paused),
        'RESOLVED': sum(1 for l in all_leads if l.handoff_status == 'RESOLVED'),
    }

    # Kumulatif progres funnel (setiap lead yang mencapai tahap lanjut melewati tahap sebelumnya)
    reached_tertarik = counts['TERTARIK'] + counts['SANGAT_TERTARIK'] + counts['CLOSING']
    reached_sangat_tertarik = counts['SANGAT_TERTARIK'] + counts['CLOSING']
    reached_closing = counts['CLOSING']

    def _pct(part, whole):
        return round((part / whole) * 100, 1) if whole > 0 else 0.0

    frt_values = [l.first_response_time_sec for l in all_leads if l.first_response_time_sec is not None]
    avg_frt_sec = round(sum(frt_values) / len(frt_values), 1) if frt_values else 0.0
    if avg_frt_sec == 0:
        avg_frt_display = '-'
    elif avg_frt_sec < 60:
        avg_frt_display = f"{int(round(avg_frt_sec))} dtk"
    else:
        avg_frt_display = f"{avg_frt_sec / 60.0:.1f} mnt"

    under_sla_count = sum(1 for v in frt_values if v < 120)
    sla_compliance_pct = _pct(under_sla_count, len(frt_values))

    # Distribusi jam ramai pesan USER masuk (untuk membuktikan kebocoran jam malam 18:00-06:00)
    user_logs = WhatsAppMessageLog.objects.filter(lead__tenant=tenant, sender='USER').values_list('timestamp', flat=True)
    hour_buckets = [0] * 24
    night_messages = 0
    total_user_messages = 0
    for ts in user_logs:
        local_ts = timezone.localtime(ts) if timezone.is_aware(ts) else ts
        hr = local_ts.hour
        hour_buckets[hr] += 1
        total_user_messages += 1
        if hr >= 18 or hr < 6:
            night_messages += 1

    # Fallback jika log belum ada, gunakan created_at lead
    if total_user_messages == 0 and all_leads:
        for l in all_leads:
            local_ts = timezone.localtime(l.created_at) if timezone.is_aware(l.created_at) else l.created_at
            hr = local_ts.hour
            hour_buckets[hr] += 1
            total_user_messages += 1
            if hr >= 18 or hr < 6:
                night_messages += 1

    max_hour_count = max(hour_buckets) if hour_buckets else 1
    hourly_distribution = [
        {
            'hour': h,
            'label': f"{h:02d}:00",
            'count': hour_buckets[h],
            'is_night': (h >= 18 or h < 6),
            'bar_pct': int(round((hour_buckets[h] / max(max_hour_count, 1)) * 100)),
        }
        for h in range(24)
    ]
    night_share_pct = _pct(night_messages, total_user_messages)

    # Breakdown Source Channel
    source_counter = Counter(l.source_channel for l in all_leads)
    source_label_map = dict(WhatsAppLead.SOURCE_CHANNEL_CHOICES)
    source_breakdown = [
        {
            'code': code,
            'label': source_label_map.get(code, code.replace('_', ' ').title()),
            'count': cnt,
            'pct': _pct(cnt, total_leads),
            'closing_count': sum(1 for l in all_leads if l.source_channel == code and l.funnel_status == 'CLOSING'),
        }
        for code, cnt in source_counter.most_common()
    ]

    # Breakdown Metadata dinamis (misal: prodi, segmen, layanan, gratispol_eligible)
    metadata_counters = {}
    for l in all_leads:
        meta = l.lead_metadata if isinstance(l.lead_metadata, dict) else {}
        for k, v in meta.items():
            if isinstance(v, (dict, list)):
                continue
            key_clean = str(k).strip()
            if not key_clean:
                continue
            val_clean = 'Ya' if v is True else ('Tidak' if v is False else str(v).strip())
            if not val_clean:
                continue
            metadata_counters.setdefault(key_clean, Counter())[val_clean] += 1

    metadata_breakdown = [
        {
            'key': k,
            'key_label': k.replace('_', ' ').title(),
            'items': [
                {'value': val, 'count': cnt, 'pct': _pct(cnt, total_leads)}
                for val, cnt in counter.most_common(6)
            ],
        }
        for k, counter in metadata_counters.items()
    ]

    return {
        'total_leads': total_leads,
        'counts': counts,
        'conversion_rates': {
            'menjawab_pct': _pct(total_leads, total_leads),
            'tertarik_pct': _pct(counts['TERTARIK'], total_leads),
            'sangat_tertarik_pct': _pct(counts['SANGAT_TERTARIK'], total_leads),
            'closing_pct': _pct(counts['CLOSING'], total_leads),
            'funnel_reached_tertarik_pct': _pct(reached_tertarik, total_leads),
            'funnel_reached_sangat_tertarik_pct': _pct(reached_sangat_tertarik, total_leads),
            'funnel_reached_closing_pct': _pct(reached_closing, total_leads),
        },
        'avg_frt_sec': avg_frt_sec,
        'avg_frt_display': avg_frt_display,
        'sla_compliance_pct': sla_compliance_pct,
        'night_messages': night_messages,
        'total_user_messages': total_user_messages,
        'night_share_pct': night_share_pct,
        'hourly_distribution': hourly_distribution,
        'source_breakdown': source_breakdown,
        'metadata_breakdown': metadata_breakdown,
    }


# ==============================================================================
# 1. REST API & N8N-FLOWISE WEBHOOK ENDPOINTS (/api/v1/cs-wa/...)
# ==============================================================================

@method_decorator(csrf_exempt, name='dispatch')
class N8nFlowiseWebhookSyncAPIView(APIView):
    """
    POST /api/v1/cs-wa/webhooks/n8n-sync/
    Menerima payload real-time dari n8n setelah Flowise RAG memproses pesan WhatsApp.
    Keamanan: Validasi header X-MDT-Signature (HMAC-SHA256) dan X-Tenant-Slug / X-Tenant-API-Key.
    """
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        tenant_slug = (request.headers.get('X-Tenant-Slug') or '').strip()
        tenant_api_key = (request.headers.get('X-Tenant-API-Key') or '').strip()
        signature_header = (request.headers.get('X-MDT-Signature') or '').strip()

        if not tenant_slug and not tenant_api_key:
            return Response(
                {'ok': False, 'error': 'Header X-Tenant-Slug atau X-Tenant-API-Key wajib disertakan.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        tenant = None
        if tenant_slug:
            tenant = Tenant.objects.filter(slug=tenant_slug, is_active=True).first()
            if not tenant:
                return Response(
                    {'ok': False, 'error': 'Tenant tidak ditemukan atau tidak aktif.'},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if tenant_api_key and not hmac.compare_digest(tenant.api_key or '', tenant_api_key):
                return Response(
                    {'ok': False, 'error': 'X-Tenant-API-Key tidak valid untuk tenant ini.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
        else:
            tenant = Tenant.objects.filter(api_key=tenant_api_key, is_active=True).first()
            if not tenant:
                return Response(
                    {'ok': False, 'error': 'X-Tenant-API-Key tidak valid.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        if not signature_header:
            return Response(
                {'ok': False, 'error': 'Header X-MDT-Signature wajib disertakan.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        wa_cfg = OmnichannelCSConfig.objects.filter(tenant=tenant, channel='WHATSAPP').first()
        secret = (tenant.webhook_secret or (wa_cfg.webhook_secret if wa_cfg else '') or '').strip()
        if not _verify_hmac_signature(secret, request.body, signature_header):
            return Response(
                {'ok': False, 'error': 'Invalid X-MDT-Signature (HMAC-SHA256 mismatch).'},
                status=status.HTTP_403_FORBIDDEN,
            )

        payload = request.data
        if not isinstance(payload, dict):
            return Response(
                {'ok': False, 'error': 'Payload harus berupa JSON object.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        phone_number = normalize_wa_e164(payload.get('phone_number') or payload.get('phone') or '')
        if not phone_number:
            return Response(
                {'ok': False, 'error': 'Field phone_number wajib diisi.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        display_name = str(payload.get('display_name') or payload.get('name') or '').strip()[:120]
        user_message = str(payload.get('user_message') or payload.get('message') or '').strip()
        ai_reply = str(payload.get('ai_reply') or payload.get('reply') or '').strip()
        n8n_execution_id = str(payload.get('n8n_execution_id') or payload.get('execution_id') or '').strip()[:120] or None

        raw_funnel = str(payload.get('funnel_status') or '').strip().upper().replace(' ', '_')
        valid_funnels = set(WhatsAppLead.FUNNEL_RANK.keys())
        if raw_funnel and raw_funnel not in valid_funnels:
            return Response(
                {'ok': False, 'error': f"funnel_status tidak valid: {raw_funnel}"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        confidence_score = payload.get('confidence_score')
        parsed_conf = None
        if confidence_score is not None and confidence_score != '':
            try:
                parsed_conf = max(0.0, min(1.0, float(confidence_score)))
            except (TypeError, ValueError):
                return Response(
                    {'ok': False, 'error': 'confidence_score harus berupa angka 0.0 - 1.0.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        trigger_handoff = _parse_bool(payload.get('trigger_handoff'), default=False)

        raw_frt = payload.get('first_response_time_sec')
        parsed_frt = None
        if raw_frt is not None and raw_frt != '':
            try:
                parsed_frt = max(0, int(round(float(raw_frt))))
            except (TypeError, ValueError):
                return Response(
                    {'ok': False, 'error': 'first_response_time_sec harus berupa angka detik.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        source_channel = str(payload.get('source_channel') or '').strip().upper().replace(' ', '_')[:40]
        incoming_meta = payload.get('lead_metadata')
        if incoming_meta is not None and not isinstance(incoming_meta, dict):
            return Response(
                {'ok': False, 'error': 'lead_metadata harus berupa JSON object.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_ts = payload.get('timestamp')
        event_dt = parse_datetime(str(raw_ts)) if raw_ts else None
        if event_dt is None:
            event_dt = timezone.now()
        elif timezone.is_naive(event_dt):
            event_dt = timezone.make_aware(event_dt, timezone.get_current_timezone())

        with transaction.atomic():
            lead, created = WhatsAppLead.objects.select_for_update().get_or_create(
                tenant=tenant,
                phone_number=phone_number,
                defaults={
                    'display_name': display_name,
                    'funnel_status': raw_funnel or 'MENJAWAB',
                    'confidence_score': parsed_conf if parsed_conf is not None else 1.0,
                    'first_response_time_sec': parsed_frt,
                    'source_channel': source_channel or 'ORGANIC',
                    'lead_metadata': dict(incoming_meta or {}),
                },
            )

            if not created:
                if display_name:
                    lead.display_name = display_name
                if raw_funnel:
                    current_rank = WhatsAppLead.FUNNEL_RANK.get(lead.funnel_status, 1)
                    incoming_rank = WhatsAppLead.FUNNEL_RANK.get(raw_funnel, 1)
                    if lead.funnel_status != 'CLOSING' and incoming_rank > current_rank:
                        lead.funnel_status = raw_funnel
                if parsed_conf is not None:
                    lead.confidence_score = parsed_conf
                if lead.first_response_time_sec is None and parsed_frt is not None:
                    lead.first_response_time_sec = parsed_frt
                if source_channel and (not lead.source_channel or lead.source_channel == 'ORGANIC'):
                    lead.source_channel = source_channel
                if incoming_meta:
                    merged = dict(lead.lead_metadata or {})
                    merged.update(incoming_meta)
                    lead.lead_metadata = merged

            if trigger_handoff or (lead.confidence_score is not None and lead.confidence_score < 0.85):
                lead.handoff_status = 'PERLU_DI_UP'

            lead.save()

            if user_message:
                WhatsAppMessageLog.objects.create(
                    lead=lead,
                    sender='USER',
                    message_text=user_message,
                    n8n_execution_id=n8n_execution_id,
                    timestamp=event_dt,
                )
            if ai_reply:
                WhatsAppMessageLog.objects.create(
                    lead=lead,
                    sender='AI_FLOWISE',
                    message_text=ai_reply,
                    n8n_execution_id=n8n_execution_id,
                    timestamp=event_dt,
                )

        return Response(
            {
                'ok': True,
                'created': created,
                'lead': {
                    'id': lead.id,
                    'tenant_slug': tenant.slug,
                    'phone_number': lead.phone_number,
                    'display_name': lead.display_name,
                    'funnel_status': lead.funnel_status,
                    'handoff_status': lead.handoff_status,
                    'confidence_score': lead.confidence_score,
                    'first_response_time_sec': lead.first_response_time_sec,
                    'source_channel': lead.source_channel,
                    'lead_metadata': lead.lead_metadata,
                },
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class VerifyWhatsAppClosingAPIView(APIView):
    """
    POST /api/v1/cs-wa/leads/<id>/verify-closing/
    Hanya dapat diakses oleh SPOC_ADMIN atau OWNER dari tenant yang sama (HTTP 403 lintas tenant).
    """
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]

    def post(self, request, lead_id: int, *args, **kwargs):
        lead = get_object_or_404(WhatsAppLead, pk=lead_id)
        role = get_user_role(request.user)
        user_tenant = getattr(getattr(request.user, 'profile', None), 'tenant', None)

        is_spoc = (role == 'SPOC_ADMIN') or request.user.is_superuser
        is_same_tenant_owner = (role == 'OWNER') and bool(user_tenant and user_tenant.id == lead.tenant_id)

        if not (is_spoc or is_same_tenant_owner):
            return Response(
                {'ok': False, 'error': 'Akses ditolak (HTTP 403): Hanya SPOC Admin atau Owner tenant terkait yang dapat memverifikasi closing.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        lead.funnel_status = 'CLOSING'
        lead.verified_closing_at = timezone.now()
        lead.verified_by = request.user
        lead.save()

        return Response(
            {
                'ok': True,
                'lead_id': lead.id,
                'funnel_status': lead.funnel_status,
                'verified_closing_at': lead.verified_closing_at.isoformat(),
                'verified_by': request.user.username,
            },
            status=status.HTTP_200_OK,
        )


class ResolveWhatsAppHandoffAPIView(APIView):
    """
    POST /api/v1/cs-wa/leads/<id>/resolve-handoff/
    Mengubah handoff_status dari PERLU_DI_UP menjadi RESOLVED (terisolasi multi-tenant HTTP 403).
    """
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]

    def post(self, request, lead_id: int, *args, **kwargs):
        lead = get_object_or_404(WhatsAppLead, pk=lead_id)
        if not is_internal_mdt_user(request.user):
            user_tenant = getattr(getattr(request.user, 'profile', None), 'tenant', None)
            if not user_tenant or user_tenant.id != lead.tenant_id:
                return Response(
                    {'ok': False, 'error': 'Akses ditolak (HTTP 403): Prospek ini milik tenant lain.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        lead.handoff_status = 'RESOLVED'
        lead.save()

        human_reply = str((request.data or {}).get('human_reply') or '').strip() if isinstance(request.data, dict) else ''
        if human_reply:
            WhatsAppMessageLog.objects.create(
                lead=lead,
                sender='HUMAN_AGENT',
                message_text=human_reply,
                timestamp=timezone.now(),
            )

        return Response(
            {
                'ok': True,
                'lead_id': lead.id,
                'handoff_status': lead.handoff_status,
            },
            status=status.HTTP_200_OK,
        )


class WhatsAppLeadMessagesAPIView(APIView):
    """
    GET /api/v1/cs-wa/leads/<id>/messages/
    Mengembalikan riwayat percakapan (WhatsAppMessageLog), skor confidence, dan metadata prospek.
    """
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]

    def get(self, request, lead_id: int, *args, **kwargs):
        lead = get_object_or_404(WhatsAppLead, pk=lead_id)
        if not is_internal_mdt_user(request.user):
            user_tenant = getattr(getattr(request.user, 'profile', None), 'tenant', None)
            if not user_tenant or user_tenant.id != lead.tenant_id:
                return Response(
                    {'ok': False, 'error': 'Akses ditolak (HTTP 403).'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        logs = [
            {
                'id': m.id,
                'sender': m.sender,
                'sender_label': m.get_sender_display(),
                'message_text': m.message_text,
                'n8n_execution_id': m.n8n_execution_id or '',
                'timestamp': timezone.localtime(m.timestamp).strftime('%d %b %Y %H:%M'),
            }
            for m in lead.message_logs.all()
        ]
        return Response({
            'ok': True,
            'lead': {
                'id': lead.id,
                'display_name': lead.display_name or lead.phone_number,
                'phone_number': lead.phone_number,
                'funnel_status': lead.funnel_status,
                'funnel_status_display': lead.get_funnel_status_display(),
                'handoff_status': lead.handoff_status,
                'handoff_status_display': lead.get_handoff_status_display(),
                'confidence_score': round(lead.confidence_score, 2),
                'frt_display': lead.frt_display,
                'source_channel_display': lead.source_channel_display,
                'lead_metadata': lead.lead_metadata or {},
                'verified_closing_at': (
                    timezone.localtime(lead.verified_closing_at).strftime('%d %b %Y %H:%M')
                    if lead.verified_closing_at else ''
                ),
                'verified_by': lead.verified_by.username if lead.verified_by else '',
                'is_ai_paused': lead.is_ai_paused,
                'admin_chat_confirmed': lead.admin_chat_confirmed,
            },
            'messages': logs,
        })


class SendWhatsAppManualReplyAPIView(APIView):
    """
    POST /api/v1/cs-wa/leads/<id>/send-reply/
    Admin asli mengirim balasan WhatsApp langsung dari Dashboard via WAHA `/api/sendText`,
    mencatat log `HUMAN_AGENT`, dan opsional menjeda AI + menyelesaikan handoff.
    """
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]

    def post(self, request, lead_id: int, *args, **kwargs):
        lead = get_object_or_404(WhatsAppLead, pk=lead_id)
        if not is_internal_mdt_user(request.user):
            user_tenant = getattr(getattr(request.user, 'profile', None), 'tenant', None)
            if not user_tenant or user_tenant.id != lead.tenant_id:
                return Response(
                    {'ok': False, 'error': 'Akses ditolak (HTTP 403): Prospek ini milik tenant lain.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        data = request.data if isinstance(request.data, dict) else {}
        message = str(data.get('message') or '').strip()
        if not message:
            return Response(
                {'ok': False, 'error': 'Pesan balasan tidak boleh kosong.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        message = message[:2000]
        auto_pause_ai = _parse_bool(data.get('auto_pause_ai'), default=True)
        resolve_handoff = _parse_bool(data.get('resolve_handoff'), default=False)

        wa_cfg = WhatsAppChannelConfig.objects.filter(tenant=lead.tenant).first()
        session_name = (
            (wa_cfg.wa_session_name or '').strip() if wa_cfg else ''
        ) or lead.tenant.slug
        meta = lead.lead_metadata if isinstance(lead.lead_metadata, dict) else {}
        raw_chat_id = str(meta.get('wa_chat_id') or '').strip()
        if not raw_chat_id:
            digits = re.sub(r'[^0-9]', '', lead.phone_number or '')
            if digits.startswith('0'):
                digits = '62' + digits[1:]
            raw_chat_id = f'{digits}@c.us' if digits else ''

        if not raw_chat_id:
            return Response(
                {'ok': False, 'error': 'Nomor/Chat ID WhatsApp prospek tidak valid.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        waha_url = (os.environ.get('WAHA_API_URL') or DEFAULT_WAHA_API_URL).strip()
        waha_key = (os.environ.get('WAHA_API_KEY') or '').strip()
        try:
            send_waha_text(waha_url, waha_key, session_name, raw_chat_id, message)
        except WahaDirectError as exc:
            return Response(
                {'ok': False, 'error': f'Gagal mengirim pesan via WAHA: {exc}'},
                status=status.HTTP_502_BAD_GATEWAY,
            )

        now = timezone.now()
        with transaction.atomic():
            msg_log = WhatsAppMessageLog.objects.create(
                lead=lead,
                sender='HUMAN_AGENT',
                message_text=message,
                timestamp=now,
            )
            if auto_pause_ai:
                lead.is_ai_paused = True
            if resolve_handoff:
                lead.handoff_status = 'RESOLVED'
            lead.save()

        return Response(
            {
                'ok': True,
                'lead_id': lead.id,
                'is_ai_paused': lead.is_ai_paused,
                'handoff_status': lead.handoff_status,
                'handoff_status_display': lead.get_handoff_status_display(),
                'message': {
                    'id': msg_log.id,
                    'sender': msg_log.sender,
                    'sender_label': msg_log.get_sender_display(),
                    'message_text': msg_log.message_text,
                    'timestamp': timezone.localtime(msg_log.timestamp).strftime('%d %b %Y %H:%M'),
                },
            },
            status=status.HTTP_200_OK,
        )


# ==============================================================================
# 2. CS WA FUNNEL DASHBOARD & FULL REPORT (PRINT PDF / CSV) VIEWS
# ==============================================================================

@login_required(login_url='/login/')
def cs_wa_funnel_view(request):
    """
    Halaman CS WA Funnel Dashboard (4-Stage Funnel + SLA FRT + Human Handoff + Chat Drawer).
    """
    active_tenant, accessible_tenants, is_internal, forbidden_res = _resolve_portal_tenant(request)
    if forbidden_res:
        return forbidden_res

    analytics = _build_funnel_analytics(active_tenant)

    status_filter = (request.GET.get('status') or 'ALL').strip().upper()
    source_filter = (request.GET.get('source') or 'ALL').strip().upper()
    search_q = (request.GET.get('q') or '').strip()

    leads_qs = WhatsAppLead.objects.filter(tenant=active_tenant).prefetch_related('message_logs')
    if status_filter == 'PERLU_DI_UP':
        leads_qs = leads_qs.filter(handoff_status='PERLU_DI_UP')
    elif status_filter == 'ADMIN_CONFIRMED':
        leads_qs = leads_qs.filter(admin_chat_confirmed=True)
    elif status_filter == 'BOT_PAUSED':
        leads_qs = leads_qs.filter(is_ai_paused=True)
    elif status_filter in ('MENJAWAB', 'TERTARIK', 'SANGAT_TERTARIK', 'CLOSING'):
        leads_qs = leads_qs.filter(funnel_status=status_filter)
    else:
        status_filter = 'ALL'

    if source_filter and source_filter != 'ALL':
        leads_qs = leads_qs.filter(source_channel=source_filter)

    if search_q:
        leads_qs = leads_qs.filter(
            Q(display_name__icontains=search_q) | Q(phone_number__icontains=search_q)
        )

    leads = list(leads_qs.order_by('-updated_at', '-id'))
    for lead in leads:
        meta = lead.lead_metadata if isinstance(lead.lead_metadata, dict) else {}
        summary_parts = []
        for k, v in list(meta.items())[:3]:
            val_str = 'Ya' if v is True else ('Tidak' if v is False else str(v))
            summary_parts.append(f"{k.replace('_', ' ').title()}: {val_str}")
        lead.metadata_preview_items = summary_parts

    filter_tabs = [
        ('ALL', 'Semua', analytics['total_leads']),
        ('ADMIN_CONFIRMED', 'Minta Chat Admin', analytics['counts']['ADMIN_CONFIRMED']),
        ('BOT_PAUSED', 'Bot Dijeda', analytics['counts']['BOT_PAUSED']),
        ('PERLU_DI_UP', 'Perlu Di-Up', analytics['counts']['PERLU_DI_UP']),
        ('MENJAWAB', 'Menjawab', analytics['counts']['MENJAWAB']),
        ('TERTARIK', 'Tertarik', analytics['counts']['TERTARIK']),
        ('SANGAT_TERTARIK', 'Sangat Tertarik', analytics['counts']['SANGAT_TERTARIK']),
        ('CLOSING', 'Closing', analytics['counts']['CLOSING']),
    ]

    role = get_user_role(request.user)
    can_verify_closing = role in ('SPOC_ADMIN', 'OWNER') or request.user.is_superuser

    wa_cfg = WhatsAppChannelConfig.objects.filter(tenant=active_tenant).first() if active_tenant else None
    can_configure_wa = active_tenant and (
        is_internal or (role == 'OWNER' and user_tenant_active(request, active_tenant))
    )
    n8n_workflow_ready, n8n_missing_fields, n8n_warning_message = (
        validate_wa_channel_config_for_n8n(active_tenant, wa_cfg)
        if active_tenant
        else (False, ['whatsapp_number', 'flowise_chatflow_id'], '')
    )
    n8n_api_configured = is_n8n_api_configured()

    context = {
        'active_tenant': active_tenant,
        'accessible_tenants': accessible_tenants,
        'is_internal': is_internal,
        'user_role': role,
        'can_verify_closing': can_verify_closing,
        'can_configure_wa': can_configure_wa,
        'analytics': analytics,
        'leads': leads,
        'filter_tabs': filter_tabs,
        'status_filter': status_filter,
        'source_filter': source_filter,
        'search_q': search_q,
        'source_choices': WhatsAppLead.SOURCE_CHANNEL_CHOICES,
        'wa_cfg': wa_cfg,
        'wa_cfg_choices': WhatsAppChannelConfig.GATEWAY_CHOICES,
        'n8n_workflow_ready': n8n_workflow_ready,
        'n8n_missing_fields': n8n_missing_fields,
        'n8n_warning_message': n8n_warning_message,
        'n8n_api_configured': n8n_api_configured,
    }
    return render(request, 'portal/cs_wa_funnel.html', context)


def user_tenant_active(request, tenant: Tenant) -> bool:
    """Owner hanya dapat konfigurasi WA tenant yang terikat pada profilnya."""
    profile = getattr(request.user, 'profile', None)
    user_tenant = getattr(profile, 'tenant', None)
    return bool(user_tenant and user_tenant.id == tenant.id)


@login_required(login_url='/login/')
def update_cs_wa_channel_config_view(request):
    """
    POST /dashboard/cs-wa/config/ — simpan konfigurasi gateway WA & AI CS per tenant.
    Hanya SPOC_ADMIN / TECH_LEAD (lintas tenant) atau OWNER tenant terkait (isolasi 403).
    """
    active_tenant, _, is_internal, forbidden_res = _resolve_portal_tenant(request)
    if forbidden_res:
        return forbidden_res
    if not active_tenant:
        return HttpResponseForbidden('Tidak ada tenant aktif untuk dikkonfigurasi.')

    role = get_user_role(request.user)
    if not is_internal and not (role == 'OWNER' and user_tenant_active(request, active_tenant)):
        return HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Hanya SPOC/TECH Admin atau Owner tenant terkait yang dapat menyimpan konfigurasi.'
        )

    wa_cfg, _ = WhatsAppChannelConfig.objects.update_or_create(tenant=active_tenant)
    wa_cfg.whatsapp_number = normalize_wa_e164(request.POST.get('whatsapp_number', ''))
    wa_cfg.wa_gateway_provider = request.POST.get('wa_gateway_provider', 'WAHA')
    wa_cfg.wa_session_name = request.POST.get('wa_session_name', '').strip()
    wa_cfg.flowise_api_url = request.POST.get('flowise_api_url', '').strip()
    wa_cfg.flowise_chatflow_id = request.POST.get('flowise_chatflow_id', '').strip()
    wa_cfg.handoff_notify_number = normalize_wa_e164(request.POST.get('handoff_notify_number', ''))
    wa_cfg.is_ai_active = request.POST.get('is_ai_active') in ('on', '1', 'true', 'True')
    wa_cfg.save()

    from django.shortcuts import redirect as _redirect
    return _redirect(request.META.get('HTTP_REFERER') or f'/dashboard/cs-wa-funnel/?tenant={active_tenant.slug}')


@login_required(login_url='/login/')
def download_n8n_workflow_view(request):
    """
    GET /dashboard/cs-wa-funnel/n8n-workflow/download/ — menghasilkan dan mengunduh file
    n8n Workflow JSON valid yang sudah otomatis terisi kredensial tenant, Flowise Chatflow ID,
    sesi WAHA/Evolution, dan HMAC-SHA256 signing.
    Menjaga isolasi RBAC ketat (HTTP 403 untuk lintas tenant).
    """
    active_tenant, _, is_internal, forbidden_res = _resolve_portal_tenant(request)
    if forbidden_res:
        return forbidden_res
    if not active_tenant:
        return HttpResponseForbidden('Tidak ada tenant aktif.')

    role = get_user_role(request.user)
    if not is_internal and not (role == 'OWNER' and user_tenant_active(request, active_tenant)):
        return HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Hanya SPOC/TECH Admin atau Owner tenant terkait yang dapat mengunduh workflow n8n.'
        )

    wa_cfg = WhatsAppChannelConfig.objects.filter(tenant=active_tenant).first()
    is_ready, _, warning_msg = validate_wa_channel_config_for_n8n(active_tenant, wa_cfg)
    if not is_ready:
        messages.warning(request, warning_msg)
        return redirect(f'/dashboard/cs-wa-funnel/?tenant={active_tenant.slug}')

    workflow = build_tenant_n8n_workflow(active_tenant, wa_cfg)
    payload_str = json.dumps(workflow, indent=2, ensure_ascii=False)
    response = HttpResponse(payload_str, content_type='application/json; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="n8n_wa_cs_{active_tenant.slug}.json"'
    return response


@login_required(login_url='/login/')
@require_POST
def deploy_n8n_workflow_view(request):
    """
    POST /dashboard/cs-wa-funnel/n8n-workflow/deploy/ — push langsung workflow JSON tenant
    ke n8n REST API (`POST /api/v1/workflows`) bila `N8N_API_URL` dan `N8N_API_KEY` terisi.
    Menjaga isolasi RBAC ketat (HTTP 403 untuk lintas tenant).
    """
    active_tenant, _, is_internal, forbidden_res = _resolve_portal_tenant(request)
    if forbidden_res:
        return forbidden_res
    if not active_tenant:
        return HttpResponseForbidden('Tidak ada tenant aktif.')

    role = get_user_role(request.user)
    if not is_internal and not (role == 'OWNER' and user_tenant_active(request, active_tenant)):
        return HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Hanya SPOC/TECH Admin atau Owner tenant terkait yang dapat men-deploy workflow n8n.'
        )

    if not is_n8n_api_configured():
        messages.error(
            request,
            'Fitur Deploy Otomatis ke n8n belum aktif: isi N8N_API_URL dan N8N_API_KEY di .env server.',
        )
        return redirect(f'/dashboard/cs-wa-funnel/?tenant={active_tenant.slug}')

    wa_cfg = WhatsAppChannelConfig.objects.filter(tenant=active_tenant).first()
    is_ready, _, warning_msg = validate_wa_channel_config_for_n8n(active_tenant, wa_cfg)
    if not is_ready:
        messages.warning(request, warning_msg)
        return redirect(f'/dashboard/cs-wa-funnel/?tenant={active_tenant.slug}')

    workflow = build_tenant_n8n_workflow(active_tenant, wa_cfg)
    try:
        result = deploy_workflow_to_n8n(workflow)
        wf_id = result.get('id') or '-'
        messages.success(
            request,
            f'Workflow n8n untuk {active_tenant.company_name} berhasil di-deploy ke n8n (ID: {wf_id}).',
        )
    except N8nDeployError as exc:
        messages.error(request, f'Gagal deploy workflow ke n8n: {exc}')

    return redirect(f'/dashboard/cs-wa-funnel/?tenant={active_tenant.slug}')


@login_required(login_url='/login/')
def test_simulation_webhook_view(request):
    """
    POST /dashboard/cs-wa/test-simulation/ — menembakkan payload simulasi ke
    /api/v1/cs-wa/webhooks/n8n-sync/ dengan HMAC-SHA256 yang benar agar kartu
    funnel, FRT, dan jam malam ter-update real-time tanpa menunggu n8n.
    """
    active_tenant, _, is_internal, forbidden_res = _resolve_portal_tenant(request)
    if forbidden_res:
        return forbidden_res
    if not active_tenant:
        return HttpResponseForbidden('Tidak ada tenant aktif.')

    role = get_user_role(request.user)
    if not is_internal and not (role == 'OWNER' and user_tenant_active(request, active_tenant)):
        return HttpResponseForbidden(
            'Akses ditolak (HTTP 403): Hanya SPOC/TECH Admin atau Owner tenant terkait yang dapat menjalankannya.'
        )

    wa_cfg = WhatsAppChannelConfig.objects.filter(tenant=active_tenant).first()
    secret = (active_tenant.webhook_secret or (wa_cfg.webhook_secret if wa_cfg else '') or '').strip()
    if not secret:
        # Jika belum ada secret, pakai api_key sebagai fallback (untuk dev)
        secret = active_tenant.api_key or 'test-secret-fallback'

    payload = {
        'phone_number': '6281234567890',
        'display_name': 'Simulasi Webhook',
        'user_message': 'Halo, saya ingin tanya tentang layanan/produk Anda.',
        'ai_reply': 'Terima kasih! Kami akan membantu Anda. Ada yang bisa kami bantu lagi?',
        'funnel_status': 'MENJAWAB',
        'confidence_score': 0.92,
        'first_response_time_sec': 8,
        'source_channel': 'ORGANIC',
        'lead_metadata': {'simulasi': True, 'sumber': 'dashboard_test'},
    }
    raw_body = json.dumps(payload, separators=(',', ':')).encode('utf-8')
    sig = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()

    from django.test import Client as TestClient
    tc = TestClient()
    resp = tc.post(
        '/api/v1/cs-wa/webhooks/n8n-sync/',
        data=raw_body,
        content_type='application/json',
        HTTP_X_TENANT_SLUG=active_tenant.slug,
        HTTP_X_MDT_SIGNATURE=sig,
    )
    status_code = resp.status_code
    ok = status_code in (200, 201)
    message = 'Simulasi berhasil: prospek baru atau ter-update masuk ke funnel.' if ok else f'Simulasi gagal (HTTP {status_code}).'
    context = {
        'active_tenant': active_tenant,
        'accessible_tenants': [active_tenant],
        'is_internal': is_internal,
        'user_role': role,
        'analytics': _build_funnel_analytics(active_tenant),
        'leads': [],
        'filter_tabs': [],
        'status_filter': 'ALL',
        'source_filter': 'ALL',
        'search_q': '',
        'source_choices': WhatsAppLead.SOURCE_CHANNEL_CHOICES,
        'wa_cfg': wa_cfg,
        'wa_cfg_choices': WhatsAppChannelConfig.GATEWAY_CHOICES,
        'simulation_ok': ok,
        'simulation_message': message,
        'simulation_status_code': status_code,
    }
    return render(request, 'portal/cs_wa_funnel.html', context)


@login_required(login_url='/login/')
def cs_wa_report_print_view(request):
    """
    Laporan Full Report Riset & Inovasi CS WA (Print-Ready A4 PDF) per Tenant.
    """
    active_tenant, _, is_internal, forbidden_res = _resolve_portal_tenant(request)
    if forbidden_res:
        return forbidden_res

    analytics = _build_funnel_analytics(active_tenant)
    leads = WhatsAppLead.objects.filter(tenant=active_tenant).order_by('-updated_at', '-id')[:50]

    context = {
        'tenant': active_tenant,
        'analytics': analytics,
        'leads': leads,
        'generated_at': timezone.localtime(timezone.now()),
        'is_internal': is_internal,
    }
    return render(request, 'portal/cs_wa_report_print.html', context)


@login_required(login_url='/login/')
def cs_wa_report_csv_view(request):
    """
    Export Full Report CS WA Funnel & Riset ke CSV (UTF-8 BOM untuk Excel).
    """
    active_tenant, _, _, forbidden_res = _resolve_portal_tenant(request)
    if forbidden_res:
        return forbidden_res

    analytics = _build_funnel_analytics(active_tenant)
    leads = WhatsAppLead.objects.filter(tenant=active_tenant).order_by('-updated_at', '-id')

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="cs_wa_funnel_report_{active_tenant.slug}.csv"'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(['LAPORAN RISET & INOVASI CS WHATSAPP AI (4-STAGE FUNNEL)', active_tenant.company_name])
    writer.writerow(['Total Prospek', analytics['total_leads']])
    writer.writerow(['Menjawab', analytics['counts']['MENJAWAB'], f"{analytics['conversion_rates']['menjawab_pct']}%"])
    writer.writerow(['Tertarik', analytics['counts']['TERTARIK'], f"{analytics['conversion_rates']['tertarik_pct']}%"])
    writer.writerow(['Sangat Tertarik', analytics['counts']['SANGAT_TERTARIK'], f"{analytics['conversion_rates']['sangat_tertarik_pct']}%"])
    writer.writerow(['Closing', analytics['counts']['CLOSING'], f"{analytics['conversion_rates']['closing_pct']}%"])
    writer.writerow(['Rata-rata FRT', analytics['avg_frt_display'], f"SLA < 120 dtk: {analytics['sla_compliance_pct']}%"])
    writer.writerow(['Antrean Perlu Di-Up', analytics['counts']['PERLU_DI_UP']])
    writer.writerow(['Chat Jam Malam (18:00-06:00)', analytics['night_messages'], f"{analytics['night_share_pct']}%"])
    writer.writerow([])
    writer.writerow([
        'ID', 'Nama', 'Nomor WA', 'Sumber Kanal', 'Status Funnel',
        'Status Handoff', 'Confidence Score', 'FRT (detik)', 'Metadata', 'Closing Verified At',
    ])
    for lead in leads:
        writer.writerow([
            lead.id,
            lead.display_name or '-',
            lead.phone_number,
            lead.source_channel,
            lead.get_funnel_status_display(),
            lead.get_handoff_status_display(),
            f"{lead.confidence_score:.2f}",
            lead.first_response_time_sec if lead.first_response_time_sec is not None else '',
            json.dumps(lead.lead_metadata or {}, ensure_ascii=False),
            timezone.localtime(lead.verified_closing_at).strftime('%Y-%m-%d %H:%M') if lead.verified_closing_at else '',
        ])
    return response


# ==============================================================================
# DIRECT WAHA -> DJANGO -> FLOWISE -> WAHA ENGINE & BOT KILL SWITCHES (TANPA n8n)
# ==============================================================================

@method_decorator(csrf_exempt, name='dispatch')
class WahaDirectWebhookAPIView(APIView):
    """
    POST /api/v1/cs-wa/waha-direct/<tenant_slug>/
    Menerima webhook `message` langsung dari WAHA tanpa perlu perantara n8n.
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request, tenant_slug: str, *args, **kwargs):
        tenant = Tenant.objects.filter(slug=tenant_slug, is_active=True).first()
        if tenant is None:
            return Response(
                {'ok': False, 'error': f'Tenant `{tenant_slug}` tidak ditemukan.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        raw_event = request.data if isinstance(request.data, dict) else {}
        result = process_direct_waha_event(tenant, raw_event)
        return Response(result, status=status.HTTP_200_OK)


class ToggleWhatsAppLeadAIAPIView(APIView):
    """
    POST /api/v1/cs-wa/leads/<lead_id>/toggle-ai/
    Menjeda atau mengaktifkan kembali Bot AI untuk 1 sesi prospek tertentu.
    Menjaga isolasi RBAC multi-tenant ketat (HTTP 403).
    """
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]

    def post(self, request, lead_id: int, *args, **kwargs):
        ensure_seed_data_guarded()
        lead = get_object_or_404(WhatsAppLead.objects.select_related('tenant'), pk=lead_id)
        is_internal = is_internal_mdt_user(request.user)
        if not is_internal:
            profile = getattr(request.user, 'profile', None)
            user_tenant = getattr(profile, 'tenant', None)
            if not user_tenant or user_tenant.id != lead.tenant_id:
                return Response(
                    {'error': 'Akses ditolak (HTTP 403): Tidak dapat mengubah status bot tenant lain.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        data = request.data if isinstance(request.data, dict) else {}
        if 'paused' in data:
            lead.is_ai_paused = _parse_bool(data.get('paused'), default=not lead.is_ai_paused)
        else:
            lead.is_ai_paused = not lead.is_ai_paused

        # Jika admin mengaktifkan bot kembali, tandai handoff selesai bila sebelumnya PERLU_DI_UP
        if not lead.is_ai_paused and lead.handoff_status == 'PERLU_DI_UP':
            lead.handoff_status = 'RESOLVED'
        lead.save(update_fields=['is_ai_paused', 'handoff_status', 'updated_at'])

        return Response(
            {
                'ok': True,
                'lead_id': lead.id,
                'is_ai_paused': lead.is_ai_paused,
                'admin_chat_confirmed': lead.admin_chat_confirmed,
                'handoff_status': lead.handoff_status,
                'handoff_status_display': lead.get_handoff_status_display(),
            },
            status=status.HTTP_200_OK,
        )


@login_required(login_url='/login/')
@require_POST
def bind_waha_direct_view(request):
    """
    POST /dashboard/cs-wa-funnel/waha-direct-bind/
    1-klik menghubungkan sesi WAHA tenant LANGSUNG ke web app Django (tanpa n8n).
    """
    active_tenant, _, is_internal, forbidden_res = _resolve_portal_tenant(request)
    if forbidden_res:
        return forbidden_res
    if not active_tenant:
        return HttpResponseForbidden('Tidak ada tenant aktif.')

    role = get_user_role(request.user)
    if not is_internal and not (role == 'OWNER' and user_tenant_active(request, active_tenant)):
        return HttpResponseForbidden('Akses ditolak (HTTP 403).')

    wa_cfg = WhatsAppChannelConfig.objects.filter(tenant=active_tenant).first()
    is_ready, _, warning_msg = validate_wa_channel_config_for_n8n(active_tenant, wa_cfg)
    if not is_ready:
        messages.warning(request, warning_msg)
        return redirect(f'/dashboard/cs-wa-funnel/?tenant={active_tenant.slug}')

    try:
        res = bind_waha_direct_webhook(active_tenant, wa_cfg)
        messages.success(
            request,
            f'Mode Langsung AKTIF! Sesi WAHA `{res["session"]}` kini langsung terhubung ke '
            f'{res["webhook_url"]} (tanpa perlu n8n).',
        )
    except WahaDirectError as exc:
        messages.error(request, f'Gagal menghubungkan WAHA langsung ke portal: {exc}')

    return redirect(f'/dashboard/cs-wa-funnel/?tenant={active_tenant.slug}')


@login_required(login_url='/login/')
@require_POST
def toggle_global_bot_view(request):
    """
    POST /dashboard/cs-wa-funnel/bot-control/global/
    Saklar kendali massal dari web dashboard:
    - action=stop_all  -> matikan AI global (is_ai_active=False) + jeda semua sesi prospek
    - action=start_all -> aktifkan AI global (is_ai_active=True) + aktifkan semua sesi prospek
    """
    active_tenant, _, is_internal, forbidden_res = _resolve_portal_tenant(request)
    if forbidden_res:
        return forbidden_res
    if not active_tenant:
        return HttpResponseForbidden('Tidak ada tenant aktif.')

    role = get_user_role(request.user)
    if not is_internal and not (role == 'OWNER' and user_tenant_active(request, active_tenant)):
        return HttpResponseForbidden('Akses ditolak (HTTP 403).')

    action = (request.POST.get('action') or 'stop_all').strip().lower()
    wa_cfg, _ = WhatsAppChannelConfig.objects.get_or_create(
        tenant=active_tenant,
        defaults={'wa_session_name': active_tenant.slug, 'is_ai_active': True},
    )

    if action == 'stop_all':
        wa_cfg.is_ai_active = False
        wa_cfg.save(update_fields=['is_ai_active', 'updated_at'])
        affected = WhatsAppLead.objects.filter(tenant=active_tenant).update(is_ai_paused=True)
        messages.warning(
            request,
            f'Semua Bot AI untuk {active_tenant.company_name} DIHENTIKAN ({affected} sesi dijeda). '
            'Admin asli dapat membalas chat tanpa gangguan bot.',
        )
    else:
        wa_cfg.is_ai_active = True
        wa_cfg.save(update_fields=['is_ai_active', 'updated_at'])
        affected = WhatsAppLead.objects.filter(tenant=active_tenant).update(is_ai_paused=False)
        messages.success(
            request,
            f'Semua Bot AI untuk {active_tenant.company_name} DIAKTIFKAN KEMBALI ({affected} sesi aktif).',
        )

    return redirect(f'/dashboard/cs-wa-funnel/?tenant={active_tenant.slug}')
