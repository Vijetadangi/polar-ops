from django.conf import settings
from django.db import models

from apps.stations.models import Station


class Asset(models.Model):
    """Station equipment & utility asset register (FR-06)."""

    class Category(models.TextChoices):
        GENERATOR = "GENERATOR", "Power Generator"
        COMMUNICATIONS = "COMMUNICATIONS", "Satellite / Radio Comms"
        VEHICLE = "VEHICLE", "Snow / Utility Vehicle"
        LABORATORY = "LABORATORY", "Laboratory Instrument"
        HEATING_WATER = "HEATING_WATER", "Heating & Water Plant"
        SAFETY = "SAFETY", "Safety & Life Support"
        OTHER = "OTHER", "Other Equipment"

    class Condition(models.TextChoices):
        OPERATIONAL = "OPERATIONAL", "Operational"
        DEGRADED = "DEGRADED", "Degraded"
        MAINTENANCE_REQUIRED = "MAINTENANCE_REQUIRED", "Maintenance Required"
        OUT_OF_SERVICE = "OUT_OF_SERVICE", "Out of Service"

    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="assets",
    )
    asset_tag = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=120)
    category = models.CharField(max_length=24, choices=Category.choices)
    condition = models.CharField(
        max_length=24,
        choices=Condition.choices,
        default=Condition.OPERATIONAL,
    )
    location = models.CharField(max_length=120, blank=True)
    serial_number = models.CharField(max_length=80, blank=True)
    last_inspected_at = models.DateTimeField(null=True, blank=True)
    next_inspection_due = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "assets_asset"
        ordering = ["station", "asset_tag"]

    def __str__(self) -> str:
        return f"{self.asset_tag} — {self.name}"


class AssetInspection(models.Model):
    """Inspection and maintenance check history for an Asset."""

    asset = models.ForeignKey(
        Asset,
        on_delete=models.CASCADE,
        related_name="inspections",
    )
    inspector = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="asset_inspections",
    )
    inspected_at = models.DateTimeField()
    condition_observed = models.CharField(
        max_length=24,
        choices=Asset.Condition.choices,
    )
    findings = models.TextField()
    action_taken = models.TextField(blank=True)
    next_due_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-inspected_at"]

    def __str__(self) -> str:
        return f"Inspection of {self.asset.asset_tag} on {self.inspected_at:%Y-%m-%d}"


class PredictiveAlert(models.Model):
    """AI-assisted predictive maintenance recommendation with confidence indicator (Section 8.2)."""

    class Status(models.TextChoices):
        OPEN = "OPEN", "Pending Human Review"
        TASK_CREATED = "TASK_CREATED", "Maintenance Task Scheduled"
        DISMISSED = "DISMISSED", "Dismissed"

    station = models.ForeignKey(
        Station,
        on_delete=models.CASCADE,
        related_name="predictive_alerts",
    )
    asset = models.ForeignKey(
        Asset,
        on_delete=models.CASCADE,
        related_name="predictive_alerts",
    )
    risk_score = models.PositiveIntegerField(help_text="Predicted failure risk score (0-100).")
    confidence = models.PositiveIntegerField(default=80, help_text="Model confidence percentage (0-100).")
    metric_name = models.CharField(max_length=40, default="GENERATOR_TEMP")
    finding = models.TextField()
    recommended_action = models.CharField(max_length=255)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.OPEN,
    )
    linked_task_id = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-risk_score", "-created_at"]

    def __str__(self) -> str:
        return f"[{self.asset.asset_tag}] Risk {self.risk_score}% ({self.status})"
