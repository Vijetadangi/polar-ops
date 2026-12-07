from django.contrib import admin

from apps.personnel.models import DutyAssignment, PersonnelProfile


@admin.register(PersonnelProfile)
class PersonnelProfileAdmin(admin.ModelAdmin):
    list_display = ("expedition_code", "full_name", "station", "role_title", "shift_status", "is_active")
    list_filter = ("station", "shift_status", "is_active")


@admin.register(DutyAssignment)
class DutyAssignmentAdmin(admin.ModelAdmin):
    list_display = ("shift_date", "station", "personnel", "shift_name", "start_time", "end_time")
    list_filter = ("station", "shift_date")
