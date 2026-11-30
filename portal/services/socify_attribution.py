"""
Socify Full-Funnel Attribution Service (F7, F8).

Menyediakan:
- Validasi URL redirect aman + pencatatan klik shortlink (`/r/<utm_code>/`)
- Pencatatan event atribusi webhook (`click`, `wa_lead`, `meeting_booked`, `closed_won`)
  beserta korelasi opsional & promosi funnel monotonik ke `WhatsAppLead`
- Perhitungan ROI Score deterministik per konten dan agregat tenant
"""

from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlsplit

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, Prefetch, Q, Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.http import url_has_allowed_host_and_scheme

from ..models import (
    AttributionEvent,
    ContentItem,
    ContentMetricsSnapshot,
    Tenant,
    WhatsAppLead,
    normalize_wa_e164,
)

VALID_ATTRIBUTION_EVENT_TYPES = frozenset(
    key for key, _ in AttributionEvent.EVENT_TYPE_CHOICES
)

EVENT_TO_WA_FUNNEL = {
    'wa_lead': 'TERTARIK',
    'meeting_booked': 'SANGAT_TERTARIK',
    'closed_won': 'CLOSING',
}

MAX_DEAL_VALUE = Decimal('999999999999.99')


def _build_safe_fallback_url(content: ContentItem) -> str:
    utm_code = (getattr(content, 'utm_code', '') or '').strip()
    if utm_code:
        return f"/?utm_source=socify&utm_content={quote(utm_code, safe='')}"
    return '/'


def _is_safe_redirect_url(raw_url: str) -> bool:
    if not isinstance(raw_url, str):
        return False
    candidate = raw_url.strip()
    if not candidate:
        return False
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in candidate):
        return False

    parsed = urlsplit(candidate)
    if parsed.scheme:
        if parsed.scheme.lower() not in ('http', 'https'):
            return False
        if not parsed.netloc or not parsed.hostname:
            return False
        if parsed.username is not None or parsed.password is not None or '@' in parsed.netloc:
            return False
        return url_has_allowed_host_and_scheme(
            candidate,
            allowed_hosts={parsed.netloc},
            require_https=False,
        )

    if parsed.netloc:
        return False
    if not candidate.startswith('/') or candidate.startswith('//') or candidate.startswith('/\\'):
        return False
    return url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts=None,
        require_https=False,
    )


def resolve_safe_redirect_url(content: ContentItem) -> str:
    """
    Memilih URL redirect aman dari `content.target_url` atau `content.post_url`.
    Menolak skema berbahaya, userinfo `@`, karakter kontrol/CRLF, dan protocol-relative URL.
    """
    for candidate in (getattr(content, 'target_url', ''), getattr(content, 'post_url', '')):
        cleaned = (candidate or '').strip() if isinstance(candidate, str) else ''
        if cleaned and _is_safe_redirect_url(cleaned):
            return cleaned
    return _build_safe_fallback_url(content)


def _extract_safe_request_metadata(request_meta: dict | None) -> dict:
    if not isinstance(request_meta, dict):
        return {}

    meta = {}
    user_agent = str(
        request_meta.get('HTTP_USER_AGENT') or request_meta.get('user_agent') or ''
    ).strip()[:255]
    if user_agent:
        meta['user_agent'] = user_agent

    referer = str(
        request_meta.get('HTTP_REFERER') or request_meta.get('referer') or ''
    ).strip()[:500]
    if referer:
        meta['referer'] = referer

    forwarded_for = str(request_meta.get('HTTP_X_FORWARDED_FOR') or '').strip()
    remote_addr = (
        forwarded_for.split(',')[0].strip()
        if forwarded_for
        else str(request_meta.get('REMOTE_ADDR') or request_meta.get('remote_addr') or '').strip()
    )[:64]
    if remote_addr:
        meta['remote_addr'] = remote_addr

    query_params = request_meta.get('query_params')
    if isinstance(query_params, dict) and query_params:
        safe_params = {}
        for k, v in query_params.items():
            key_clean = str(k).strip()[:64]
            if key_clean:
                safe_params[key_clean] = str(v)[:200]
        if safe_params:
            meta['query_params'] = safe_params

    return meta


def record_shortlink_click(
    utm_code: str,
    request_meta: dict | None = None,
) -> tuple[AttributionEvent, str]:
    """
    Mencatat event `click` untuk `ContentItem` aktif berdasarkan `utm_code`
    dan mengembalikan `(event, safe_redirect_url)`.
    Raises `LookupError` jika `utm_code` tidak ditemukan atau tenant nonaktif.
    """
    code = str(utm_code or '').strip()
    if not code:
        raise LookupError('Shortlink utm_code tidak boleh kosong.')

    content = (
        ContentItem.objects.select_related('tenant')
        .filter(utm_code=code, tenant__is_active=True)
        .first()
    )
    if content is None:
        raise LookupError(f"Shortlink '{code}' tidak ditemukan atau tenant tidak aktif.")

    redirect_url = resolve_safe_redirect_url(content)
    metadata = _extract_safe_request_metadata(request_meta)
    metadata['redirect_url'] = redirect_url

    event = AttributionEvent(
        tenant=content.tenant,
        content=content,
        event_type='click',
        source_channel='socify_shortlink',
        deal_value=Decimal('0.00'),
        metadata_json=metadata,
    )
    event.full_clean()
    event.save()
    return event, redirect_url


def _parse_content_id(raw_content_id) -> int:
    if isinstance(raw_content_id, bool):
        raise ValidationError({'content_id': 'content_id harus berupa integer valid.'})
    if isinstance(raw_content_id, int):
        return raw_content_id
    if isinstance(raw_content_id, str) and raw_content_id.strip():
        stripped = raw_content_id.strip()
        try:
            return int(stripped)
        except ValueError as exc:
            raise ValidationError({'content_id': 'content_id harus berupa integer valid.'}) from exc
    raise ValidationError({'content_id': 'content_id harus berupa integer valid.'})


def _parse_deal_value(raw_deal) -> Decimal:
    if raw_deal is None or raw_deal == '':
        return Decimal('0.00')
    if isinstance(raw_deal, bool):
        raise ValidationError({'deal_value': 'deal_value harus berupa angka desimal valid.'})
    try:
        parsed = Decimal(str(raw_deal).strip())
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValidationError({'deal_value': 'deal_value harus berupa angka desimal valid.'}) from exc

    if not parsed.is_finite():
        raise ValidationError({'deal_value': 'deal_value harus bernilai terbatas (finite).'})
    if parsed < Decimal('0'):
        raise ValidationError({'deal_value': 'deal_value tidak boleh bernilai negatif.'})
    if parsed > MAX_DEAL_VALUE:
        raise ValidationError({'deal_value': 'deal_value melebihi batas maksimum (14 digit).'})
    return parsed.quantize(Decimal('0.01'))


def _parse_occurred_at(payload: dict):
    if 'occurred_at' in payload and payload.get('occurred_at') not in (None, ''):
        raw_ts = payload.get('occurred_at')
    elif 'timestamp' in payload and payload.get('timestamp') not in (None, ''):
        raw_ts = payload.get('timestamp')
    else:
        return timezone.now()

    if not isinstance(raw_ts, str):
        raise ValidationError({'occurred_at': 'occurred_at/timestamp harus berupa string ISO-8601.'})

    parsed = parse_datetime(raw_ts.strip())
    if parsed is None:
        raise ValidationError({'occurred_at': f"Format waktu ISO-8601 tidak valid: {raw_ts}"})
    if timezone.is_naive(parsed):
        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def _parse_metadata_dict(payload: dict) -> dict:
    if 'metadata' in payload:
        raw_meta = payload.get('metadata')
    else:
        raw_meta = payload.get('metadata_json', {})
    if raw_meta is None:
        return {}
    if not isinstance(raw_meta, dict):
        raise ValidationError({'metadata': 'metadata/metadata_json harus berupa JSON object.'})
    return dict(raw_meta)


def _resolve_target_content(tenant: Tenant | None, payload: dict) -> tuple[ContentItem, Tenant]:
    raw_content_id = payload.get('content_id')
    has_content_id = 'content_id' in payload and raw_content_id not in (None, '')
    utm_code = str(payload.get('utm_code') or '').strip()

    if not has_content_id and not utm_code:
        raise ValidationError({'content': 'Minimal salah satu dari content_id atau utm_code wajib diisi.'})

    content_by_id = None
    content_by_utm = None

    if has_content_id:
        content_id = _parse_content_id(raw_content_id)
        content_by_id = ContentItem.objects.select_related('tenant').filter(pk=content_id).first()
        if content_by_id is None:
            raise LookupError(f"ContentItem dengan id={content_id} tidak ditemukan.")

    if utm_code:
        content_by_utm = ContentItem.objects.select_related('tenant').filter(utm_code=utm_code).first()
        if content_by_utm is None:
            raise LookupError(f"ContentItem dengan utm_code='{utm_code}' tidak ditemukan.")

    if content_by_id is not None and content_by_utm is not None and content_by_id.id != content_by_utm.id:
        raise ValidationError({'content': 'content_id dan utm_code merujuk ke ContentItem yang berbeda.'})

    content = content_by_id or content_by_utm
    if not content.tenant.is_active:
        raise PermissionError('Tenant pemilik ContentItem tidak aktif.')
    if tenant is not None and content.tenant_id != tenant.id:
        raise PermissionError('ContentItem berasal dari tenant lain.')

    effective_tenant = tenant or content.tenant
    return content, effective_tenant


def _upsert_whatsapp_lead(
    tenant: Tenant,
    content: ContentItem,
    event_type: str,
    normalized_phone: str,
    lead_name: str,
    occurred_at,
) -> WhatsAppLead | None:
    if not normalized_phone or event_type not in EVENT_TO_WA_FUNNEL:
        return None

    target_funnel = EVENT_TO_WA_FUNNEL[event_type]
    socify_meta = {
        'socify_utm_code': content.utm_code,
        'socify_content_id': content.id,
        'socify_platform': content.platform,
    }

    lead = (
        WhatsAppLead.objects.select_for_update()
        .filter(tenant=tenant, phone_number=normalized_phone)
        .first()
    )
    if lead is None:
        try:
            with transaction.atomic():
                create_kwargs = {
                    'tenant': tenant,
                    'phone_number': normalized_phone,
                    'display_name': lead_name,
                    'funnel_status': target_funnel,
                    'source_channel': 'ORGANIC',
                    'lead_metadata': socify_meta,
                }
                if target_funnel == 'CLOSING':
                    create_kwargs['verified_closing_at'] = occurred_at
                lead = WhatsAppLead.objects.create(**create_kwargs)
                return lead
        except IntegrityError:
            lead = WhatsAppLead.objects.select_for_update().get(
                tenant=tenant,
                phone_number=normalized_phone,
            )

    merged_meta = dict(lead.lead_metadata or {})
    merged_meta.update(socify_meta)
    lead.lead_metadata = merged_meta

    if lead_name:
        lead.display_name = lead_name

    current_rank = WhatsAppLead.FUNNEL_RANK.get(lead.funnel_status, 1)
    target_rank = WhatsAppLead.FUNNEL_RANK.get(target_funnel, 1)
    if target_rank > current_rank:
        lead.funnel_status = target_funnel
        if target_funnel == 'CLOSING' and not lead.verified_closing_at:
            lead.verified_closing_at = occurred_at

    lead.save()
    return lead


def record_attribution_event(
    tenant: Tenant | None,
    payload: dict,
    default_source_channel: str = 'socify_webhook',
) -> AttributionEvent:
    """
    Memvalidasi dan mencatat `AttributionEvent` untuk `tenant` & `ContentItem` terkait,
    serta melakukan korelasi `WhatsAppLead` jika `lead_phone` valid pada event funnel WA.
    """
    if not isinstance(payload, dict):
        raise ValidationError({'payload': 'Payload harus berupa JSON object.'})

    event_type = str(payload.get('event_type') or '').strip().lower()
    if event_type not in VALID_ATTRIBUTION_EVENT_TYPES:
        raise ValidationError({
            'event_type': (
                f"event_type tidak valid: '{event_type}'. "
                f"Pilihan valid: {', '.join(sorted(VALID_ATTRIBUTION_EVENT_TYPES))}."
            )
        })

    content, effective_tenant = _resolve_target_content(tenant, payload)
    deal_decimal = _parse_deal_value(payload.get('deal_value', 0))
    metadata = _parse_metadata_dict(payload)
    occurred_at = _parse_occurred_at(payload)

    raw_phone = payload.get('lead_phone')
    if raw_phone is None:
        raw_phone = payload.get('phone_number') or payload.get('phone') or ''
    normalized_phone = normalize_wa_e164(raw_phone) if raw_phone else ''
    lead_name = str(payload.get('lead_name') or '').strip()[:120]
    source_channel = (
        str(payload.get('source_channel') or default_source_channel).strip()[:50]
        or default_source_channel
    )

    with transaction.atomic():
        wa_lead = _upsert_whatsapp_lead(
            tenant=effective_tenant,
            content=content,
            event_type=event_type,
            normalized_phone=normalized_phone,
            lead_name=lead_name,
            occurred_at=occurred_at,
        )
        event = AttributionEvent(
            tenant=effective_tenant,
            content=content,
            wa_lead=wa_lead,
            event_type=event_type,
            source_channel=source_channel,
            lead_phone=normalized_phone,
            lead_name=lead_name,
            deal_value=deal_decimal,
            metadata_json=metadata,
            occurred_at=occurred_at,
        )
        event.full_clean()
        event.save()

    return event


def _calculate_roi_metrics(
    *,
    views: int,
    likes: int,
    comments: int,
    shares: int,
    saves: int,
    clicks: int,
    wa_lead: int,
    meeting_booked: int,
    closed_won: int,
    total_deal_decimal: Decimal,
) -> dict:
    engagement = likes + comments + shares + saves
    leads = wa_lead + meeting_booked
    closings = closed_won

    engagement_rate = (engagement / views * 100.0) if views > 0 else 0.0
    lead_conversion_rate = (
        (leads / max(clicks, views, 1) * 100.0)
        if (clicks > 0 or views > 0 or leads > 0)
        else 0.0
    )
    closing_rate = (closings / leads * 100.0) if leads > 0 else 0.0

    roi_score = round(
        min(100.0, engagement_rate * 2.0) * 0.25
        + min(100.0, (leads / max(views, 1)) * 1000.0) * 0.35
        + (closings * 25.0 if leads == 0 else closing_rate * 0.40),
        2,
    )

    return {
        'views': int(views),
        'likes': int(likes),
        'comments': int(comments),
        'shares': int(shares),
        'saves': int(saves),
        'engagement': int(engagement),
        'clicks': int(clicks),
        'wa_lead': int(wa_lead),
        'meeting_booked': int(meeting_booked),
        'closed_won': int(closed_won),
        'leads': int(leads),
        'closings': int(closings),
        'engagement_rate_pct': round(engagement_rate, 2),
        'lead_conversion_rate_pct': round(lead_conversion_rate, 2),
        'closing_rate_pct': round(closing_rate, 2),
        'roi_score': float(roi_score),
        'total_deal_value': round(float(total_deal_decimal), 2),
    }


def compute_content_roi(
    content_item: ContentItem,
    *,
    prefetched_snapshots=None,
    prefetched_events=None,
) -> dict:
    """
    Menghitung ringkasan metrik & ROI Score deterministik untuk satu `ContentItem`
    menggunakan snapshot terbaru (`recorded_at`, `id`) dan seluruh `AttributionEvent`.
    """
    if prefetched_snapshots is not None:
        snapshots = list(prefetched_snapshots)
        latest_snapshot = max(snapshots, key=lambda s: (s.recorded_at, s.id)) if snapshots else None
    else:
        latest_snapshot = content_item.snapshots.order_by('-recorded_at', '-id').first()

    views = int(latest_snapshot.views or 0) if latest_snapshot else 0
    likes = int(latest_snapshot.likes or 0) if latest_snapshot else 0
    comments = int(latest_snapshot.comments or 0) if latest_snapshot else 0
    shares = int(latest_snapshot.shares or 0) if latest_snapshot else 0
    saves = int(latest_snapshot.saves or 0) if latest_snapshot else 0

    if prefetched_events is not None:
        clicks = 0
        wa_lead = 0
        meeting_booked = 0
        closed_won = 0
        total_deal_decimal = Decimal('0.00')
        for ev in prefetched_events:
            if ev.event_type == 'click':
                clicks += 1
            elif ev.event_type == 'wa_lead':
                wa_lead += 1
            elif ev.event_type == 'meeting_booked':
                meeting_booked += 1
            elif ev.event_type == 'closed_won':
                closed_won += 1
            total_deal_decimal += Decimal(ev.deal_value or 0)
    else:
        agg = content_item.attribution_events.aggregate(
            clicks=Count('id', filter=Q(event_type='click')),
            wa_lead=Count('id', filter=Q(event_type='wa_lead')),
            meeting_booked=Count('id', filter=Q(event_type='meeting_booked')),
            closed_won=Count('id', filter=Q(event_type='closed_won')),
            total_deal=Sum('deal_value'),
        )
        clicks = int(agg['clicks'] or 0)
        wa_lead = int(agg['wa_lead'] or 0)
        meeting_booked = int(agg['meeting_booked'] or 0)
        closed_won = int(agg['closed_won'] or 0)
        total_deal_decimal = Decimal(agg['total_deal'] or 0)

    metrics = _calculate_roi_metrics(
        views=views,
        likes=likes,
        comments=comments,
        shares=shares,
        saves=saves,
        clicks=clicks,
        wa_lead=wa_lead,
        meeting_booked=meeting_booked,
        closed_won=closed_won,
        total_deal_decimal=total_deal_decimal,
    )

    return {
        'content_id': content_item.id,
        'id': content_item.id,
        'title': content_item.display_title,
        'platform': content_item.platform,
        'platform_display': content_item.get_platform_display(),
        'content_pillar': content_item.content_pillar,
        'content_pillar_display': content_item.get_content_pillar_display(),
        'format': content_item.format,
        'status': content_item.status,
        'utm_code': content_item.utm_code,
        'shortlink_path': f"/r/{content_item.utm_code}/" if content_item.utm_code else '',
        **metrics,
    }


def _serialize_recent_event(event: AttributionEvent) -> dict:
    return {
        'id': event.id,
        'event_type': event.event_type,
        'event_type_display': event.get_event_type_display(),
        'content_id': event.content_id,
        'content_title': event.content.display_title if event.content_id else '',
        'utm_code': event.content.utm_code if event.content_id else '',
        'wa_lead_id': event.wa_lead_id,
        'lead_phone': event.lead_phone,
        'lead_name': event.lead_name,
        'source_channel': event.source_channel,
        'deal_value': round(float(event.deal_value or 0), 2),
        'metadata_json': event.metadata_json if isinstance(event.metadata_json, dict) else {},
        'occurred_at': event.occurred_at.isoformat() if event.occurred_at else None,
    }


def compute_tenant_attribution_summary(tenant: Tenant) -> dict:
    """
    Menghitung ringkasan atribusi full-funnel dan ROI Score seluruh konten milik `tenant`.
    """
    contents = (
        ContentItem.objects.filter(tenant=tenant)
        .prefetch_related(
            Prefetch(
                'snapshots',
                queryset=ContentMetricsSnapshot.objects.order_by('recorded_at', 'id'),
            ),
            Prefetch(
                'attribution_events',
                queryset=AttributionEvent.objects.order_by('-occurred_at', '-id'),
            ),
        )
        .order_by('-created_at', '-id')
    )

    content_rows = []
    sum_views = 0
    sum_likes = 0
    sum_comments = 0
    sum_shares = 0
    sum_saves = 0
    sum_clicks = 0
    sum_wa_lead = 0
    sum_meeting_booked = 0
    sum_closed_won = 0
    sum_deal_decimal = Decimal('0.00')

    for item in contents:
        snapshots = list(item.snapshots.all())
        events = list(item.attribution_events.all())
        row = compute_content_roi(
            item,
            prefetched_snapshots=snapshots,
            prefetched_events=events,
        )
        content_rows.append(row)

        sum_views += row['views']
        sum_likes += row['likes']
        sum_comments += row['comments']
        sum_shares += row['shares']
        sum_saves += row['saves']
        sum_clicks += row['clicks']
        sum_wa_lead += row['wa_lead']
        sum_meeting_booked += row['meeting_booked']
        sum_closed_won += row['closed_won']
        for ev in events:
            sum_deal_decimal += Decimal(ev.deal_value or 0)

    content_rows.sort(
        key=lambda r: (-r['roi_score'], -r['total_deal_value'], -r['views'], r['content_id'])
    )

    totals_metrics = _calculate_roi_metrics(
        views=sum_views,
        likes=sum_likes,
        comments=sum_comments,
        shares=sum_shares,
        saves=sum_saves,
        clicks=sum_clicks,
        wa_lead=sum_wa_lead,
        meeting_booked=sum_meeting_booked,
        closed_won=sum_closed_won,
        total_deal_decimal=sum_deal_decimal,
    )

    recent_qs = (
        AttributionEvent.objects.filter(tenant=tenant)
        .select_related('content', 'wa_lead')
        .order_by('-occurred_at', '-id')[:20]
    )
    recent_events = [_serialize_recent_event(ev) for ev in recent_qs]

    return {
        'ok': True,
        'tenant': {
            'id': str(tenant.id),
            'slug': tenant.slug,
            'company_name': tenant.company_name,
        },
        'tenant_slug': tenant.slug,
        'tenant_name': tenant.company_name,
        'totals': {
            'content_count': len(content_rows),
            **totals_metrics,
        },
        'contents': content_rows,
        'recent_events': recent_events,
    }
