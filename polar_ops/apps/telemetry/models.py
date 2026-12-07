from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.accounts.models import SystemSetting
from apps.stations.models import Station

METRIC_RANGES = {
    "AMBIENT_TEMP": (-95.0, 25.0),
    "WIND_SPEED": (0.0, 350.0),
    "HUMIDITY": (0.0, 100.0),
    "BAROMETRIC_PRESSURE": (850.0, 1080.0),
    "POWER_LOAD": (0.0, 2000.0),
    "BATTERY_LEVEL": (0.0, 100.0),
    "GENERATOR_TEMP": (-40.0, 140.0),
    "FUEL_RESERVE": (0.0, 100.0),
    "WATER_RESERVE": (0.0, 100.0),
    "CABIN_TEMP": (-30.0, 45.0),
}

METRIC_DEFAULT_UNITS = {
    "AMBIENT_TEMP": "°C",
    "WIND_SPEED": "km/h",
    "HUMIDITY": "%",
    "BAROMETRIC_PRESSURE": "hPa",
    "POWER_LOAD": "kW",
    "BATTERY_LEVEL": "%",
    "GENERATOR_TEMP": "°C",
    "FUEL_RESERVE": "%",
    "WATER_RESERVE": "%",
    "CABIN_TEMP": "°C",
}


class TelemetryReading(models.Model):
    """Station environmental & utility reading with source and freshness tracking (FR-10)."""

    class Metric(models.TextChoices):
        AMBIENT_TEMP = "AMBIENT_TEMP", "Ambient Temperature"
        WIND_SPEED = "WIND_SPEED", "Wind Speed"
        HUMIDITY = "HUMIDITY", "Relative Humidity"
        BAROMETRIC_PRESSURE = "BAROMETRIC_PRESSURE", "Barometric Pressure"
        POWER_LOAD = "POWER_LOAD", "Generator Power Load"
        BATTERY_LEVEL = "BATTERY_LEVEL", "Battery Bank Charge"
        GENERATOR_TEMP = "GENERATOR_TEMP", "Generator Core Temperature"
        FUEL_RESERVE = "FUEL_RESERVE", "Bulk Fuel Reserve"
        WATER_RESERVE = "WATER_RESERVE", "Potable Water Reserve"
        CABIN_TEMP = "CABIN_TEMP", "Living Module Temperature"

    class Source(models.TextChoices):
        MANUAL = "MANUAL", "Manual Station Entry"
        SAMPLE = "SAMPLE", "Sample / Fictional Demo Data"
        EXTERNAL_GATEWAY = "EXTERNAL_GATEWAY", "Approved Sensor Gateway"
        WEATHER_API = "WEATHER_API", "External Weather Provider"

    class DataQuality(models.TextChoices):
        VERIFIED = "VERIFIED", "Verified"
        SAMPLE = "SAMPLE", "Sample (Non-Live)"
        OUT_OF_RANGE = "OUT_OF_RANGE", "Out of Range (Review)"
        UNVERIFIED = "UNVERIFIED", "Unverified"

    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="telemetry_readings",
    )
    asset = models.ForeignKey(
        "assets.Asset",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="telemetry_readings",
    )
    metric = models.CharField(max_length=32, choices=Metric.choices)
    value = models.FloatField()
    unit = models.CharField(max_length=24)
    source = models.CharField(
        max_length=24,
        choices=Source.choices,
        default=Source.MANUAL,
    )
    data_quality = models.CharField(
        max_length=20,
        choices=DataQuality.choices,
        default=DataQuality.VERIFIED,
    )
    is_out_of_range = models.BooleanField(default=False)
    observed_at = models.DateTimeField(db_index=True)
    recorded_at = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="telemetry_readings",
    )
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        db_table = "telemetry_reading"
        ordering = ["-observed_at"]

    def save(self, *args, **kwargs):
        # Rule 3.4: A sample value must never be labelled live/verified
        if self.source == self.Source.SAMPLE:
            self.data_quality = self.DataQuality.SAMPLE

        bounds = METRIC_RANGES.get(self.metric)
        if bounds is not None:
            low, high = bounds
            if self.value < low or self.value > high:
                self.is_out_of_range = True
                if self.source != self.Source.SAMPLE:
                    self.data_quality = self.DataQuality.OUT_OF_RANGE
            else:
                self.is_out_of_range = False
        super().save(*args, **kwargs)

    @property
    def stale_threshold_hours(self) -> int:
        setting = SystemSetting.objects.filter(key="TELEMETRY_STALE_HOURS").first()
        if setting:
            try:
                return max(1, int(setting.value))
            except ValueError:
                pass
        return getattr(settings, "TELEMETRY_STALE_HOURS", 6)

    @property
    def is_stale(self) -> bool:
        if not self.observed_at:
            return True
        return self.observed_at < timezone.now() - timedelta(hours=self.stale_threshold_hours)

    @property
    def is_sample(self) -> bool:
        return self.source == self.Source.SAMPLE or self.data_quality == self.DataQuality.SAMPLE

    def __str__(self) -> str:
        return f"[{self.station.code}] {self.metric}: {self.value} {self.unit} ({self.source})"


class SyncQueueItem(models.Model):
    """Offline/delayed synchronization queue status tracker (FR-14)."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Sync"
        SYNCHRONIZED = "SYNCHRONIZED", "Synchronized"
        FAILED = "FAILED", "Sync Failed"

    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="sync_queue_items",
    )
    entity_type = models.CharField(max_length=40, default="TelemetryReading")
    client_generated_id = models.CharField(max_length=64, unique=True)
    payload_summary = models.CharField(max_length=255)
    payload_json = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
    )
    retry_count = models.PositiveIntegerField(default=0)
    last_error = models.CharField(max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.client_generated_id} ({self.status})"


class ExternalAdapterLog(models.Model):
    """Audit log for external weather API and sensor gateway ingestion attempts."""

    class Status(models.TextChoices):
        OK = "OK", "Success"
        MALFORMED_PAYLOAD = "MALFORMED_PAYLOAD", "Malformed Payload Rejected"
        OUTAGE = "OUTAGE", "Provider Unavailable / Outage"
        UNAUTHORIZED = "UNAUTHORIZED", "Unauthorized Request"

    adapter_name = models.CharField(max_length=64)
    station = models.ForeignKey(
        Station,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    status = models.CharField(max_length=24, choices=Status.choices)
    detail = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.adapter_name}: {self.status}"
