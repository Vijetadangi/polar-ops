from django.contrib import admin

from apps.incidents.models import Incident, IncidentUpdate


@admin.register(Incident)
class IncidentAdmin(admin.ModelAdmin):
    list_display = ("tracking_id", "station", "category", "severity", "status", "escalation_level", "reported_at")
    list_filter = ("station", "severity", "status", "escalation_level")

    def has_delete_permission(self, request, obj=None):
        if obj and obj.severity in (Incident.Severity.HIGH, Incident.Severity.CRITICAL):
            return False
        return super().has_delete_permission(request, obj)


@admin.register(IncidentUpdate)
class IncidentUpdateAdmin(admin.ModelAdmin):
    list_display = ("incident", "author", "status_after", "is_correction", "created_at")
