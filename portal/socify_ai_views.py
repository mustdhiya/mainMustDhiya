"""DRF API views for Socify F9 (AI Metrics Extractor) and F10 (AI Strategist)."""

from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from .permissions import IsSocifySPOCOrOwner, resolve_socify_api_tenant
from .services.socify_extractor import (
    ExtractorValidationError,
    analyze_media_uploads,
    confirm_extracted_metrics,
)
from .services.socify_strategist import (
    StrategistValidationError,
    evaluate_tenant_performance,
    generate_content_strategy,
)
from .socify_serializers import ContentMetricsSnapshotSerializer


def _resolve_tenant_for_ai(request):
    q_slug = (request.query_params.get('tenant') or '').strip()
    if q_slug:
        return resolve_socify_api_tenant(request, explicit_slug=q_slug)

    body_slug = ''
    data = getattr(request, 'data', None)
    if isinstance(data, dict):
        raw_slug = data.get('tenant_slug')
        if isinstance(raw_slug, str):
            body_slug = raw_slug.strip()
    return resolve_socify_api_tenant(request, explicit_slug=body_slug or None)


def _collect_uploaded_files(request) -> list:
    collected = []
    seen_ids = set()
    for field_name in ('files', 'screenshots', 'file'):
        for fobj in request.FILES.getlist(field_name):
            obj_id = id(fobj)
            if obj_id not in seen_ids:
                seen_ids.add(obj_id)
                collected.append(fobj)
    return collected


class SocifyExtractorAnalyzeAPIView(APIView):
    """
    POST /api/v1/socify/extractor/analyze/
    Accepts 1-5 uploaded screenshots or screen records, extracts structured metrics,
    and returns ranked same-tenant ContentItem candidates.
    """
    permission_classes = [IsSocifySPOCOrOwner]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        tenant = _resolve_tenant_for_ai(request)
        uploaded_files = _collect_uploaded_files(request)
        try:
            result = analyze_media_uploads(tenant, uploaded_files)
        except ExtractorValidationError as exc:
            raise ValidationError(exc.errors or {'detail': exc.detail})
        return Response(result, status=status.HTTP_200_OK)


class SocifyExtractorConfirmAPIView(APIView):
    """
    POST /api/v1/socify/extractor/confirm/
    Validates Quick Review payload and saves a ContentMetricsSnapshot for a
    same-tenant ContentItem.
    """
    permission_classes = [IsSocifySPOCOrOwner]
    parser_classes = [JSONParser, FormParser, MultiPartParser]

    def post(self, request):
        tenant = _resolve_tenant_for_ai(request)
        payload = request.data
        if hasattr(payload, 'dict'):
            payload = payload.dict()
        try:
            snapshot = confirm_extracted_metrics(tenant, payload, user=request.user)
        except ExtractorValidationError as exc:
            raise ValidationError(exc.errors or {'detail': exc.detail})
        serializer = ContentMetricsSnapshotSerializer(snapshot)
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class SocifyStrategistEvaluateAPIView(APIView):
    """
    POST /api/v1/socify/strategist/evaluate/
    Evaluates tenant ContentItems from latest snapshots & AttributionEvents
    into BrandInsightMemory tiers (top_performer, average, underperformer).
    """
    permission_classes = [IsSocifySPOCOrOwner]

    def post(self, request):
        tenant = _resolve_tenant_for_ai(request)
        data = request.data if isinstance(request.data, dict) else {}
        content_ids = None
        if 'content_ids' in data and data.get('content_ids') is not None:
            raw_ids = data.get('content_ids')
            if not isinstance(raw_ids, list):
                raise ValidationError({'content_ids': ['content_ids harus berupa list integer.']})
            parsed_ids = []
            for raw_id in raw_ids:
                if isinstance(raw_id, bool) or not isinstance(raw_id, int) or raw_id <= 0:
                    raise ValidationError({'content_ids': ['Setiap elemen content_ids harus integer positif.']})
                parsed_ids.append(raw_id)
            content_ids = parsed_ids

        result = evaluate_tenant_performance(tenant, content_ids=content_ids)
        return Response(result, status=status.HTTP_200_OK)


class SocifyStrategistGenerateAPIView(APIView):
    """
    POST /api/v1/socify/strategist/generate/
    Generates Business-DNA + BrandInsightMemory RAG grounded content idea & script
    with strict zero-emoji enforcement.
    """
    permission_classes = [IsSocifySPOCOrOwner]

    def post(self, request):
        tenant = _resolve_tenant_for_ai(request)
        payload = request.data
        if hasattr(payload, 'dict'):
            payload = payload.dict()
        try:
            result = generate_content_strategy(tenant, payload)
        except StrategistValidationError as exc:
            raise ValidationError(exc.errors or {'detail': exc.detail})
        return Response(result, status=status.HTTP_200_OK)
