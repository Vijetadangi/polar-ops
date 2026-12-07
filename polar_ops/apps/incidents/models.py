from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.accounts.validators import validate_safe_upload
from apps.stations.models import Station


class Incident(models.Model):
    """Operational and safety incident record (FR-08)."""

    class Category(models.TextChoices):
        SAFETY = "SAFETY", "Personnel / Station Safety"
        EQUIPMENT = "EQUIPMENT", "Equipment Failure"
        ENVIRONMENTAL = "ENVIRONMENTAL", "Environmental / Antarctic Protocol"
        COMMS = "COMMS", "Satellite / Comms Disruption"
        LOGISTICS = "LOGISTICS", "Supply / Fuel Incident"
        OPERATIONAL = "OPERATIONAL", "General Operational"

    class Severity(models.TextChoices):
        LOW = "LOW", "Low"
        MEDIUM = "MEDIUM", "Medium"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class Status(models.TextChoices):
        REPORTED = "REPORTED", "Reported"
        ACKNOWLEDGED = "ACKNOWLEDGED", "Acknowledged"
        INVESTIGATING = "INVESTIGATING", "Investigating"
        ESCALATED = "ESCALATED", "Escalated"
        RESOLVED = "RESOLVED", "Resolved"
        CLOSED = "CLOSED", "Closed"

    class EscalationLevel(models.TextChoices):
        NONE = "NONE", "Station Routine"
        STATION_LEAD = "STATION_LEAD", "Escalated to Station Manager"
        HQ_ESCALATED = "HQ_ESCALATED", "Escalated to Station Manager & NCPOR HQ"

    tracking_id = models.CharField(max_length=32, unique=True, blank=True)
    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="incidents",
    )
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reported_incidents",
    )
    assigned_owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="owned_incidents",
    )
    category = models.CharField(
        max_length=24,
        choices=Category.choices,
        default=Category.OPERATIONAL,
    )
    severity = models.CharField(
        max_length=16,
        choices=Severity.choices,
        default=Severity.MEDIUM,
    )
    location = models.CharField(max_length=120, blank=True)
    description = models.TextField()
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.REPORTED,
    )
    escalation_level = models.CharField(
        max_length=24,
        choices=EscalationLevel.choices,
        default=EscalationLevel.NONE,
    )
    attachment = models.FileField(
        upload_to="incident_attachments/%Y/%m/",
        null=True,
        blank=True,
        validators=[validate_safe_upload],
    )
    reported_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "incidents_incident"
        ordering = ["-reported_at"]

    def save(self, *args, **kwargs):
        creating = self.pk is None
        super().save(*args, **kwargs)
        if creating and not self.tracking_id:
            code = self.station.code if self.station_id else "STN"
            self.tracking_id = f"INC-{code}-{self.pk:04d}"
            super().save(update_fields=["tracking_id"])

    def delete(self, *args, **kwargs):
        if self.severity in (self.Severity.HIGH, self.Severity.CRITICAL):
            raise ValidationError(
                "Critical and high-severity incident records cannot be deleted; append a correction update instead."
            )
        return super().delete(*args, **kwargs)

    def __str__(self) -> str:
        return f"{self.tracking_id or f'INC-{self.pk}'} [{self.severity}]"


class IncidentUpdate(models.Model):
    """Appended status update, resolution note, or correction for an Incident."""

    incident = models.ForeignKey(
        Incident,
        on_delete=models.CASCADE,
        related_name="updates",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="incident_updates",
    )
    status_after = models.CharField(max_length=24, choices=Incident.Status.choices)
    note = models.TextField()
    is_correction = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self) -> str:
        return f"Update on {self.incident.tracking_id} by {self.author.username}"
