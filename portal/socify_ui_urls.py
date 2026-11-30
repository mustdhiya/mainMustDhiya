"""Socify SPOC UI & Operational Export URLs (Milestone M4 & M5)."""

from django.urls import path
from . import socify_ui_views

urlpatterns = [
    path('dashboard/socify/', socify_ui_views.socify_dashboard_view, name='socify_dashboard'),
    path('dashboard/socify/report/print/', socify_ui_views.socify_report_print_view, name='socify_report_print'),
    path('dashboard/socify/report/csv/', socify_ui_views.socify_report_csv_view, name='socify_report_csv'),
    path('dashboard/socify/report/save-document/', socify_ui_views.socify_save_report_document_view, name='socify_report_save_document'),
]
