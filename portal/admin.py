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
