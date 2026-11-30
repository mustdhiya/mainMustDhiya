"""URL routes for Socify AI Extractor & AI Strategist APIs (Milestone M3)."""

from django.urls import path
from . import socify_ai_views

urlpatterns = [
    path(
        'api/v1/socify/extractor/analyze/',
        socify_ai_views.SocifyExtractorAnalyzeAPIView.as_view(),
        name='socify_extractor_analyze',
    ),
    path(
        'api/v1/socify/extractor/confirm/',
        socify_ai_views.SocifyExtractorConfirmAPIView.as_view(),
        name='socify_extractor_confirm',
    ),
    path(
        'api/v1/socify/strategist/evaluate/',
        socify_ai_views.SocifyStrategistEvaluateAPIView.as_view(),
        name='socify_strategist_evaluate',
    ),
    path(
        'api/v1/socify/strategist/generate/',
        socify_ai_views.SocifyStrategistGenerateAPIView.as_view(),
        name='socify_strategist_generate',
    ),
]
