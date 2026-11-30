from django.urls import path
from . import socify_attribution_views

urlpatterns = [
    path(
        'r/<str:utm_code>/',
        socify_attribution_views.socify_shortlink_redirect_view,
        name='socify_shortlink_redirect',
    ),
    path(
        'api/v1/attribution/',
        socify_attribution_views.SocifyAttributionWebhookAPIView.as_view(),
        name='api_socify_attribution_webhook',
    ),
    path(
        'api/v1/socify/attribution/summary/',
        socify_attribution_views.SocifyAttributionSummaryAPIView.as_view(),
        name='api_socify_attribution_summary',
    ),
]
