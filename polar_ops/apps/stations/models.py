from django.conf import settings
from django.db import models


class Station(models.Model):
    """Indian Antarctic Research Station (e.g., Maitri, Bharati)."""

    class OperationalStatus(models.TextChoices):
        ONLINE = "ONLINE", "Online"
        LIMITED = "LIMITED", "Limited Connectivity"
        MAINTENANCE = "MAINTENANCE", "Maintenance Mode"
        OFFLINE = "OFFLINE", "Offline"
        UNKNOWN = "UNKNOWN", "Unknown"

    name = models.CharField(max_length=80, unique=True)
    code = models.CharField(max_length=12, unique=True)
    region = models.CharField(max_length=120, blank=True)
    coordinates = models.CharField(max_length=80, blank=True)
    latitude = models.FloatField(default=-70.7658)
    longitude = models.FloatField(default=11.7322)
    status = models.CharField(
        max_length=30,
        choices=OperationalStatus.choices,
        default=OperationalStatus.UNKNOWN,
    )
    comms_status = models.CharField(
        max_length=60, default="Dedicated Satellite Link (Nominal)"
    )
    power_status = models.CharField(
        max_length=60, default="Primary Generator Grid Nominal"
    )
    summary_notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class CommunicationLog(models.Model):
    """Station communication log across VSAT, Iridium, HF, and VHF channels."""

    class Channel(models.TextChoices):
        VSAT = "VSAT", "Ku/C-Band VSAT Link"
        IRIDIUM = "IRIDIUM", "Iridium Satellite"
        HF_RADIO = "HF_RADIO", "HF Long-Range Radio"
        VHF_LOCAL = "VHF_LOCAL", "VHF Field Team Radio"
        NCPOR_DISPATCH = "NCPOR_DISPATCH", "NCPOR HQ Dispatch"

    class Direction(models.TextChoices):
        OUTBOUND = "OUTBOUND", "Outbound"
        INBOUND = "INBOUND", "Inbound"
        INTERNAL = "INTERNAL", "Internal Watch"

    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="communication_logs",
    )
    channel = models.CharField(max_length=24, choices=Channel.choices, default=Channel.VSAT)
    direction = models.CharField(max_length=16, choices=Direction.choices, default=Direction.OUTBOUND)
    correspondent = models.CharField(max_length=120)
    summary = models.TextField()
    signal_quality = models.CharField(max_length=40, default="Nominal")
    logged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="communication_logs",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"[{self.station.code}] {self.channel} -> {self.correspondent}"
