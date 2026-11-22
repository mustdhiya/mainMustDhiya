from django.utils import timezone
from rest_framework import serializers
from .models import (
    SubscriptionPackage,
    Tenant,
    UserProfile,
    UsageQuota,
    InstructionTicket,
    RevisionLog,
    ReportDocument,
    KnowledgeBaseEmbedding,
    AuditLeadRequest,
    OmnichannelCSConfig,
    OmnichannelChatSession,
)


class SubscriptionPackageSerializer(serializers.ModelSerializer):
    tco_savings_percentage = serializers.IntegerField(read_only=True)

    class Meta:
        model = SubscriptionPackage
        fields = [
            'id',
            'code',
            'name',
            'tagline',
            'monthly_price',
            'monthly_price_display',
            'setup_fee',
            'setup_fee_display',
            'estimated_internal_team_cost',
            'tco_savings_percentage',
            'poster_quota',
            'video_quota',
            'automation_quota',
            'guaranteed_sla_minutes',
            'max_minor_revisions',
            'features_json',
            'is_popular',
        ]


class UsageQuotaSerializer(serializers.ModelSerializer):
    poster_remaining = serializers.IntegerField(read_only=True)
    poster_usage_percent = serializers.IntegerField(read_only=True)
    poster_remaining_percent = serializers.IntegerField(read_only=True)
    video_remaining = serializers.IntegerField(read_only=True)
    video_usage_percent = serializers.IntegerField(read_only=True)
    video_remaining_percent = serializers.IntegerField(read_only=True)
    automation_remaining = serializers.IntegerField(read_only=True)
    automation_remaining_percent = serializers.IntegerField(read_only=True)

    class Meta:
        model = UsageQuota
        fields = [
            'id',
            'tenant',
            'period_month',
            'is_current',
            'poster_total',
            'poster_used',
            'poster_remaining',
            'poster_usage_percent',
            'poster_remaining_percent',
            'video_total',
            'video_used',
            'video_remaining',
            'video_usage_percent',
            'video_remaining_percent',
            'automation_total',
            'automation_used',
            'automation_remaining',
            'automation_remaining_percent',
            'wa_response_avg_minutes',
            'wa_uptime_percent',
            'wa_monthly_chats_handled',
            'wa_ai_resolved_percent',
            'max_revisions_per_item',
            'total_minor_revisions_used',
            'change_order_count',
            'updated_at',
        ]


class TenantSerializer(serializers.ModelSerializer):
    package_detail = SubscriptionPackageSerializer(source='package', read_only=True)
    current_quota = UsageQuotaSerializer(read_only=True)

    class Meta:
        model = Tenant
        fields = [
            'id',
            'company_name',
            'slug',
            'industry_type',
            'nib_or_reg_number',
            'whatsapp_business_number',
            'package',
            'package_detail',
            'spoc_name',
            'spoc_role',
            'batch_calendar_status',
            'batch_calendar_month',
            'evolution_stage',
            'business_description',
            'target_audience',
            'brand_voice',
            'marketing_strategy',
            'content_guidelines',
            'visual_identity_notes',
            'is_onboarding_completed',
            'contract_start_date',
            'is_active',
            'current_quota',
        ]


class RevisionLogSerializer(serializers.ModelSerializer):
    requested_by_name = serializers.SerializerMethodField()

    class Meta:
        model = RevisionLog
        fields = [
            'id',
            'ticket',
            'revision_number',
            'requested_by',
            'requested_by_name',
            'notes',
            'triggered_change_order',
            'created_at',
        ]
        read_only_fields = ['revision_number', 'triggered_change_order', 'created_at']

    def get_requested_by_name(self, obj):
        if obj.requested_by:
            return obj.requested_by.get_full_name() or obj.requested_by.username
        return 'Owner / Client'


class InstructionTicketSerializer(serializers.ModelSerializer):
    division_display = serializers.CharField(source='get_division_display', read_only=True)
    priority_display = serializers.CharField(source='get_priority_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    quota_category_display = serializers.CharField(source='get_quota_category_display', read_only=True)
    status_step_index = serializers.IntegerField(read_only=True)
    status_progress_percent = serializers.IntegerField(read_only=True)
    tenant_name = serializers.CharField(source='tenant.company_name', read_only=True)
    revisions = RevisionLogSerializer(many=True, read_only=True)

    class Meta:
        model = InstructionTicket
        fields = [
            'id',
            'ticket_number',
            'tenant',
            'tenant_name',
            'assigned_spoc',
            'division',
            'division_display',
            'quota_category',
            'quota_category_display',
            'title',
            'description',
            'attachment',
            'attachment_reference_name',
            'priority',
            'priority_display',
            'status',
            'status_display',
            'status_step_index',
            'status_progress_percent',
            'revision_count',
            'max_allowed_revisions',
            'is_change_order',
            'quota_deducted',
            'completed_at',
            'created_at',
            'updated_at',
            'revisions',
        ]
        read_only_fields = [
            'ticket_number',
            'revision_count',
            'is_change_order',
            'quota_deducted',
            'completed_at',
            'created_at',
            'updated_at',
        ]


class ReportDocumentSerializer(serializers.ModelSerializer):
    report_type_display = serializers.CharField(source='get_report_type_display', read_only=True)
    tenant_name = serializers.CharField(source='tenant.company_name', read_only=True)

    class Meta:
        model = ReportDocument
        fields = [
            'id',
            'tenant',
            'tenant_name',
            'report_type',
            'report_type_display',
            'title',
            'period_label',
            'document_number',
            'wa_chats_total',
            'sales_conversions_count',
            'conversion_rate_percent',
            'published_contents_count',
            'traffic_growth_percent',
            'internal_team_estimated_cost',
            'mdt_retainer_cost',
            'tco_savings_amount',
            'tco_savings_percent',
            'executive_summary',
            'next_month_strategy',
            'highlights_json',
            'published_at',
        ]


class KnowledgeBaseEmbeddingSerializer(serializers.ModelSerializer):
    class Meta:
        model = KnowledgeBaseEmbedding
        fields = [
            'id',
            'tenant',
            'category',
            'question_pattern',
            'approved_answer',
            'embedding_model',
            'vector_preview',
            'is_synced_to_flowise',
            'updated_at',
        ]


class AuditLeadRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLeadRequest
        fields = [
            'id',
            'request_type',
            'owner_name',
            'business_name',
            'industry',
            'whatsapp_number',
            'target_cs_whatsapp',
            'selected_package_code',
            'ctv_keyword',
            'notes',
            'created_at',
        ]


class OmnichannelCSConfigSerializer(serializers.ModelSerializer):
    channel_display = serializers.CharField(source='get_channel_display', read_only=True)
    auto_reply_mode_display = serializers.CharField(source='get_auto_reply_mode_display', read_only=True)
    tenant_slug = serializers.CharField(source='tenant.slug', read_only=True)
    tenant_name = serializers.CharField(source='tenant.company_name', read_only=True)
    has_custom_webhook_secret = serializers.SerializerMethodField()

    class Meta:
        model = OmnichannelCSConfig
        fields = [
            'id',
            'tenant',
            'tenant_slug',
            'tenant_name',
            'channel',
            'channel_display',
            'is_enabled',
            'auto_reply_mode',
            'auto_reply_mode_display',
            'channel_identifier',
            'ai_persona_prompt',
            'use_business_dna',
            'greeting_message',
            'fallback_message',
            'follow_up_keywords',
            'escalation_target',
            'sla_target_minutes',
            'webhook_secret',
            'has_custom_webhook_secret',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'tenant', 'channel', 'created_at', 'updated_at']
        extra_kwargs = {
            'webhook_secret': {'write_only': True, 'required': False, 'allow_blank': True},
        }

    def get_has_custom_webhook_secret(self, obj) -> bool:
        return bool((obj.webhook_secret or '').strip())


class OmnichannelChatSessionSerializer(serializers.ModelSerializer):
    channel_display = serializers.CharField(source='get_channel_display', read_only=True)
    status_display = serializers.CharField(source='get_status_display', read_only=True)
    tenant_slug = serializers.CharField(source='tenant.slug', read_only=True)
    tenant_name = serializers.CharField(source='tenant.company_name', read_only=True)
    follow_up_label = serializers.CharField(read_only=True)

    class Meta:
        model = OmnichannelChatSession
        fields = [
            'id',
            'tenant',
            'tenant_slug',
            'tenant_name',
            'config',
            'channel',
            'channel_display',
            'external_session_id',
            'customer_name',
            'customer_handle',
            'status',
            'status_display',
            'needs_follow_up',
            'follow_up_resolved',
            'follow_up_label',
            'follow_up_reason',
            'last_message_preview',
            'ai_summary',
            'transcript_json',
            'message_count',
            'ai_handled',
            'source',
            'started_at',
            'last_message_at',
            'ended_at',
            'created_at',
            'updated_at',
        ]
        read_only_fields = [
            'id',
            'tenant',
            'config',
            'channel',
            'external_session_id',
            'source',
            'started_at',
            'created_at',
            'updated_at',
        ]

    def update(self, instance, validated_data):
        new_status = validated_data.get('status', instance.status)
        if new_status == 'COMPLETED' and not instance.ended_at and 'ended_at' not in validated_data:
            validated_data['ended_at'] = timezone.now()
        elif new_status == 'ONGOING' and 'ended_at' not in validated_data:
            validated_data['ended_at'] = None
        return super().update(instance, validated_data)
