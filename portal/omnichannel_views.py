import hmac
import os
import uuid
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    KnowledgeBaseEmbedding,
    OmnichannelCSConfig,
    OmnichannelChatSession,
    Tenant,
)
from .permissions import IsAuthenticatedTenantOrMDTStaff, is_internal_mdt_user
from .demo_guard import ensure_seed_data_guarded, block_if_production
from .serializers import OmnichannelCSConfigSerializer, OmnichannelChatSessionSerializer


CHANNEL_ORDER = ['WHATSAPP', 'TELEGRAM', 'INSTAGRAM', 'SHOPEE', 'TOKOPEDIA', 'TIKTOK', 'WEB_WIDGET']

CHANNEL_ALIASES = {
    'WHATSAPP': 'WHATSAPP',
    'WA': 'WHATSAPP',
    'WHATSAPP_BUSINESS': 'WHATSAPP',
    'TELEGRAM': 'TELEGRAM',
    'TG': 'TELEGRAM',
    'INSTAGRAM': 'INSTAGRAM',
    'IG': 'INSTAGRAM',
    'IG_DM': 'INSTAGRAM',
    'SHOPEE': 'SHOPEE',
    'SHOPEE_CHAT': 'SHOPEE',
    'TOKOPEDIA': 'TOKOPEDIA',
    'TOKPED': 'TOKOPEDIA',
    'TIKTOK': 'TIKTOK',
    'TIKTOK_SHOP': 'TIKTOK',
    'TIKTOK_DM': 'TIKTOK',
    'WEB_WIDGET': 'WEB_WIDGET',
    'WEBWIDGET': 'WEB_WIDGET',
    'WIDGET': 'WEB_WIDGET',
}

STATUS_ALIASES = {
    'ONGOING': 'ONGOING',
    'SEDANG_BERLANGSUNG': 'ONGOING',
    'OPEN': 'ONGOING',
    'ACTIVE': 'ONGOING',
    'IN_PROGRESS': 'ONGOING',
    'COMPLETED': 'COMPLETED',
    'SUDAH_BERLANGSUNG': 'COMPLETED',
    'DONE': 'COMPLETED',
    'CLOSED': 'COMPLETED',
    'RESOLVED': 'COMPLETED',
    'FINISHED': 'COMPLETED',
}

DEFAULT_FOLLOW_UP_KEYWORDS = [
    'komplain', 'kecewa', 'refund', 'batal', 'dokter',
    'jadwal', 'promo', 'cicilan', 'upsell', 'reschedule', 'manusia', 'admin',
]


def normalize_channel(raw: str) -> str:
    cleaned = (raw or '').strip().upper().replace('-', '_').replace(' ', '_')
    return CHANNEL_ALIASES.get(cleaned, '')


def normalize_session_status(raw: str) -> str:
    cleaned = (raw or '').strip().upper().replace('-', '_').replace(' ', '_')
    return STATUS_ALIASES.get(cleaned, '')


def _parse_bool_flag(val):
    if val is None:
        return None, True
    if isinstance(val, bool):
        return val, True
    if isinstance(val, (int, float)) and val in (0, 1):
        return bool(val), True
    if isinstance(val, str):
        lowered = val.strip().lower()
        if lowered in ('true', '1', 'yes', 'ya', 'on'):
            return True, True
        if lowered in ('false', '0', 'no', 'tidak', 'off', ''):
            return False, True
    return None, False


def _resolve_strict_active_tenant(request):
    """
    Wrapper ketat atas _resolve_active_tenant untuk aksi POST Omnichannel:
    - OWNER wajib memiliki profile.tenant dan dilarang memalsukan tenant_slug / ?tenant=.
    - Internal MDT staff dapat memilih tenant lewat ?tenant= atau POST tenant_slug.
    """
    from .views import _resolve_active_tenant

    active_tenant, accessible_tenants, is_internal = _resolve_active_tenant(request)
    if not is_internal:
        profile = getattr(request.user, 'profile', None)
        if not profile or not profile.tenant:
            return None, accessible_tenants, False, HttpResponseForbidden(
                'Akses ditolak: akun Anda belum terikat ke tenant aktif.'
            )
        tampered_slug = (request.POST.get('tenant_slug') or request.GET.get('tenant') or '').strip()
        if tampered_slug and tampered_slug != profile.tenant.slug:
            return None, accessible_tenants, False, HttpResponseForbidden(
                'Akses ditolak: Owner hanya dapat mengelola tenant miliknya sendiri.'
            )
    return active_tenant, accessible_tenants, is_internal, None


def compute_omnichannel_audit_counts(tenant) -> dict:
    agg = OmnichannelChatSession.objects.filter(tenant=tenant).aggregate(
        total=Count('id'),
        ongoing=Count('id', filter=Q(status='ONGOING')),
        completed=Count('id', filter=Q(status='COMPLETED')),
        needs_follow_up=Count('id', filter=Q(needs_follow_up=True, follow_up_resolved=False)),
        follow_up_resolved=Count('id', filter=Q(follow_up_resolved=True)),
    )
    return {
        'total': agg['total'] or 0,
        'ongoing': agg['ongoing'] or 0,
        'completed': agg['completed'] or 0,
        'needs_follow_up': agg['needs_follow_up'] or 0,
        'follow_up_resolved': agg['follow_up_resolved'] or 0,
    }


def _extract_webhook_token(request) -> str:
    direct = (request.headers.get('X-MDT-Webhook-Token') or '').strip()
    if direct:
        return direct
    auth_header = (request.headers.get('Authorization') or '').strip()
    if auth_header.lower().startswith('bearer '):
        return auth_header[7:].strip()
    return ''


def _resolve_expected_webhook_secret(config) -> str:
    if config and (config.webhook_secret or '').strip():
        return config.webhook_secret.strip()

    configured = (getattr(settings, 'OMNICHANNEL_WEBHOOK_SECRET', '') or '').strip()
    dev_fallback = getattr(settings, 'OMNICHANNEL_DEV_WEBHOOK_FALLBACK', 'mdt-dev-omnichannel-webhook-secret')
    env_secret = os.environ.get('MDT_OMNICHANNEL_WEBHOOK_SECRET', '').strip()

    # Fail-closed when DEBUG=False (even under @override_settings(DEBUG=False) in tests)
    if not settings.DEBUG and configured == dev_fallback and env_secret != dev_fallback:
        return ''
    return configured


def _verify_webhook_token(token: str, config) -> bool:
    expected = _resolve_expected_webhook_secret(config)
    if not token or not expected:
        return False
    return hmac.compare_digest(token.encode('utf-8'), expected.encode('utf-8'))


def _detect_follow_up_keyword(message: str, config) -> str:
    raw_kw = (config.follow_up_keywords if config and config.follow_up_keywords else '') or ''
    keywords = [k.strip().lower() for k in raw_kw.split(',') if k.strip()] or DEFAULT_FOLLOW_UP_KEYWORDS
    lowered = (message or '').lower()
    for kw in keywords:
        if kw in lowered:
            return kw
    return ''


def _generate_local_ai_reply(tenant, config, message: str, needs_follow_up: bool) -> tuple[str, bool]:
    """
    Generator balasan AI CS lokal berbasis Business DNA & KnowledgeBaseEmbedding
    tanpa membutuhkan API key eksternal.
    """
    if config and config.auto_reply_mode == 'HUMAN_ONLY':
        return '', False

    if needs_follow_up:
        fallback = (config.fallback_message if config and config.fallback_message else '').strip()
        target = (config.escalation_target if config and config.escalation_target else 'Tim SPOC / Admin Klinik').strip()
        if fallback:
            return fallback, True
        return (
            f"Terima kasih telah menghubungi {tenant.company_name}. Pesan Kakak kami teruskan "
            f"ke {target} untuk tindak lanjut prioritas."
        ), True

    lowered = (message or '').lower()
    best_answer = ''
    for kb in KnowledgeBaseEmbedding.objects.filter(tenant=tenant):
        words = [w for w in kb.question_pattern.lower().split() if len(w) >= 4]
        if words and any(w in lowered for w in words):
            best_answer = kb.approved_answer
            break

    if best_answer:
        return best_answer, True

    greeting = (config.greeting_message if config and config.greeting_message else '').strip()
    if greeting:
        return (
            f"{greeting} (AI Copilot {tenant.company_name} - nada {tenant.brand_voice}). "
            f"Boleh kami bantu jadwalkan konsultasi atau informasi layanan?"
        ), True

    return (
        f"Halo Kak! Terima kasih telah menghubungi {tenant.company_name} melalui channel "
        f"{config.get_channel_display() if config else 'Omnichannel'}. Ada layanan yang ingin kami bantu hari ini?"
    ), True


def ingest_omnichannel_event(
    *,
    tenant: Tenant,
    channel: str,
    external_session_id: str,
    message: str,
    customer_name: str = '',
    customer_handle: str = '',
    sender_role: str = 'CUSTOMER',
    ai_reply: str = '',
    status_value: str = '',
    needs_follow_up=None,
    follow_up_reason: str = '',
    ai_summary: str = '',
    ai_handled=None,
    event_dt=None,
    source: str = 'WEBHOOK',
):
    now_dt = event_dt or timezone.now()
    config = OmnichannelCSConfig.objects.filter(tenant=tenant, channel=channel).first()

    with transaction.atomic():
        session = (
            OmnichannelChatSession.objects.select_for_update()
            .filter(tenant=tenant, channel=channel, external_session_id=external_session_id)
            .first()
        )
        created = session is None
        if created:
            session = OmnichannelChatSession(
                tenant=tenant,
                config=config,
                channel=channel,
                external_session_id=external_session_id,
                customer_name=(customer_name or 'Pelanggan').strip()[:120],
                customer_handle=(customer_handle or '').strip()[:120],
                status=status_value or 'ONGOING',
                source=source,
                started_at=now_dt,
                last_message_at=now_dt,
            )
        else:
            if config and not session.config_id:
                session.config = config
            if customer_name:
                session.customer_name = customer_name.strip()[:120]
            if customer_handle:
                session.customer_handle = customer_handle.strip()[:120]
            if status_value:
                session.status = status_value
            session.last_message_at = now_dt

        if session.status == 'COMPLETED':
            if not session.ended_at:
                session.ended_at = now_dt
        else:
            session.ended_at = None

        transcript = list(session.transcript_json or [])
        iso_ts = now_dt.isoformat()
        role_clean = (sender_role or 'CUSTOMER').strip().upper()[:20]
        transcript.append({
            'role': role_clean,
            'sender': (customer_name or 'Pelanggan').strip()[:120] if role_clean == 'CUSTOMER' else role_clean,
            'text': message,
            'timestamp': iso_ts,
            'ai_generated': False,
        })
        if ai_reply:
            transcript.append({
                'role': 'AI',
                'sender': f"AI CS {config.get_channel_display()}" if config else 'AI CS',
                'text': ai_reply,
                'timestamp': iso_ts,
                'ai_generated': True,
            })

        session.transcript_json = transcript
        session.message_count = len(transcript)
        session.last_message_preview = (ai_reply or message)[:255]

        if needs_follow_up is True:
            session.needs_follow_up = True
            session.follow_up_resolved = False
        elif needs_follow_up is False:
            session.needs_follow_up = False
        else:
            matched_kw = _detect_follow_up_keyword(message, config)
            if matched_kw:
                session.needs_follow_up = True
                session.follow_up_resolved = False
                if not follow_up_reason:
                    follow_up_reason = f"Terdeteksi keyword follow-up: '{matched_kw}'"

        if follow_up_reason:
            session.follow_up_reason = follow_up_reason.strip()[:255]
        if ai_summary:
            session.ai_summary = ai_summary.strip()
        if ai_handled is not None:
            session.ai_handled = bool(ai_handled)
        elif ai_reply:
            session.ai_handled = True

        session.save()

    return session, created


def build_omnichannel_dashboard_context(request, active_tenant: Tenant) -> dict:
    existing_configs = {
        cfg.channel: cfg
        for cfg in OmnichannelCSConfig.objects.filter(tenant=active_tenant)
    }
    ordered_configs = []
    for ch in CHANNEL_ORDER:
        if ch in existing_configs:
            ordered_configs.append(existing_configs[ch])
        else:
            ordered_configs.append(OmnichannelCSConfig(
                tenant=active_tenant,
                channel=ch,
                is_enabled=False,
                auto_reply_mode='AI_AUTO',
            ))

    omni_channel_filter = (request.GET.get('omni_channel') or '').strip().upper()
    omni_status_filter = (request.GET.get('omni_status') or '').strip().upper()
    omni_followup_filter = (request.GET.get('omni_followup') or '').strip().lower()
    omni_search = (request.GET.get('omni_q') or '').strip()

    sessions_qs = OmnichannelChatSession.objects.filter(tenant=active_tenant).select_related('config')
    if omni_channel_filter in CHANNEL_ORDER:
        sessions_qs = sessions_qs.filter(channel=omni_channel_filter)
    else:
        omni_channel_filter = ''

    if omni_status_filter in ('ONGOING', 'COMPLETED'):
        sessions_qs = sessions_qs.filter(status=omni_status_filter)
    else:
        omni_status_filter = ''

    if omni_followup_filter == 'needs':
        sessions_qs = sessions_qs.filter(needs_follow_up=True, follow_up_resolved=False)
    elif omni_followup_filter == 'resolved':
        sessions_qs = sessions_qs.filter(follow_up_resolved=True)
    elif omni_followup_filter == 'none':
        sessions_qs = sessions_qs.filter(needs_follow_up=False)
    else:
        omni_followup_filter = ''

    if omni_search:
        sessions_qs = sessions_qs.filter(
            Q(customer_name__icontains=omni_search)
            | Q(customer_handle__icontains=omni_search)
            | Q(external_session_id__icontains=omni_search)
            | Q(last_message_preview__icontains=omni_search)
            | Q(ai_summary__icontains=omni_search)
            | Q(follow_up_reason__icontains=omni_search)
        )

    sessions_qs = sessions_qs.order_by('-needs_follow_up', 'follow_up_resolved', '-last_message_at', '-id')
    audit_counts = compute_omnichannel_audit_counts(active_tenant)

    return {
        'omnichannel_configs': ordered_configs,
        'omnichannel_enabled_count': sum(1 for c in ordered_configs if c.is_enabled),
        'omnichannel_sessions': sessions_qs,
        'omnichannel_counts': audit_counts,
        'omni_channel_filter': omni_channel_filter,
        'omni_status_filter': omni_status_filter,
        'omni_followup_filter': omni_followup_filter,
        'omni_search': omni_search,
        'omnichannel_channel_choices': OmnichannelCSConfig.CHANNEL_CHOICES,
        'omnichannel_mode_choices': OmnichannelCSConfig.AUTO_REPLY_MODE_CHOICES,
        'omnichannel_status_choices': OmnichannelChatSession.STATUS_CHOICES,
        'omnichannel_webhook_url': '/api/v1/omnichannel/webhook/',
    }


@login_required(login_url='/login/')
@require_POST
def update_omnichannel_config_view(request):
    active_tenant, _, is_internal, forbidden_res = _resolve_strict_active_tenant(request)
    if forbidden_res:
        return forbidden_res

    config_id = (request.POST.get('config_id') or '').strip()
    channel = normalize_channel(request.POST.get('channel', ''))

    if config_id:
        existing = get_object_or_404(OmnichannelCSConfig, pk=config_id)
        if not is_internal and existing.tenant_id != active_tenant.id:
            return HttpResponseForbidden('Akses ditolak: konfigurasi channel milik tenant lain.')
        if is_internal and not (request.POST.get('tenant_slug') or '').strip():
            active_tenant = existing.tenant
        elif existing.tenant_id != active_tenant.id:
            return HttpResponseForbidden('Akses ditolak: config_id tidak sesuai dengan tenant aktif.')
        if not channel:
            channel = existing.channel

    if channel not in CHANNEL_ORDER:
        messages.error(request, 'Channel Omnichannel tidak valid.')
        return redirect(f"/dashboard/?tenant={active_tenant.slug}#omnichannel-cs")

    is_enabled = request.POST.get('is_enabled') in ('on', 'true', '1', 'yes')
    auto_reply_mode = (request.POST.get('auto_reply_mode') or 'AI_AUTO').strip()
    if auto_reply_mode not in dict(OmnichannelCSConfig.AUTO_REPLY_MODE_CHOICES):
        auto_reply_mode = 'AI_AUTO'

    use_business_dna = request.POST.get('use_business_dna') in ('on', 'true', '1', 'yes')
    try:
        sla_target = max(0.5, float(request.POST.get('sla_target_minutes') or 1.5))
    except (TypeError, ValueError):
        sla_target = 1.5

    defaults = {
        'is_enabled': is_enabled,
        'auto_reply_mode': auto_reply_mode,
        'channel_identifier': (request.POST.get('channel_identifier') or '').strip()[:120],
        'ai_persona_prompt': (request.POST.get('ai_persona_prompt') or '').strip(),
        'use_business_dna': use_business_dna,
        'greeting_message': (request.POST.get('greeting_message') or '').strip(),
        'fallback_message': (request.POST.get('fallback_message') or '').strip(),
        'follow_up_keywords': (request.POST.get('follow_up_keywords') or '').strip()[:255],
        'escalation_target': (request.POST.get('escalation_target') or '').strip()[:120],
        'sla_target_minutes': sla_target,
    }
    if 'webhook_secret' in request.POST:
        defaults['webhook_secret'] = (request.POST.get('webhook_secret') or '').strip()[:120]

    cfg, _ = OmnichannelCSConfig.objects.update_or_create(
        tenant=active_tenant,
        channel=channel,
        defaults=defaults,
    )
    messages.success(
        request,
        f"Konfigurasi AI CS {cfg.get_channel_display()} ({active_tenant.company_name}) berhasil disimpan."
    )
    return redirect(f"/dashboard/?tenant={active_tenant.slug}#omnichannel-cs")


@login_required(login_url='/login/')
@require_POST
def simulate_omnichannel_chat_view(request):
    active_tenant, _, _, forbidden_res = _resolve_strict_active_tenant(request)
    if forbidden_res:
        return forbidden_res

    channel = normalize_channel(request.POST.get('channel', ''))
    if channel not in CHANNEL_ORDER:
        messages.error(request, 'Pilih channel Omnichannel yang valid untuk simulasi.')
        return redirect(f"/dashboard/?tenant={active_tenant.slug}#omnichannel-cs")

    message = (request.POST.get('message') or '').strip()
    if not message:
        messages.error(request, 'Pesan simulasi pelanggan wajib diisi.')
        return redirect(f"/dashboard/?tenant={active_tenant.slug}#omnichannel-cs")

    customer_name = (request.POST.get('customer_name') or 'Calon Pelanggan Simulasi').strip()[:120]
    customer_handle = (request.POST.get('customer_handle') or f"sim-{channel.lower()}").strip()[:120]
    ext_session_id = (request.POST.get('session_id') or '').strip()[:120]
    if not ext_session_id:
        ext_session_id = f"SIM-{channel[:3]}-{uuid.uuid4().hex[:8].upper()}"

    raw_status = (request.POST.get('status') or 'ONGOING').strip()
    status_value = normalize_session_status(raw_status) or 'ONGOING'

    explicit_follow_up = request.POST.get('needs_follow_up') in ('on', 'true', '1', 'yes')
    follow_up_reason = (request.POST.get('follow_up_reason') or '').strip()[:255]

    config = OmnichannelCSConfig.objects.filter(tenant=active_tenant, channel=channel).first()
    detected_kw = _detect_follow_up_keyword(message, config)
    will_follow_up = explicit_follow_up or bool(detected_kw)
    if explicit_follow_up and not follow_up_reason:
        follow_up_reason = 'Ditandai perlu follow-up pada simulasi lokal.'

    custom_ai_reply = (request.POST.get('ai_reply') or '').strip()
    if custom_ai_reply:
        ai_reply, ai_handled = custom_ai_reply, True
    else:
        ai_reply, ai_handled = _generate_local_ai_reply(active_tenant, config, message, will_follow_up)

    session, _ = ingest_omnichannel_event(
        tenant=active_tenant,
        channel=channel,
        external_session_id=ext_session_id,
        message=message,
        customer_name=customer_name,
        customer_handle=customer_handle,
        sender_role='CUSTOMER',
        ai_reply=ai_reply,
        status_value=status_value,
        needs_follow_up=True if explicit_follow_up else None,
        follow_up_reason=follow_up_reason,
        ai_handled=ai_handled,
        source='SIMULATION',
    )
    messages.success(
        request,
        f"Simulasi {session.get_channel_display()} ({session.external_session_id}) tercatat - "
        f"Status: {session.get_status_display()}."
    )
    return redirect(f"/dashboard/?tenant={active_tenant.slug}#omnichannel-cs")


@login_required(login_url='/login/')
@require_POST
def update_omnichannel_session_view(request, session_id: int):
    active_tenant, _, is_internal, forbidden_res = _resolve_strict_active_tenant(request)
    if forbidden_res:
        return forbidden_res

    session = get_object_or_404(OmnichannelChatSession, pk=session_id)
    if not is_internal and session.tenant_id != active_tenant.id:
        return HttpResponseForbidden(
            'Akses ditolak: Anda hanya dapat mengelola sesi chat milik tenant Anda sendiri.'
        )

    action = (request.POST.get('action') or '').strip().lower()
    raw_status = (request.POST.get('status') or '').strip()

    if action == 'complete' or normalize_session_status(raw_status) == 'COMPLETED':
        session.status = 'COMPLETED'
        if not session.ended_at:
            session.ended_at = timezone.now()
    elif action == 'reopen' or normalize_session_status(raw_status) == 'ONGOING':
        session.status = 'ONGOING'
        session.ended_at = None

    if action == 'flag_follow_up':
        session.needs_follow_up = True
        session.follow_up_resolved = False
    elif action == 'resolve_follow_up':
        session.needs_follow_up = True
        session.follow_up_resolved = True
    elif action == 'clear_follow_up':
        session.needs_follow_up = False
        session.follow_up_resolved = False
    elif request.POST.get('update_follow_up_flags') == '1':
        session.needs_follow_up = request.POST.get('needs_follow_up') in ('on', 'true', '1', 'yes')
        session.follow_up_resolved = request.POST.get('follow_up_resolved') in ('on', 'true', '1', 'yes')
    elif 'needs_follow_up' in request.POST or 'follow_up_resolved' in request.POST:
        if 'needs_follow_up' in request.POST:
            session.needs_follow_up = request.POST.get('needs_follow_up') in ('on', 'true', '1', 'yes')
        if 'follow_up_resolved' in request.POST:
            session.follow_up_resolved = request.POST.get('follow_up_resolved') in ('on', 'true', '1', 'yes')

    if 'follow_up_reason' in request.POST:
        session.follow_up_reason = (request.POST.get('follow_up_reason') or '').strip()[:255]
    if 'ai_summary' in request.POST:
        session.ai_summary = (request.POST.get('ai_summary') or '').strip()

    staff_reply = (request.POST.get('staff_reply') or '').strip()
    if staff_reply:
        now_dt = timezone.now()
        transcript = list(session.transcript_json or [])
        transcript.append({
            'role': 'STAFF',
            'sender': request.user.get_full_name() or request.user.username,
            'text': staff_reply,
            'timestamp': now_dt.isoformat(),
            'ai_generated': False,
        })
        session.transcript_json = transcript
        session.message_count = len(transcript)
        session.last_message_preview = staff_reply[:255]
        session.last_message_at = now_dt

    session.save()
    messages.success(
        request,
        f"Sesi {session.external_session_id} diperbarui ({session.get_status_display()})."
    )
    return redirect(f"/dashboard/?tenant={session.tenant.slug}#omnichannel-cs")


@method_decorator(csrf_exempt, name='dispatch')
class OmnichannelWebhookAPIView(APIView):
    """
    POST /api/v1/omnichannel/webhook/
    Endpoint eksternal (n8n.mustdhiya.com) tanpa session CSRF, diamankan dengan token header
    constant-time (X-MDT-Webhook-Token atau Authorization: Bearer <token>).
    """
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, *args, **kwargs):
        token = _extract_webhook_token(request)
        if not token:
            return Response(
                {'ok': False, 'error': 'Missing webhook authentication token.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        payload = request.data
        if not isinstance(payload, dict):
            return Response(
                {'ok': False, 'error': 'Payload JSON harus berupa object.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        tenant_slug = str(payload.get('tenant_slug') or payload.get('tenant') or '').strip()
        raw_channel = str(payload.get('channel') or payload.get('platform') or '').strip()
        channel = normalize_channel(raw_channel)

        tenant = Tenant.objects.filter(slug=tenant_slug).first() if tenant_slug else None
        config = (
            OmnichannelCSConfig.objects.filter(tenant=tenant, channel=channel).first()
            if (tenant and channel)
            else None
        )

        if not _verify_webhook_token(token, config):
            return Response(
                {'ok': False, 'error': 'Invalid or unconfigured webhook token.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not tenant_slug:
            return Response(
                {'ok': False, 'error': 'Field tenant_slug wajib diisi.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if tenant is None:
            return Response(
                {'ok': False, 'error': f"Tenant '{tenant_slug}' tidak ditemukan."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if not tenant.is_active:
            return Response(
                {'ok': False, 'error': f"Tenant '{tenant_slug}' tidak aktif."},
                status=status.HTTP_403_FORBIDDEN,
            )

        if not channel:
            return Response(
                {
                    'ok': False,
                    'error': f"Channel '{raw_channel}' tidak valid.",
                    'valid_channels': CHANNEL_ORDER,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        external_session_id = str(
            payload.get('session_id') or payload.get('external_session_id') or payload.get('chat_id') or ''
        ).strip()[:120]
        message = str(payload.get('message') or payload.get('customer_message') or payload.get('text') or '').strip()
        if not external_session_id or not message:
            return Response(
                {'ok': False, 'error': 'Field session_id dan message wajib diisi.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        raw_status = str(payload.get('status') or '').strip()
        status_value = ''
        if raw_status:
            status_value = normalize_session_status(raw_status)
            if not status_value:
                return Response(
                    {
                        'ok': False,
                        'error': f"Status '{raw_status}' tidak valid.",
                        'valid_statuses': ['ONGOING', 'COMPLETED'],
                    },
                    status=status.HTTP_400_BAD_REQUEST,
                )

        raw_follow_up = payload['needs_follow_up'] if 'needs_follow_up' in payload else payload.get('perlu_di_up')
        needs_follow_up, valid_fu = _parse_bool_flag(raw_follow_up)
        if not valid_fu:
            return Response(
                {'ok': False, 'error': 'Field needs_follow_up/perlu_di_up harus bernilai boolean.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ai_handled, valid_ai = _parse_bool_flag(payload.get('ai_handled'))
        if not valid_ai:
            return Response(
                {'ok': False, 'error': 'Field ai_handled harus bernilai boolean.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        event_dt = None
        raw_ts = payload.get('timestamp')
        if raw_ts:
            event_dt = parse_datetime(str(raw_ts).strip())
            if event_dt is None:
                return Response(
                    {'ok': False, 'error': 'Format timestamp harus ISO-8601 yang valid.'},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if timezone.is_naive(event_dt):
                event_dt = timezone.make_aware(event_dt, timezone.get_current_timezone())

        session, created = ingest_omnichannel_event(
            tenant=tenant,
            channel=channel,
            external_session_id=external_session_id,
            message=message,
            customer_name=str(payload.get('customer_name') or '').strip(),
            customer_handle=str(payload.get('customer_handle') or '').strip(),
            sender_role=str(payload.get('sender_role') or 'CUSTOMER').strip(),
            ai_reply=str(payload.get('ai_reply') or '').strip(),
            status_value=status_value,
            needs_follow_up=needs_follow_up,
            follow_up_reason=str(payload.get('follow_up_reason') or '').strip(),
            ai_summary=str(payload.get('ai_summary') or '').strip(),
            ai_handled=ai_handled,
            event_dt=event_dt,
            source='WEBHOOK',
        )

        return Response(
            {
                'ok': True,
                'action': 'created' if created else 'updated',
                'tenant_slug': tenant.slug,
                'channel': channel,
                'session': OmnichannelChatSessionSerializer(session).data,
                'audit_counts': compute_omnichannel_audit_counts(tenant),
            },
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class OmnichannelCSConfigListAPIView(generics.ListAPIView):
    """GET /api/v1/omnichannel/configs/"""
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]
    serializer_class = OmnichannelCSConfigSerializer

    def get_queryset(self):
        ensure_seed_data_guarded()
        qs = OmnichannelCSConfig.objects.select_related('tenant').all()
        if is_internal_mdt_user(self.request.user):
            tenant_slug = self.request.query_params.get('tenant')
            if tenant_slug:
                qs = qs.filter(tenant__slug=tenant_slug)
        else:
            profile = getattr(self.request.user, 'profile', None)
            if not profile or not profile.tenant:
                return OmnichannelCSConfig.objects.none()
            qs = qs.filter(tenant=profile.tenant)

        channel = normalize_channel(self.request.query_params.get('channel', ''))
        if channel:
            qs = qs.filter(channel=channel)
        return qs.order_by('tenant__company_name', 'channel')


class OmnichannelCSConfigDetailAPIView(generics.RetrieveUpdateAPIView):
    """GET & PATCH /api/v1/omnichannel/configs/<pk>/"""
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]
    serializer_class = OmnichannelCSConfigSerializer
    queryset = OmnichannelCSConfig.objects.select_related('tenant').all()


class OmnichannelChatSessionListAPIView(generics.ListAPIView):
    """GET /api/v1/omnichannel/sessions/"""
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]
    serializer_class = OmnichannelChatSessionSerializer

    def get_queryset(self):
        ensure_seed_data_guarded()
        qs = OmnichannelChatSession.objects.select_related('tenant', 'config').all()
        if is_internal_mdt_user(self.request.user):
            tenant_slug = self.request.query_params.get('tenant')
            if tenant_slug:
                qs = qs.filter(tenant__slug=tenant_slug)
        else:
            profile = getattr(self.request.user, 'profile', None)
            if not profile or not profile.tenant:
                return OmnichannelChatSession.objects.none()
            qs = qs.filter(tenant=profile.tenant)

        channel = normalize_channel(self.request.query_params.get('channel', ''))
        if channel:
            qs = qs.filter(channel=channel)

        status_val = normalize_session_status(self.request.query_params.get('status', ''))
        if status_val:
            qs = qs.filter(status=status_val)

        fu = (self.request.query_params.get('needs_follow_up') or '').strip().lower()
        if fu in ('true', '1', 'yes'):
            qs = qs.filter(needs_follow_up=True, follow_up_resolved=False)
        elif fu in ('false', '0', 'no'):
            qs = qs.filter(needs_follow_up=False)

        return qs.order_by('-needs_follow_up', 'follow_up_resolved', '-last_message_at', '-id')


class OmnichannelChatSessionDetailAPIView(generics.RetrieveUpdateAPIView):
    """GET & PATCH /api/v1/omnichannel/sessions/<pk>/"""
    permission_classes = [IsAuthenticatedTenantOrMDTStaff]
    serializer_class = OmnichannelChatSessionSerializer
    queryset = OmnichannelChatSession.objects.select_related('tenant', 'config').all()
