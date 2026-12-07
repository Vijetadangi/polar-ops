from django.urls import path

from apps.reports import views

app_name = "reports"

urlpatterns = [
    path("", views.operational_summary, name="operational_summary"),
    path("analytics/", views.analytics_view, name="analytics"),
    path("export/csv/", views.export_csv, name="export_csv"),
    path("export/pdf/", views.export_pdf, name="export_pdf"),
    path("audit/", views.audit_log_list, name="audit_log"),
]
