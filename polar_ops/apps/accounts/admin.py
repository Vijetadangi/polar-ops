from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from apps.accounts.models import AuditEvent, Notification, SystemSetting, User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "role", "station_scope", "timezone_name", "is_active")
    list_filter = ("role", "station_scope", "is_active")
    fieldsets = BaseUserAdmin.fieldsets + (
        (
            "POLAR OPS Access & Locale",
            {"fields": ("role", "station_scope", "timezone_name", "designation", "phone")},
        ),
    )


@admin.register(AuditEvent)
class AuditEventAdmin(admin.ModelAdmin):
    list_display = ("created_at", "actor_username", "action", "object_type", "station", "summary")
    list_filter = ("action", "object_type", "station")
    readonly_fields = (
        "actor",
        "actor_username",
        "station",
        "action",
        "object_type",
        "object_id",
        "summary",
        "metadata",
        "ip_address",
        "created_at",
    )

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ("title", "recipient", "level", "station", "is_read", "created_at")
    list_filter = ("level", "is_read", "station")


@admin.register(SystemSetting)
class SystemSettingAdmin(admin.ModelAdmin):
    list_display = ("key", "value", "updated_at")
