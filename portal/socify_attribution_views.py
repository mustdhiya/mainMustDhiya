"""
Socify Attribution Views (F7, F8).

Menyediakan:
- `GET /r/<str:utm_code>/`: public shortlink tracking + safe redirect
- `POST /api/v1/attribution/`: fail-closed dual-auth webhook (HMAC-SHA256 atau SPOC/Owner)
- `GET /api/v1/socify/attribution/summary/`: ringkasan atribusi & ROI per tenant
"""

import hashlib
import hmac

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponseNotFound, HttpResponseRedirect
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET
from rest_framework import status
from rest_framework.authentication import BasicAuthentication, SessionAuthentication
from rest_framework.exceptions import APIException
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import AttributionEvent, OmnichannelCSConfig, Tenant
from .permissions import (
    IsSocifySPOCOrOwner,
    is_spoc_admin,
    resolve_socify_api_tenant,
)
from .services.socify_attribution import (
    compute_tenant_attribution_summary,
    record_attribution_event,
    record_shortlink_click,
)


def _verify_hmac_signature(secret: str, raw_body: bytes, signature_header: str) -> bool:
    if not secret or not signature_header:
        return False
    provided = signature_header.strip()
    if provided.lower().startswith('sha256='):
        provided = provided.split('=', 1)[1].strip()
    expected = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.lower(), provided.lower())


def _format_validation_error(exc: DjangoValidationError) -> str:
    if hasattr(exc, 'message_dict') and exc.message_dict:
        parts = []
        for field, msgs in exc.message_dict.items():
            joined = '; '.join(str(m) for m in msgs)
            parts.append(f"{field}: {joined}" if field != '__all__' else joined)
        return ' | '.join(parts)
    if hasattr(exc, 'messages') and exc.messages:
        return '; '.join(str(m) for m in exc.messages)
    return str(exc)


def _serialize_attribution_event(event: AttributionEvent) -> dict:
    return {
        'id': event.id,
        'tenant_id': str(event.tenant_id),
        'tenant_slug': event.tenant.slug if event.tenant_id else '',
        'content_id': event.content_id,
        'utm_code': event.content.utm_code if event.content_id else '',
        'wa_lead_id': event.wa_lead_id,
        'event_type': event.event_type,
        'source_channel': event.source_channel,
        'lead_phone': event.lead_phone,
        'lead_name': event.lead_name,
        'deal_value': round(float(event.deal_value or 0), 2),
        'metadata_json': event.metadata_json if isinstance(event.metadata_json, dict) else {},
        'occurred_at': event.occurred_at.isoformat() if event.occurred_at else None,
    }


@require_GET
def socify_shortlink_redirect_view(request, utm_code: str):
    request_meta = {
        'HTTP_USER_AGENT': request.META.get('HTTP_USER_AGENT', ''),
        'HTTP_REFERER': request.META.get('HTTP_REFERER', ''),
        'HTTP_X_FORWARDED_FOR': request.META.get('HTTP_X_FORWARDED_FOR', ''),
        'REMOTE_ADDR': request.META.get('REMOTE_ADDR', ''),
    }
    if request.GET:
        request_meta['query_params'] = dict(request.GET.items())

    try:
        _, redirect_url = record_shortlink_click(utm_code, request_meta=request_meta)
    except LookupError:
        return HttpResponseNotFound('Shortlink tidak ditemukan atau tenant tidak aktif.')

    return HttpResponseRedirect(redirect_url)


@method_decorator(csrf_exempt, name='dispatch')
class SocifyAttributionWebhookAPIView(APIView):
    """
    POST /api/v1/attribution/

    Autentikasi ganda fail-closed:
    1. Jika header `X-Tenant-Slug`, `X-Tenant-API-Key`, atau `X-MDT-Signature` ada:
       Mode webhook HMAC ketat (tidak pernah jatuh ke `request.user`).
    2. Jika tidak ada header webhook:
       Wajib terautentikasi dengan peran `SPOC_ADMIN` atau `OWNER` aktif.
    """
    authentication_classes = [SessionAuthentication, BasicAuthentication]
    permission_classes = [AllowAny]

    def _authenticate_hmac_tenant(self, request) -> tuple[Tenant | None, Response | None]:
        tenant_slug = (request.headers.get('X-Tenant-Slug') or '').strip()
        tenant_api_key = (request.headers.get('X-Tenant-API-Key') or '').strip()
        signature_header = (request.headers.get('X-MDT-Signature') or '').strip()

        if not tenant_slug and not tenant_api_key:
            return None, Response(
                {'ok': False, 'error': 'Header X-Tenant-Slug atau X-Tenant-API-Key wajib disertakan.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if tenant_slug:
            tenant = Tenant.objects.filter(slug=tenant_slug, is_active=True).first()
            if not tenant:
                return None, Response(
                    {'ok': False, 'error': 'Tenant tidak ditemukan atau tidak aktif.'},
                    status=status.HTTP_404_NOT_FOUND,
                )
            if tenant_api_key and not hmac.compare_digest(tenant.api_key or '', tenant_api_key):
                return None, Response(
                    {'ok': False, 'error': 'X-Tenant-API-Key tidak valid untuk tenant ini.'},
                    status=status.HTTP_403_FORBIDDEN,
                )
        else:
            tenant = Tenant.objects.filter(api_key=tenant_api_key, is_active=True).first()
            if not tenant:
                return None, Response(
                    {'ok': False, 'error': 'X-Tenant-API-Key tidak valid.'},
                    status=status.HTTP_403_FORBIDDEN,
                )

        if not signature_header:
            return None, Response(
                {'ok': False, 'error': 'Header X-MDT-Signature wajib disertakan.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        wa_cfg = OmnichannelCSConfig.objects.filter(tenant=tenant, channel='WHATSAPP').first()
        secret = (tenant.webhook_secret or (wa_cfg.webhook_secret if wa_cfg else '') or '').strip()
        if not _verify_hmac_signature(secret, request.body, signature_header):
            return None, Response(
                {'ok': False, 'error': 'Invalid X-MDT-Signature (HMAC-SHA256 mismatch).'},
                status=status.HTTP_403_FORBIDDEN,
            )

        return tenant, None

    def _authenticate_user_tenant(self, request) -> tuple[Tenant | None, Response | None]:
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return None, Response(
                {'ok': False, 'error': 'Autentikasi webhook HMAC atau akun SPOC/Owner diperlukan.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not IsSocifySPOCOrOwner().has_permission(request, self):
            return None, Response(
                {'ok': False, 'error': IsSocifySPOCOrOwner.message},
                status=status.HTTP_403_FORBIDDEN,
            )

        payload = request.data
        if not is_spoc_admin(user):
            try:
                owner_tenant = resolve_socify_api_tenant(request)
            except APIException as exc:
                return None, Response({'ok': False, 'error': str(exc.detail)}, status=exc.status_code)

            if isinstance(payload, dict):
                body_slug = str(payload.get('tenant_slug') or '').strip()
                if body_slug and body_slug != owner_tenant.slug:
                    return None, Response(
                        {'ok': False, 'error': 'Owner tidak diizinkan mengirim atribusi untuk tenant lain.'},
                        status=status.HTTP_403_FORBIDDEN,
                    )
                if 'tenant' in payload and payload.get('tenant') not in (None, ''):
                    body_tenant = str(payload.get('tenant')).strip()
                    if body_tenant not in (str(owner_tenant.id), owner_tenant.slug):
                        return None, Response(
                            {'ok': False, 'error': 'Owner tidak diizinkan mengirim atribusi untuk tenant lain.'},
                            status=status.HTTP_403_FORBIDDEN,
                        )
            return owner_tenant, None

        q_slug = (request.query_params.get('tenant') or '').strip()
        b_slug = str(payload.get('tenant_slug') or '').strip() if isinstance(payload, dict) else ''
        if q_slug and b_slug and q_slug != b_slug:
            return None, Response(
                {'ok': False, 'error': 'Parameter ?tenant= tidak cocok dengan tenant_slug pada body.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        explicit_slug = q_slug or b_slug
        if explicit_slug:
            try:
                resolved = resolve_socify_api_tenant(request, explicit_slug=explicit_slug)
            except APIException as exc:
                return None, Response({'ok': False, 'error': str(exc.detail)}, status=exc.status_code)
            return resolved, None

        return None, None

    def post(self, request, *args, **kwargs):
        has_webhook_header = any(
            h in request.headers
            for h in ('X-Tenant-Slug', 'X-Tenant-API-Key', 'X-MDT-Signature')
        )

        if has_webhook_header:
            auth_tenant, err_resp = self._authenticate_hmac_tenant(request)
            if err_resp is not None:
                return err_resp
        else:
            auth_tenant, err_resp = self._authenticate_user_tenant(request)
            if err_resp is not None:
                return err_resp

        payload = request.data

        if not isinstance(payload, dict):
            return Response(
                {'ok': False, 'error': 'Payload harus berupa JSON object.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            event = record_attribution_event(
                auth_tenant,
                payload,
                default_source_channel='socify_webhook',
            )
        except DjangoValidationError as exc:
            return Response(
                {'ok': False, 'error': _format_validation_error(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )
        except PermissionError as exc:
            return Response(
                {'ok': False, 'error': str(exc)},
                status=status.HTTP_403_FORBIDDEN,
            )
        except LookupError as exc:
            return Response(
                {'ok': False, 'error': str(exc)},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response(
            {
                'ok': True,
                'event': _serialize_attribution_event(event),
            },
            status=status.HTTP_201_CREATED,
        )


class SocifyAttributionSummaryAPIView(APIView):
    """
    GET /api/v1/socify/attribution/summary/ (?tenant=<slug>)
    """
    permission_classes = [IsSocifySPOCOrOwner]

    def get(self, request, *args, **kwargs):
        tenant = resolve_socify_api_tenant(request)
        summary = compute_tenant_attribution_summary(tenant)
        return Response(summary, status=status.HTTP_200_OK)
