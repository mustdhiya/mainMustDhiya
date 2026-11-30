from django.db.models import Prefetch
from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.negotiation import DefaultContentNegotiation
from .models import ContentItem, ContentMetricsSnapshot
from .permissions import (
    IsSocifySPOCOrOwner,
    is_spoc_admin,
    resolve_socify_api_tenant,
)
from .socify_serializers import (
    ContentItemSerializer,
    ContentMetricsSnapshotSerializer,
)


class SocifyContentNegotiation(DefaultContentNegotiation):
    """
    Memungkinkan ?format=<reels|carousel|short|video> berfungsi sebagai filter
    konten tanpa terbentur URL_FORMAT_OVERRIDE DRF, sambil tetap mendukung
    ?format=json dan ?format=api.
    """

    def filter_renderers(self, renderers, format):
        if format and format not in {r.format for r in renderers}:
            return renderers
        return super().filter_renderers(renderers, format)


class ContentItemListCreateAPIView(generics.ListCreateAPIView):
    """
    GET /api/v1/socify/contents/ (?tenant=, ?status=, ?platform=, ?content_pillar=, ?content_format=, ?format=)
    POST /api/v1/socify/contents/
    """
    permission_classes = [IsSocifySPOCOrOwner]
    serializer_class = ContentItemSerializer
    content_negotiation_class = SocifyContentNegotiation

    def get_queryset(self):
        snapshot_prefetch = Prefetch(
            'snapshots',
            queryset=ContentMetricsSnapshot.objects.select_related('content').order_by('recorded_at', 'id'),
        )
        qs = ContentItem.objects.select_related('tenant', 'created_by').prefetch_related(snapshot_prefetch)

        if is_spoc_admin(self.request.user):
            requested_slug = (self.request.query_params.get('tenant') or '').strip()
            if requested_slug:
                active_tenant = resolve_socify_api_tenant(self.request)
                qs = qs.filter(tenant=active_tenant)
            else:
                qs = qs.filter(tenant__is_active=True)
        else:
            active_tenant = resolve_socify_api_tenant(self.request)
            qs = qs.filter(tenant=active_tenant)

        status_val = (self.request.query_params.get('status') or '').strip().lower()
        if status_val:
            qs = qs.filter(status=status_val)

        platform_val = (self.request.query_params.get('platform') or '').strip().lower()
        if platform_val:
            qs = qs.filter(platform=platform_val)

        pillar_val = (self.request.query_params.get('content_pillar') or '').strip().lower()
        if pillar_val:
            qs = qs.filter(content_pillar=pillar_val)

        content_format_val = (self.request.query_params.get('content_format') or '').strip().lower()
        if not content_format_val:
            raw_format = (self.request.query_params.get('format') or '').strip().lower()
            renderer_formats = {'json', 'api'} | {
                getattr(r, 'format', '') for r in self.get_renderers()
            }
            if raw_format and raw_format not in renderer_formats:
                content_format_val = raw_format
        if content_format_val:
            qs = qs.filter(format=content_format_val)

        return qs.order_by('-created_at', '-id')

    def perform_create(self, serializer):
        requested_slug = (self.request.query_params.get('tenant') or '').strip()
        body_tenant = serializer.validated_data.get('tenant')

        if is_spoc_admin(self.request.user):
            if requested_slug:
                active_tenant = resolve_socify_api_tenant(self.request)
                if body_tenant is not None and body_tenant.id != active_tenant.id:
                    raise ValidationError({'tenant': 'Tenant pada body tidak cocok dengan parameter ?tenant=.'})
                target_tenant = active_tenant
            elif body_tenant is not None:
                target_tenant = body_tenant
            else:
                target_tenant = resolve_socify_api_tenant(self.request)
        else:
            active_tenant = resolve_socify_api_tenant(self.request)
            if body_tenant is not None and body_tenant.id != active_tenant.id:
                raise PermissionDenied('Owner tidak diizinkan membuat konten untuk tenant lain.')
            target_tenant = active_tenant

        serializer.save(tenant=target_tenant, created_by=self.request.user)


class ContentItemDetailAPIView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET/PATCH/DELETE /api/v1/socify/contents/<int:pk>/
    """
    permission_classes = [IsSocifySPOCOrOwner]
    serializer_class = ContentItemSerializer
    queryset = ContentItem.objects.select_related('tenant', 'created_by').prefetch_related(
        Prefetch(
            'snapshots',
            queryset=ContentMetricsSnapshot.objects.select_related('content').order_by('recorded_at', 'id'),
        )
    ).all()

    def get_object(self):
        if not is_spoc_admin(self.request.user):
            resolve_socify_api_tenant(self.request)
        return super().get_object()

    def perform_update(self, serializer):
        if not is_spoc_admin(self.request.user):
            body_tenant = serializer.validated_data.get('tenant')
            if body_tenant is not None and body_tenant.id != serializer.instance.tenant_id:
                raise PermissionDenied('Owner tidak diizinkan memindahkan konten ke tenant lain.')
            serializer.save(tenant=serializer.instance.tenant)
        else:
            serializer.save()


class ContentMetricsSnapshotListCreateAPIView(generics.ListCreateAPIView):
    """
    GET/POST /api/v1/socify/contents/<int:pk>/snapshots/
    """
    permission_classes = [IsSocifySPOCOrOwner]
    serializer_class = ContentMetricsSnapshotSerializer

    def _get_content_item(self) -> ContentItem:
        if not is_spoc_admin(self.request.user):
            resolve_socify_api_tenant(self.request)
        content = get_object_or_404(ContentItem.objects.select_related('tenant'), pk=self.kwargs['pk'])
        self.check_object_permissions(self.request, content)
        return content

    def get_queryset(self):
        content = self._get_content_item()
        return (
            ContentMetricsSnapshot.objects
            .filter(content=content)
            .select_related('content')
            .order_by('recorded_at', 'id')
        )

    def perform_create(self, serializer):
        content = self._get_content_item()
        serializer.save(content=content)
