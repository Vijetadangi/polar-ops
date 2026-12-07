"""Root URL configuration for POLAR OPS."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("django-admin/", admin.site.urls),
    path("", include("apps.stations.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("personnel/", include("apps.personnel.urls")),
    path("operations/", include("apps.operations.urls")),
    path("assets/", include("apps.assets.urls")),
    path("inventory/", include("apps.inventory.urls")),
    path("incidents/", include("apps.incidents.urls")),
    path("telemetry/", include("apps.telemetry.urls")),
    path("documents/", include("apps.documents.urls")),
    path("reports/", include("apps.reports.urls")),
]
