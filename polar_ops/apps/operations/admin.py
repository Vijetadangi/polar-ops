from django.contrib import admin

from apps.operations.models import ShiftLog, Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ("title", "station", "task_type", "priority", "status", "assigned_to", "due_date")
    list_filter = ("station", "task_type", "priority", "status")


@admin.register(ShiftLog)
class ShiftLogAdmin(admin.ModelAdmin):
    list_display = ("shift_label", "station", "author", "created_at")
    list_filter = ("station",)
