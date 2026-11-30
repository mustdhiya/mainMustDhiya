from django.urls import path
from . import socify_views

urlpatterns = [
    path(
        'api/v1/socify/contents/',
        socify_views.ContentItemListCreateAPIView.as_view(),
        name='api_socify_contents',
    ),
    path(
        'api/v1/socify/contents/<int:pk>/',
        socify_views.ContentItemDetailAPIView.as_view(),
        name='api_socify_content_detail',
    ),
    path(
        'api/v1/socify/contents/<int:pk>/snapshots/',
        socify_views.ContentMetricsSnapshotListCreateAPIView.as_view(),
        name='api_socify_content_snapshots',
    ),
]
