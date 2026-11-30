from django.contrib import admin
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
    WhatsAppLead,
    WhatsAppMessageLog,
    ContentItem,
    ContentMetricsSnapshot,
    AttributionEvent,
    BrandInsightMemory,
    ContentToolkitProfile,
    AdSpyItem,
    ToolkitContentPlan,
)


@admin.register(SubscriptionPackage)
class SubscriptionPackageAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'monthly_price_display', 'setup_fee_display', 'poster_quota', 'video_quota', 'guaranteed_sla_minutes')
    ordering = ('sort_order',)


@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ('company_name', 'package', 'spoc_name', 'batch_calendar_status', 'evolution_stage', 'is_active')
    list_filter = ('package', 'batch_calendar_status', 'is_active')
    search_fields = ('company_name', 'nib_or_reg_number')


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'role', 'tenant', 'job_title', 'phone_whatsapp')
    list_filter = ('role', 'tenant')


@admin.register(UsageQuota)
class UsageQuotaAdmin(admin.ModelAdmin):
    list_display = (
        'tenant',
        'period_month',
        'poster_used',
        'poster_total',
        'video_used',
        'video_total',
        'wa_response_avg_minutes',
        'wa_uptime_percent',
        'change_order_count',
    )
    list_filter = ('is_current', 'period_month')


class RevisionLogInline(admin.TabularInline):
    model = RevisionLog
    extra = 0


@admin.register(InstructionTicket)
class InstructionTicketAdmin(admin.ModelAdmin):
    list_display = (
        'ticket_number',
        'tenant',
        'division',
        'quota_category',
        'title',
        'priority',
        'status',
        'revision_count',
        'is_change_order',
        'quota_deducted',
    )
    list_filter = ('status', 'division', 'priority', 'is_change_order', 'quota_deducted')
    search_fields = ('ticket_number', 'title', 'description')
    inlines = [RevisionLogInline]


@admin.register(ReportDocument)
class ReportDocumentAdmin(admin.ModelAdmin):
    list_display = ('document_number', 'tenant', 'report_type', 'period_label', 'tco_savings_percent', 'published_at')
    list_filter = ('report_type', 'tenant')


@admin.register(KnowledgeBaseEmbedding)
class KnowledgeBaseEmbeddingAdmin(admin.ModelAdmin):
    list_display = ('tenant', 'category', 'question_pattern', 'embedding_model', 'is_synced_to_flowise')
    list_filter = ('tenant', 'is_synced_to_flowise')


@admin.register(AuditLeadRequest)
class AuditLeadRequestAdmin(admin.ModelAdmin):
    list_display = ('business_name', 'owner_name', 'request_type', 'whatsapp_number', 'ctv_keyword', 'created_at')
    list_filter = ('request_type', 'ctv_keyword')


@admin.register(OmnichannelCSConfig)
class OmnichannelCSConfigAdmin(admin.ModelAdmin):
    list_display = (
        'tenant',
        'channel',
        'is_enabled',
        'auto_reply_mode',
        'channel_identifier',
        'use_business_dna',
        'sla_target_minutes',
        'updated_at',
    )
    list_filter = ('channel', 'is_enabled', 'auto_reply_mode', 'use_business_dna', 'tenant')
    search_fields = ('tenant__company_name', 'channel_identifier', 'escalation_target')
    readonly_fields = ('created_at', 'updated_at')


@admin.register(OmnichannelChatSession)
class OmnichannelChatSessionAdmin(admin.ModelAdmin):
    list_display = (
        'external_session_id',
        'tenant',
        'channel',
        'customer_name',
        'status',
        'needs_follow_up',
        'follow_up_resolved',
        'message_count',
        'ai_handled',
        'source',
        'last_message_at',
    )
    list_filter = (
        'channel',
        'status',
        'needs_follow_up',
        'follow_up_resolved',
        'ai_handled',
        'source',
        'tenant',
    )
    search_fields = (
        'external_session_id',
        'customer_name',
        'customer_handle',
        'follow_up_reason',
        'last_message_preview',
        'ai_summary',
    )
    readonly_fields = ('created_at', 'updated_at')


class WhatsAppMessageLogInline(admin.TabularInline):
    model = WhatsAppMessageLog
    extra = 0
    readonly_fields = ('timestamp',)


@admin.register(WhatsAppLead)
class WhatsAppLeadAdmin(admin.ModelAdmin):
    list_display = (
        'phone_number',
        'display_name',
        'tenant',
        'funnel_status',
        'handoff_status',
        'confidence_score',
        'first_response_time_sec',
        'source_channel',
        'updated_at',
    )
    list_filter = ('funnel_status', 'handoff_status', 'source_channel', 'tenant')
    search_fields = ('phone_number', 'display_name')
    readonly_fields = ('created_at', 'updated_at', 'verified_closing_at')
    inlines = [WhatsAppMessageLogInline]


@admin.register(WhatsAppMessageLog)
class WhatsAppMessageLogAdmin(admin.ModelAdmin):
    list_display = ('lead', 'sender', 'n8n_execution_id', 'timestamp')
    list_filter = ('sender', 'lead__tenant')
    search_fields = ('lead__phone_number', 'lead__display_name', 'message_text', 'n8n_execution_id')


class ContentMetricsSnapshotInline(admin.TabularInline):
    model = ContentMetricsSnapshot
    extra = 0
    fields = (
        'recorded_at',
        'day_label',
        'views',
        'likes',
        'comments',
        'shares',
        'saves',
        'engagement_total',
        'extraction_source',
    )
    readonly_fields = ('day_label', 'engagement_total', 'created_at')


@admin.register(ContentItem)
class ContentItemAdmin(admin.ModelAdmin):
    list_display = (
        'display_title',
        'tenant',
        'platform',
        'content_pillar',
        'format',
        'status',
        'utm_code',
        'scheduled_date',
        'published_at',
    )
    list_filter = ('platform', 'content_pillar', 'format', 'status', 'tenant')
    search_fields = ('title', 'hook_text', 'utm_code', 'post_url', 'tenant__company_name')
    readonly_fields = ('created_at', 'updated_at')
    inlines = [ContentMetricsSnapshotInline]


@admin.register(ContentMetricsSnapshot)
class ContentMetricsSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        'content',
        'recorded_at',
        'day_label',
        'views',
        'engagement_total',
        'avg_watch_time_sec',
        'retention_3s_pct',
        'extraction_source',
    )
    list_filter = ('extraction_source', 'content__platform', 'content__tenant')
    search_fields = ('content__title', 'content__hook_text', 'content__utm_code')
    readonly_fields = ('day_label', 'engagement_total', 'created_at')


@admin.register(AttributionEvent)
class AttributionEventAdmin(admin.ModelAdmin):
    list_display = (
        'event_type',
        'tenant',
        'content',
        'wa_lead',
        'lead_phone',
        'lead_name',
        'deal_value',
        'source_channel',
        'occurred_at',
    )
    list_filter = ('event_type', 'source_channel', 'tenant')
    search_fields = ('content__utm_code', 'content__hook_text', 'lead_phone', 'lead_name')
    raw_id_fields = ('content', 'wa_lead')


@admin.register(BrandInsightMemory)
class BrandInsightMemoryAdmin(admin.ModelAdmin):
    list_display = (
        'tenant',
        'performance_tier',
        'content',
        'engagement_rate_pct',
        'roi_score',
        'hook_pattern',
        'created_at',
    )
    list_filter = ('performance_tier', 'tenant')
    search_fields = ('insight_summary', 'hook_pattern', 'recommended_action', 'content__utm_code')
    readonly_fields = ('created_at',)


@admin.register(ContentToolkitProfile)
class ContentToolkitProfileAdmin(admin.ModelAdmin):
    list_display = ('tenant', 'niche_final', 'persona_name', 'analysis_mode', 'is_published_to_client', 'last_analyzed_at')
    list_filter = ('analysis_mode', 'is_published_to_client')
    search_fields = ('tenant__company_name', 'niche_final', 'persona_name')


@admin.register(AdSpyItem)
class AdSpyItemAdmin(admin.ModelAdmin):
    list_display = ('ad_title', 'tenant', 'platform', 'niche', 'status', 'is_trending', 'product_opportunity_score', 'analysis_source', 'is_published_to_client')
    list_filter = ('platform', 'status', 'is_trending', 'analysis_source', 'is_published_to_client', 'tenant')
    search_fields = ('ad_title', 'advertiser_name', 'product_name', 'brand_domain')


@admin.register(ToolkitContentPlan)
class ToolkitContentPlanAdmin(admin.ModelAdmin):
    list_display = ('topic', 'tenant', 'funnel_layer', 'platform', 'status', 'views', 'save_rate_pct', 'verdict', 'is_published_to_client')
    list_filter = ('funnel_layer', 'status', 'verdict', 'is_published_to_client', 'tenant')
    search_fields = ('topic', 'hook_text', 'learning_notes')
