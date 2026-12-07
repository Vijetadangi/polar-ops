from django.contrib import admin

from apps.inventory.models import InventoryItem, InventoryTransaction, ReplenishmentRequest


@admin.register(InventoryItem)
class InventoryItemAdmin(admin.ModelAdmin):
    list_display = ("item_code", "name", "station", "balance", "minimum_threshold", "unit")
    list_filter = ("station", "category")


@admin.register(InventoryTransaction)
class InventoryTransactionAdmin(admin.ModelAdmin):
    list_display = ("created_at", "item", "movement_type", "quantity", "balance_after", "actor")
    list_filter = ("movement_type", "item__station")


@admin.register(ReplenishmentRequest)
class ReplenishmentRequestAdmin(admin.ModelAdmin):
    list_display = ("item", "station", "quantity_requested", "urgency", "status", "created_at")
    list_filter = ("station", "urgency", "status")
