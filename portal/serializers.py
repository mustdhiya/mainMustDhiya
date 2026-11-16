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
