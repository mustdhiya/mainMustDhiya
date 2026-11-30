import re
from django.utils import timezone
from rest_framework import serializers
from .models import ContentItem, ContentMetricsSnapshot, Tenant


UTM_CODE_RE = re.compile(r'^[A-Za-z0-9_-]{3,64}$')
MAX_INT32 = 2147483647


def _compute_snapshot_day_offset(recorded_at, baseline) -> int:
    if recorded_at is None:
        return 0
    rec = recorded_at
    if timezone.is_naive(rec):
        rec = timezone.make_aware(rec, timezone.get_current_timezone())
    base = baseline or rec
    if timezone.is_naive(base):
        base = timezone.make_aware(base, timezone.get_current_timezone())
    return max(0, (rec - base).days)


class ContentMetricsSnapshotSerializer(serializers.ModelSerializer):
    day_offset = serializers.SerializerMethodField()
    offset_label = serializers.SerializerMethodField()
    engagement_total = serializers.SerializerMethodField()
    engagement_rate_pct = serializers.SerializerMethodField()
    extraction_source_display = serializers.CharField(
        source='get_extraction_source_display',
        read_only=True,
    )
    recorded_at = serializers.DateTimeField(required=False)
    views = serializers.IntegerField(min_value=0, max_value=MAX_INT32, default=0)
    likes = serializers.IntegerField(min_value=0, max_value=MAX_INT32, default=0)
    comments = serializers.IntegerField(min_value=0, max_value=MAX_INT32, default=0)
    shares = serializers.IntegerField(min_value=0, max_value=MAX_INT32, default=0)
    saves = serializers.IntegerField(min_value=0, max_value=MAX_INT32, default=0)
    avg_watch_time_sec = serializers.FloatField(min_value=0.0, default=0.0)
    retention_3s_pct = serializers.FloatField(min_value=0.0, max_value=100.0, default=0.0)
    raw_ai_json = serializers.JSONField(required=False, default=dict, allow_null=True)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._baseline_cache = {}
        self._offset_cache = {}

    class Meta:
        model = ContentMetricsSnapshot
        fields = [
            'id',
            'content',
            'recorded_at',
            'day_offset',
            'offset_label',
            'views',
            'likes',
            'comments',
            'shares',
            'saves',
            'engagement_total',
            'engagement_rate_pct',
            'avg_watch_time_sec',
            'retention_3s_pct',
            'extraction_source',
            'extraction_source_display',
            'raw_ai_json',
            'created_at',
        ]
        read_only_fields = ['id', 'content', 'created_at']

    def _get_baseline(self, obj):
        if not obj.content_id:
            return None
        if obj.content_id in self._baseline_cache:
            return self._baseline_cache[obj.content_id]

        baseline = obj.content.published_at
        if baseline is None:
            prefetched = getattr(obj.content, '_prefetched_objects_cache', {}).get('snapshots')
            if prefetched is not None:
                ordered = sorted(prefetched, key=lambda s: (s.recorded_at, s.id or 0))
                baseline = ordered[0].recorded_at if ordered else None
            else:
                baseline = (
                    ContentMetricsSnapshot.objects
                    .filter(content_id=obj.content_id)
                    .order_by('recorded_at', 'id')
                    .values_list('recorded_at', flat=True)
                    .first()
                )
        self._baseline_cache[obj.content_id] = baseline
        return baseline

    def _compute_day_offset(self, obj) -> int:
        cache_key = obj.pk if obj.pk is not None else id(obj)
        if cache_key in self._offset_cache:
            return self._offset_cache[cache_key]

        if obj.recorded_at is None or not obj.content_id:
            offset = 0
        else:
            baseline = self._get_baseline(obj)
            offset = _compute_snapshot_day_offset(obj.recorded_at, baseline)

        self._offset_cache[cache_key] = offset
        return offset

    def get_day_offset(self, obj) -> int:
        return self._compute_day_offset(obj)

    def get_offset_label(self, obj) -> str:
        return f"H+{self._compute_day_offset(obj)}"

    def get_engagement_total(self, obj) -> int:
        return int(obj.engagement_total)

    def get_engagement_rate_pct(self, obj) -> float:
        return float(obj.engagement_rate_pct)

    def validate_raw_ai_json(self, value):
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError('raw_ai_json harus berupa JSON object.')
        return value


class ContentItemSerializer(serializers.ModelSerializer):
    tenant = serializers.PrimaryKeyRelatedField(
        queryset=Tenant.objects.filter(is_active=True),
        required=False,
    )
    tenant_slug = serializers.CharField(source='tenant.slug', read_only=True)
    tenant_name = serializers.CharField(source='tenant.company_name', read_only=True)
    platform_display = serializers.CharField(source='get_platform_display', read_only=True)
    content_pillar_display = serializers.CharField(source='get_content_pillar_display', read_only=True)
    format_display = serializers.CharField(source='get_format_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    display_title = serializers.CharField(read_only=True)
    shortlink_path = serializers.SerializerMethodField()
    snapshot_count = serializers.SerializerMethodField()
    latest_snapshot = serializers.SerializerMethodField()
    created_by = serializers.PrimaryKeyRelatedField(read_only=True)
    created_by_username = serializers.SerializerMethodField()

    class Meta:
        model = ContentItem
        fields = [
            'id',
            'tenant',
            'tenant_slug',
            'tenant_name',
            'platform',
            'platform_display',
            'content_pillar',
            'content_pillar_display',
            'format',
            'format_display',
            'title',
            'display_title',
            'hook_text',
            'script_body',
            'status',
            'status_display',
            'scheduled_date',
            'published_at',
            'post_url',
            'target_url',
            'utm_code',
            'shortlink_path',
            'snapshot_count',
            'latest_snapshot',
            'created_by',
            'created_by_username',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_by', 'created_at', 'updated_at']
        extra_kwargs = {
            'title': {'required': False, 'allow_blank': True},
            'script_body': {'required': False, 'allow_blank': True},
            'scheduled_date': {'required': False, 'allow_null': True},
            'published_at': {'required': False, 'allow_null': True},
            'post_url': {'required': False, 'allow_blank': True},
            'target_url': {'required': False, 'allow_blank': True},
            'utm_code': {'required': False, 'allow_blank': True},
        }

    def get_shortlink_path(self, obj) -> str:
        return f"/r/{obj.utm_code}/" if obj.utm_code else ""

    def get_snapshot_count(self, obj) -> int:
        return len(obj.snapshots.all())

    def get_latest_snapshot(self, obj):
        snapshots = list(obj.snapshots.all())
        if not snapshots:
            return None
        latest = max(snapshots, key=lambda s: (s.recorded_at, s.id))
        baseline = obj.published_at
        if baseline is None:
            earliest = min(snapshots, key=lambda s: (s.recorded_at, s.id))
            baseline = earliest.recorded_at
        day_offset = _compute_snapshot_day_offset(latest.recorded_at, baseline)
        return {
            'id': latest.id,
            'recorded_at': latest.recorded_at.isoformat() if latest.recorded_at else None,
            'day_offset': day_offset,
            'offset_label': f"H+{day_offset}",
            'views': latest.views,
            'likes': latest.likes,
            'comments': latest.comments,
            'shares': latest.shares,
            'saves': latest.saves,
            'engagement_total': int(latest.engagement_total),
            'engagement_rate_pct': float(latest.engagement_rate_pct),
            'extraction_source': latest.extraction_source,
        }

    def get_created_by_username(self, obj) -> str:
        return obj.created_by.username if obj.created_by else ''

    def validate_hook_text(self, value: str) -> str:
        cleaned = (value or '').strip()
        if not cleaned:
            raise serializers.ValidationError('hook_text wajib diisi.')
        return cleaned

    def validate_utm_code(self, value: str) -> str:
        cleaned = (value or '').strip()
        if not cleaned:
            if self.instance is not None:
                return self.instance.utm_code
            return ''
        if not UTM_CODE_RE.match(cleaned):
            raise serializers.ValidationError(
                'utm_code harus 3-64 karakter alfanumerik, underscore (_), atau hyphen (-).'
            )
        qs = ContentItem.objects.filter(utm_code=cleaned)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError('utm_code sudah digunakan oleh konten lain.')
        return cleaned

    def create(self, validated_data):
        if validated_data.get('status') == 'published' and not validated_data.get('published_at'):
            validated_data['published_at'] = timezone.now()
        return super().create(validated_data)

    def update(self, instance, validated_data):
        new_status = validated_data.get('status', instance.status)
        if new_status == 'published' and 'published_at' not in validated_data and instance.published_at is None:
            validated_data['published_at'] = timezone.now()
        return super().update(instance, validated_data)
