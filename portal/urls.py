from django.urls import include, path
from . import views, omnichannel_views, cs_wa_views, toolkit_views, feed_studio_views, super_admin_views

app_name = 'portal'

urlpatterns = [
    # 1. Public Marketing & Direct Response Funnel
    path('', views.landing_page_view, name='landing'),
    path('api/v1/landing/wysiwyg/save/', views.save_landing_wysiwyg_view, name='api_landing_wysiwyg_save'),
    path('portofolio-bukti-tf/', views.proof_portfolio_view, name='proof_portfolio'),
    path('tim/<str:member_slug>/', views.team_portfolio_view, name='team_portfolio'),
    path('lead/submit/', views.submit_audit_lead_view, name='submit_lead'),
    path('healthz/', views.healthz_view, name='healthz'),
    path('robots.txt', views.robots_txt_view, name='robots_txt'),
    path('sitemap.xml', views.sitemap_xml_view, name='sitemap_xml'),
    path('kebijakan-privasi/', views.privacy_policy_view, name='privacy_policy'),
    path('syarat-ketentuan/', views.terms_conditions_view, name='terms_conditions'),

    # 2. Dedicated Multi-Tenant Login & Quick Demo Switcher
    path('login/', views.portal_login_view, name='login'),
    path('login/demo/<str:username>/', views.quick_demo_login_view, name='demo_login'),
    path('logout/', views.portal_logout_view, name='logout'),

    # 3. Client & SPOC Operational Portal (/dashboard)
    path('dashboard/', views.dashboard_view, name='dashboard'),
    path('dashboard/business-config/update/', views.update_business_config_view, name='update_business_config'),
    path('dashboard/tickets/create/', views.create_ticket_view, name='create_ticket'),
    path('dashboard/tickets/<int:ticket_id>/status/', views.transition_ticket_status_view, name='transition_ticket'),
    path('dashboard/tickets/<int:ticket_id>/revision/', views.request_ticket_revision_view, name='request_revision'),
    path('dashboard/calendar/status/', views.update_batch_calendar_view, name='update_calendar'),
    path('dashboard/tickets/reset-demo/', views.reset_demo_tickets_view, name='reset_demo_tickets'),
    path('dashboard/reports/<int:report_id>/download/', views.download_report_document_view, name='download_report'),

    # 4. Clean REST API Endpoints (DRF)
    path('api/v1/packages/', views.PackageListAPIView.as_view(), name='api_packages'),
    path('api/v1/tenants/', views.TenantListAPIView.as_view(), name='api_tenants'),
    path('api/v1/quotas/', views.UsageQuotaAPIView.as_view(), name='api_quotas'),
    path('api/v1/tickets/', views.InstructionTicketListCreateAPIView.as_view(), name='api_tickets'),
    path('api/v1/tickets/<int:pk>/transition/', views.InstructionTicketTransitionAPIView.as_view(), name='api_ticket_transition'),
    path('api/v1/tickets/<int:pk>/revision/', views.InstructionTicketRevisionAPIView.as_view(), name='api_ticket_revision'),
    path('api/v1/reports/', views.ReportDocumentListAPIView.as_view(), name='api_reports'),
    path('api/v1/leads/', views.AuditLeadCreateAPIView.as_view(), name='api_leads'),

    # 5. Omnichannel AI CS Configuration, Simulation, Audit & Webhook
    path('dashboard/omnichannel/config/update/', omnichannel_views.update_omnichannel_config_view, name='omnichannel_config_update'),
    path('dashboard/omnichannel/simulate/', omnichannel_views.simulate_omnichannel_chat_view, name='omnichannel_simulate'),
    path('dashboard/omnichannel/sessions/<int:session_id>/update/', omnichannel_views.update_omnichannel_session_view, name='omnichannel_session_update'),
    path('api/v1/omnichannel/webhook/', omnichannel_views.OmnichannelWebhookAPIView.as_view(), name='api_omnichannel_webhook'),
    path('api/v1/omnichannel/configs/', omnichannel_views.OmnichannelCSConfigListAPIView.as_view(), name='api_omnichannel_configs'),
    path('api/v1/omnichannel/configs/<int:pk>/', omnichannel_views.OmnichannelCSConfigDetailAPIView.as_view(), name='api_omnichannel_config_detail'),
    path('api/v1/omnichannel/sessions/', omnichannel_views.OmnichannelChatSessionListAPIView.as_view(), name='api_omnichannel_sessions'),
    path('api/v1/omnichannel/sessions/<int:pk>/', omnichannel_views.OmnichannelChatSessionDetailAPIView.as_view(), name='api_omnichannel_session_detail'),

    # 6. Multi-Tenant CS WA Lead Funnel & Direct WAHA / n8n-Flowise Webhook Engine
    path('dashboard/cs-wa-funnel/', cs_wa_views.cs_wa_funnel_view, name='cs_wa_funnel'),
    path('dashboard/cs-wa-funnel/config/', cs_wa_views.update_cs_wa_channel_config_view, name='cs_wa_config_update'),
    path('dashboard/cs-wa-funnel/waha-direct-bind/', cs_wa_views.bind_waha_direct_view, name='cs_wa_direct_bind'),
    path('dashboard/cs-wa-funnel/bot-control/global/', cs_wa_views.toggle_global_bot_view, name='cs_wa_bot_global'),
    path('dashboard/cs-wa-funnel/n8n-workflow/download/', cs_wa_views.download_n8n_workflow_view, name='cs_wa_n8n_download'),
    path('dashboard/cs-wa-funnel/n8n-workflow/deploy/', cs_wa_views.deploy_n8n_workflow_view, name='cs_wa_n8n_deploy'),
    path('dashboard/cs-wa-funnel/test-simulation/', cs_wa_views.test_simulation_webhook_view, name='cs_wa_test_simulation'),
    path('dashboard/cs-wa-funnel/report/print/', cs_wa_views.cs_wa_report_print_view, name='cs_wa_report_print'),
    path('dashboard/cs-wa-funnel/report/csv/', cs_wa_views.cs_wa_report_csv_view, name='cs_wa_report_csv'),
    path('api/v1/cs-wa/waha-direct/<slug:tenant_slug>/', cs_wa_views.WahaDirectWebhookAPIView.as_view(), name='api_cs_wa_waha_direct'),
    path('api/v1/cs-wa/webhooks/n8n-sync/', cs_wa_views.N8nFlowiseWebhookSyncAPIView.as_view(), name='api_cs_wa_n8n_sync'),
    path('api/v1/cs-wa/leads/<int:lead_id>/toggle-ai/', cs_wa_views.ToggleWhatsAppLeadAIAPIView.as_view(), name='api_cs_wa_toggle_ai'),
    path('api/v1/cs-wa/leads/<int:lead_id>/verify-closing/', cs_wa_views.VerifyWhatsAppClosingAPIView.as_view(), name='api_cs_wa_verify_closing'),
    path('api/v1/cs-wa/leads/<int:lead_id>/resolve-handoff/', cs_wa_views.ResolveWhatsAppHandoffAPIView.as_view(), name='api_cs_wa_resolve_handoff'),
    path('api/v1/cs-wa/leads/<int:lead_id>/messages/', cs_wa_views.WhatsAppLeadMessagesAPIView.as_view(), name='api_cs_wa_lead_messages'),
    path('api/v1/cs-wa/leads/<int:lead_id>/send-reply/', cs_wa_views.SendWhatsAppManualReplyAPIView.as_view(), name='api_cs_wa_send_reply'),

    # 7. Socify SPOC Content Analytics, Attribution & AI Strategist
    path('', include('portal.socify_urls')),
    path('', include('portal.socify_attribution_urls')),
    path('', include('portal.socify_ai_urls')),
    path('', include('portal.socify_ui_urls')),

    # 8. The Ultimate Content Toolkit & All-in-One Ads Intelligence (AdSpy AI)
    path('dashboard/toolkit/', toolkit_views.toolkit_dashboard_view, name='toolkit_dashboard'),
    path('dashboard/toolkit/profile/update/', toolkit_views.toolkit_profile_update_view, name='toolkit_profile_update'),
    path('dashboard/toolkit/ad/save/', toolkit_views.toolkit_ad_save_view, name='toolkit_ad_save'),
    path('dashboard/toolkit/tracker/save/', toolkit_views.toolkit_tracker_save_view, name='toolkit_tracker_save'),
    path('dashboard/toolkit/report/print/', toolkit_views.toolkit_report_print_view, name='toolkit_report_print'),
    path('dashboard/toolkit/report/csv/', toolkit_views.toolkit_report_csv_view, name='toolkit_report_csv'),
    path('api/v1/toolkit/ads/<int:ad_id>/analyze/', toolkit_views.AdSpyAnalyzeAPIView.as_view(), name='api_toolkit_ad_analyze'),
    path('api/v1/toolkit/ads/<int:ad_id>/toggle-collection/', toolkit_views.AdSpyToggleCollectionAPIView.as_view(), name='api_toolkit_ad_toggle_collection'),

    # 8b. Yearly Content Plan (Generate, Re-generate, Delete)
    path('dashboard/toolkit/yearly/generate/', toolkit_views.toolkit_yearly_generate_view, name='toolkit_yearly_generate'),
    path('dashboard/toolkit/yearly/progress/', toolkit_views.toolkit_yearly_progress_view, name='toolkit_yearly_progress'),
    path('dashboard/toolkit/yearly/regenerate-week/', toolkit_views.toolkit_yearly_regenerate_week_view, name='toolkit_yearly_regenerate_week'),
    path('dashboard/toolkit/yearly/delete/', toolkit_views.toolkit_yearly_delete_view, name='toolkit_yearly_delete'),

    # 8c. AI Competitor Research (Generate & Progress)
    path('dashboard/toolkit/competitor/generate/', toolkit_views.toolkit_competitor_generate_view, name='toolkit_competitor_generate'),
    path('dashboard/toolkit/competitor/progress/', toolkit_views.toolkit_competitor_progress_view, name='toolkit_competitor_progress'),

    # 9. AI Feed Studio Pro + Motion Feed + Poster Quota Enforcement
    path('dashboard/feed-studio/', feed_studio_views.feed_studio_view, name='feed_studio'),
    path('api/v1/feed-studio/save/', feed_studio_views.FeedStudioSaveAPIView.as_view(), name='api_feed_studio_save'),
    path('api/v1/feed-studio/generate-batch/', feed_studio_views.FeedStudioGenerateBatchAPIView.as_view(), name='api_feed_studio_generate_batch'),
    path('api/v1/feed-studio/generate-image/', feed_studio_views.FeedStudioGenerateSlideImageAPIView.as_view(), name='api_feed_studio_generate_image'),
    path('api/v1/feed-studio/generate-motion/', feed_studio_views.FeedStudioGenerateMotionAPIView.as_view(), name='api_feed_studio_generate_motion'),

    # 10. Super Admin Dashboard (cross-tenant prospek + bonus limit + onboarding + billing + API token manager)
    path('dashboard/super-admin/', super_admin_views.super_admin_dashboard_view, name='super_admin_dashboard'),
    path('dashboard/super-admin/executive-report/print/', super_admin_views.executive_report_print_view, name='super_admin_executive_report'),
    path('dashboard/super-admin/tenants/create/', super_admin_views.create_tenant_with_owner_view, name='super_admin_create_tenant'),
    path('dashboard/super-admin/tenants/<uuid:tenant_id>/update/', super_admin_views.update_tenant_view, name='super_admin_tenant_update'),
    path('dashboard/super-admin/tenants/<uuid:tenant_id>/toggle-ai/', super_admin_views.toggle_tenant_ai_view, name='super_admin_tenant_toggle_ai'),
    path('dashboard/super-admin/accounts/create/', super_admin_views.create_account_view, name='super_admin_account_create'),
    path('dashboard/super-admin/accounts/<int:user_id>/update/', super_admin_views.update_account_view, name='super_admin_account_update'),
    path('dashboard/super-admin/accounts/<int:user_id>/reset-password/', super_admin_views.reset_account_password_view, name='super_admin_account_reset_password'),
    path('dashboard/super-admin/accounts/<int:user_id>/toggle/', super_admin_views.toggle_account_active_view, name='super_admin_account_toggle'),
    path('dashboard/super-admin/quotas/rollover/', super_admin_views.rollover_monthly_quotas_view, name='super_admin_quota_rollover'),
    path('dashboard/super-admin/website-leads/<int:lead_id>/status/', super_admin_views.update_website_lead_status_view, name='super_admin_web_lead_status'),
    path('dashboard/super-admin/tickets/<int:ticket_id>/status/', super_admin_views.update_ticket_status_super_admin_view, name='super_admin_ticket_status'),
    path('dashboard/super-admin/reports/publish/', super_admin_views.publish_report_document_view, name='super_admin_report_publish'),
    path('dashboard/super-admin/packages/<int:package_id>/update/', super_admin_views.update_subscription_package_view, name='super_admin_package_update'),
    path('dashboard/super-admin/revenue-config/save/', super_admin_views.save_revenue_config_view, name='super_admin_revenue_config'),
    path('dashboard/super-admin/divisions/assign/', super_admin_views.assign_division_view, name='super_admin_division_assign'),
    path('dashboard/super-admin/divisions/<int:assignment_id>/toggle/', super_admin_views.toggle_division_assignment_view, name='super_admin_division_toggle'),
    path('dashboard/super-admin/leads/export-csv/', super_admin_views.export_super_admin_leads_csv_view, name='super_admin_leads_csv'),
    path('dashboard/super-admin/finance/export-csv/', super_admin_views.export_super_admin_finance_csv_view, name='super_admin_finance_csv'),
    path('dashboard/super-admin/billing/save/', super_admin_views.save_tenant_billing_view, name='super_admin_billing_save'),
    path('dashboard/super-admin/billing/<int:record_id>/invoice/', super_admin_views.print_billing_invoice_view, name='super_admin_billing_invoice'),
    path('dashboard/super-admin/bonus/<uuid:tenant_id>/', super_admin_views.grant_bonus_limit_view, name='super_admin_grant_bonus'),
    path('dashboard/super-admin/tokens/', super_admin_views.list_api_tokens_view, name='super_admin_tokens'),
    path('dashboard/super-admin/tokens/create/', super_admin_views.create_api_token_view, name='super_admin_token_create'),
    path('dashboard/super-admin/tokens/<int:token_id>/toggle/', super_admin_views.toggle_api_token_view, name='super_admin_token_toggle'),
]
