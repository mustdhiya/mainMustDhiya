from django.urls import path
from . import views, omnichannel_views

app_name = 'portal'

urlpatterns = [
    # 1. Public Marketing & Direct Response Funnel
    path('', views.landing_page_view, name='landing'),
    path('lead/submit/', views.submit_audit_lead_view, name='submit_lead'),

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
]
