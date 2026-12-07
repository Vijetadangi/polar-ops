from django.contrib import admin

from apps.stations.models import Station


@admin.register(Station)
class StationAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "region", "status", "is_active", "updated_at")
    list_filter = ("status", "is_active")
