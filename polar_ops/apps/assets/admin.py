from django.contrib import admin

from apps.assets.models import Asset, AssetInspection


@admin.register(Asset)
class AssetAdmin(admin.ModelAdmin):
    list_display = ("asset_tag", "name", "station", "category", "condition", "next_inspection_due")
    list_filter = ("station", "category", "condition")


@admin.register(AssetInspection)
class AssetInspectionAdmin(admin.ModelAdmin):
    list_display = ("asset", "inspector", "inspected_at", "condition_observed")
    list_filter = ("condition_observed", "asset__station")
