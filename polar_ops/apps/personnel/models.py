from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.stations.models import Station


class PersonnelProfile(models.Model):
    """Expedition personnel roster profile scoped to a station (FR-04)."""

    class ShiftStatus(models.TextChoices):
        CHECKED_IN = "CHECKED_IN", "Checked In"
        ON_DUTY = "ON_DUTY", "On Duty"
        OFF_DUTY = "OFF_DUTY", "Off Duty"
        STANDBY = "STANDBY", "Standby"
        ROTATED_OUT = "ROTATED_OUT", "Rotated Out"

    class Availability(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        FIELD_WORK = "FIELD_WORK", "In Field"
        REST = "REST", "Rest Period"
        UNAVAILABLE = "UNAVAILABLE", "Unavailable"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="personnel_profile",
    )
    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="personnel",
    )
    expedition_code = models.CharField(max_length=32, unique=True)
    full_name = models.CharField(max_length=120)
    role_title = models.CharField(max_length=100)
    email = models.EmailField(blank=True)
    contact_info = models.CharField(max_length=100, blank=True)
    duty_period_start = models.DateField()
    duty_period_end = models.DateField()
    shift_status = models.CharField(
        max_length=20,
        choices=ShiftStatus.choices,
        default=ShiftStatus.CHECKED_IN,
    )
    availability = models.CharField(
        max_length=20,
        choices=Availability.choices,
        default=Availability.AVAILABLE,
    )
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "personnel_profile"
        ordering = ["station", "full_name"]

    def clean(self):
        if self.duty_period_start and self.duty_period_end:
            if self.duty_period_end < self.duty_period_start:
                raise ValidationError(
                    {"duty_period_end": "Duty end date cannot be earlier than start date."}
                )

    @property
    def duty_period(self) -> str:
        return f"{self.duty_period_start:%Y-%m-%d} to {self.duty_period_end:%Y-%m-%d}"

    def __str__(self) -> str:
        return f"{self.full_name} [{self.expedition_code}]"


class DutyAssignment(models.Model):
    """Daily shift / duty schedule assignment."""

    personnel = models.ForeignKey(
        PersonnelProfile,
        on_delete=models.CASCADE,
        related_name="duty_assignments",
    )
    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="duty_assignments",
    )
    shift_name = models.CharField(max_length=80)
    shift_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    notes = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-shift_date", "start_time"]

    def __str__(self) -> str:
        return f"{self.personnel.full_name} - {self.shift_name} ({self.shift_date})"
