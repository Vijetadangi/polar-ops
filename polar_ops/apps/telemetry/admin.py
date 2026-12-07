from django.contrib import admin

from apps.telemetry.models import ExternalAdapterLog, SyncQueueItem, TelemetryReading


@admin.register(TelemetryReading)
class TelemetryReadingAdmin(admin.ModelAdmin):
    list_display = ("station", "metric", "value", "unit", "source", "data_quality", "observed_at")
    list_filter = ("station", "metric", "source", "data_quality", "is_out_of_range")


@admin.register(SyncQueueItem)
class SyncQueueItemAdmin(admin.ModelAdmin):
    list_display = ("client_generated_id", "station", "entity_type", "status", "retry_count", "created_at")
    list_filter = ("station", "status")


@admin.register(ExternalAdapterLog)
class ExternalAdapterLogAdmin(admin.ModelAdmin):
    list_display = ("created_at", "adapter_name", "station", "status")
    list_filter = ("adapter_name", "status")
