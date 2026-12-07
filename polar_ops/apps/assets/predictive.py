"""
AI-assisted predictive maintenance & anomaly detection engine for POLAR OPS.
Uses linear trend analysis and statistical anomaly thresholds with transparent
confidence indicators and mandatory human review (SRS Section 8.2).
"""

import statistics
from django.utils import timezone

from apps.assets.models import Asset, PredictiveAlert
from apps.telemetry.models import TelemetryReading


def _linear_slope(values: list[float]) -> float:
    """Compute ordinary least-squares slope across sequential readings."""
    n = len(values)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mean_x = sum(xs) / n
    mean_y = sum(values) / n
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom == 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, values)) / denom


def run_predictive_analysis_for_station(station) -> list[PredictiveAlert]:
    """
    Analyze telemetry trends and asset inspection states for a station.
    Creates or updates OPEN PredictiveAlert records with transparent risk & confidence.
    """
    created_or_updated: list[PredictiveAlert] = []
    today = timezone.localdate()

    # 1. Analyze Generator Temperature readings (linked or station-wide generator)
    generators = list(
        Asset.objects.filter(station=station, category=Asset.Category.GENERATOR)
    )
    primary_gen = generators[0] if generators else None

    gen_temps = list(
        TelemetryReading.objects.filter(
            station=station, metric=TelemetryReading.Metric.GENERATOR_TEMP
        )
        .order_by("-observed_at")[:10]
    )
    if gen_temps:
        ordered = list(reversed(gen_temps))
        vals = [float(r.value) for r in ordered]
        latest = vals[-1]
        slope = _linear_slope(vals)
        mean_val = statistics.mean(vals)
        stdev_val = statistics.pstdev(vals) if len(vals) > 1 else 0.0
        z_score = ((latest - mean_val) / stdev_val) if stdev_val > 0.5 else 0.0

        target_asset = ordered[-1].asset or primary_gen
        if target_asset and (latest >= 85.0 or slope >= 2.0 or z_score >= 1.8):
            risk = min(98, int(55 + max(0.0, latest - 75.0) * 1.4 + max(0.0, slope) * 5.0))
            confidence = min(95, 70 + len(vals) * 3)
            finding = (
                f"Generator core temperature reached {latest:.1f}°C "
                f"(trend slope: {slope:+.2f}°C/reading, baseline mean: {mean_val:.1f}°C). "
                f"Abnormal thermal rise indicates potential coolant, airflow, or injector load issue."
            )
            action = f"Inspect cooling loop, thermostat, and load balance on {target_asset.asset_tag}."
            alert, _ = PredictiveAlert.objects.update_or_create(
                station=station,
                asset=target_asset,
                metric_name="GENERATOR_TEMP",
                status=PredictiveAlert.Status.OPEN,
                defaults={
                    "risk_score": risk,
                    "confidence": confidence,
                    "finding": finding,
                    "recommended_action": action,
                },
            )
            created_or_updated.append(alert)

    # 2. Analyze Battery Bank charge levels
    battery_readings = list(
        TelemetryReading.objects.filter(
            station=station, metric=TelemetryReading.Metric.BATTERY_LEVEL
        ).order_by("-observed_at")[:6]
    )
    if battery_readings and primary_gen:
        latest_bat = float(battery_readings[0].value)
        if latest_bat < 35.0:
            risk = min(92, int(60 + (35.0 - latest_bat) * 1.2))
            alert, _ = PredictiveAlert.objects.update_or_create(
                station=station,
                asset=primary_gen,
                metric_name="BATTERY_LEVEL",
                status=PredictiveAlert.Status.OPEN,
                defaults={
                    "risk_score": risk,
                    "confidence": 84,
                    "finding": f"Station battery bank dropped to {latest_bat:.1f}%. Backup reserve margin is narrowing.",
                    "recommended_action": f"Verify rectifier charger output and generator auto-transfer on {primary_gen.asset_tag}.",
                },
            )
            created_or_updated.append(alert)

    # 3. Inspect degraded assets or overdue inspections
    for asset in Asset.objects.filter(station=station):
        if asset.condition in (
            Asset.Condition.DEGRADED,
            Asset.Condition.MAINTENANCE_REQUIRED,
        ):
            alert, _ = PredictiveAlert.objects.update_or_create(
                station=station,
                asset=asset,
                metric_name="ASSET_CONDITION",
                status=PredictiveAlert.Status.OPEN,
                defaults={
                    "risk_score": 76 if asset.condition == Asset.Condition.DEGRADED else 88,
                    "confidence": 90,
                    "finding": f"Asset {asset.asset_tag} ({asset.name}) is flagged '{asset.get_condition_display()}'.",
                    "recommended_action": f"Schedule preventive maintenance for {asset.asset_tag} before severe Antarctic weather.",
                },
            )
            created_or_updated.append(alert)
        elif asset.next_inspection_due and asset.next_inspection_due < today:
            days_late = (today - asset.next_inspection_due).days
            risk = min(85, 58 + days_late * 3)
            alert, _ = PredictiveAlert.objects.update_or_create(
                station=station,
                asset=asset,
                metric_name="INSPECTION_OVERDUE",
                status=PredictiveAlert.Status.OPEN,
                defaults={
                    "risk_score": risk,
                    "confidence": 92,
                    "finding": f"Scheduled inspection for {asset.asset_tag} is overdue by {days_late} day(s).",
                    "recommended_action": f"Perform safety & calibration inspection on {asset.asset_tag}.",
                },
            )
            created_or_updated.append(alert)

    return created_or_updated
