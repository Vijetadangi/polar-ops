import json
import math
import uuid
from datetime import datetime

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit
from apps.accounts.models import SystemSetting
from apps.accounts.permissions import (
    enforce_station_access,
    get_accessible_stations,
    require_capability,
    resolve_selected_station,
    user_has_capability,
)
from apps.stations.models import Station
from apps.telemetry.forms import TelemetryReadingForm
from apps.telemetry.models import (
    METRIC_DEFAULT_UNITS,
    ExternalAdapterLog,
    SyncQueueItem,
    TelemetryReading,
)


@login_required
def telemetry_dashboard(request):
    stations = get_accessible_stations(request.user)
    selected_station = resolve_selected_station(request)
    qs = TelemetryReading.objects.filter(station__in=stations).select_related(
        "station", "recorded_by"
    )

    if not request.user.has_global_scope and selected_station:
        qs = qs.filter(station=selected_station)
    elif request.GET.get("station") and selected_station:
        qs = qs.filter(station=selected_station)

    metric_filter = request.GET.get("metric", "").strip()
    if metric_filter:
        qs = qs.filter(metric=metric_filter)

    readings = list(qs[:60])
    latest_by_metric = {}
    for reading in readings:
        if reading.metric not in latest_by_metric:
            latest_by_metric[reading.metric] = reading

    weather_outage = SystemSetting.get_bool("WEATHER_API_SIMULATED_OUTAGE", False)
    adapter_logs = ExternalAdapterLog.objects.all()[:15]

    return render(
        request,
        "telemetry/telemetry_list.html",
        {
            "readings": readings,
            "latest_cards": list(latest_by_metric.values()),
            "metric_choices": TelemetryReading.Metric.choices,
            "selected_metric": metric_filter,
            "weather_outage": weather_outage,
            "adapter_logs": adapter_logs,
        },
    )


@require_capability("submit_telemetry")
def telemetry_create(request):
    selected_station = resolve_selected_station(request)
    initial = {
        "station": selected_station,
        "observed_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
        "unit": "°C",
    }
    form = TelemetryReadingForm(request.POST or None, initial=initial, user=request.user)
    if request.method == "POST" and form.is_valid():
        reading = form.save(commit=False)
        enforce_station_access(request.user, reading.station)
        reading.recorded_by = request.user
        if not reading.unit:
            reading.unit = METRIC_DEFAULT_UNITS.get(reading.metric, "")
        reading.save()
        log_audit(
            actor=request.user,
            action="TELEMETRY_RECORDED",
            object_type="TelemetryReading",
            object_id=reading.id,
            summary=f"Recorded {reading.metric}={reading.value}{reading.unit} ({reading.source})",
            station=reading.station,
            request=request,
        )
        if reading.is_out_of_range:
            messages.warning(
                request,
                "Reading recorded and flagged as OUT OF RANGE for review (value was preserved without silent modification).",
            )
        else:
            messages.success(request, "Telemetry reading recorded.")
        return redirect("telemetry:telemetry_list")
    return render(request, "telemetry/telemetry_form.html", {"form": form})


@require_POST
@require_capability("submit_telemetry")
def sync_weather_adapter(request):
    """Simulate fetching from optional external weather provider (handles outage cleanly per TC-13)."""
    station = resolve_selected_station(request)
    outage = SystemSetting.get_bool("WEATHER_API_SIMULATED_OUTAGE", False)
    if outage:
        ExternalAdapterLog.objects.create(
            adapter_name="WeatherProviderAdapter",
            station=station,
            status=ExternalAdapterLog.Status.OUTAGE,
            detail="External weather API unreachable (simulated outage). Core manual workflows remain available.",
        )
        messages.warning(
            request,
            "Weather provider is currently unavailable. Data source marked unavailable; core manual workflows remain accessible.",
        )
        return redirect("telemetry:telemetry_list")

    if station:
        reading = TelemetryReading.objects.create(
            station=station,
            metric=TelemetryReading.Metric.AMBIENT_TEMP,
            value=-19.4,
            unit="°C",
            source=TelemetryReading.Source.WEATHER_API,
            data_quality=TelemetryReading.DataQuality.UNVERIFIED,
            observed_at=timezone.now(),
            recorded_by=request.user,
            notes="Simulated external weather adapter observation (academic demo).",
        )
        ExternalAdapterLog.objects.create(
            adapter_name="WeatherProviderAdapter",
            station=station,
            status=ExternalAdapterLog.Status.OK,
            detail=f"Synced ambient temperature {reading.value}{reading.unit} for {station.code}.",
        )
        messages.success(request, f"Weather observation synced for {station.name}.")
    return redirect("telemetry:telemetry_list")


@csrf_exempt
def api_ingest_telemetry(request):
    """
    Authenticated JSON ingestion endpoint for approved sensor/weather gateways (FR-10, TC-09).
    Rejects malformed payloads with HTTP 400 and logs error without saving corrupt data.
    """
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)

    token = request.headers.get("X-Telemetry-Token", "")
    expected_token = getattr(settings, "WEATHER_API_TOKEN", "")
    is_token_auth = bool(expected_token and token == expected_token)
    is_session_auth = request.user.is_authenticated and user_has_capability(
        request.user, "submit_telemetry"
    )
    if not (is_token_auth or is_session_auth):
        ExternalAdapterLog.objects.create(
            adapter_name="SensorGatewayAPI",
            status=ExternalAdapterLog.Status.UNAUTHORIZED,
            detail="Rejected unauthenticated telemetry ingestion request.",
        )
        return JsonResponse({"error": "Authentication required"}, status=401)

    try:
        payload = json.loads(request.body.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Payload must be a JSON object.")
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        ExternalAdapterLog.objects.create(
            adapter_name="SensorGatewayAPI",
            status=ExternalAdapterLog.Status.MALFORMED_PAYLOAD,
            detail=f"Invalid JSON payload: {exc}",
        )
        return JsonResponse({"error": "Malformed JSON payload"}, status=400)

    required = ["station_code", "metric", "value", "unit", "observed_at"]
    missing = [k for k in required if k not in payload or payload[k] in (None, "")]
    if missing:
        msg = f"Missing required fields: {', '.join(missing)}"
        ExternalAdapterLog.objects.create(
            adapter_name="SensorGatewayAPI",
            status=ExternalAdapterLog.Status.MALFORMED_PAYLOAD,
            detail=msg,
        )
        return JsonResponse({"error": msg}, status=400)

    station = Station.objects.filter(code=str(payload["station_code"]).strip(), is_active=True).first()
    if not station:
        msg = f"Unknown station_code '{payload['station_code']}'"
        ExternalAdapterLog.objects.create(
            adapter_name="SensorGatewayAPI",
            status=ExternalAdapterLog.Status.MALFORMED_PAYLOAD,
            detail=msg,
        )
        return JsonResponse({"error": msg}, status=400)

    metric = str(payload["metric"]).strip()
    valid_metrics = {c[0] for c in TelemetryReading.Metric.choices}
    if metric not in valid_metrics:
        msg = f"Unsupported metric '{metric}'"
        ExternalAdapterLog.objects.create(
            adapter_name="SensorGatewayAPI",
            station=station,
            status=ExternalAdapterLog.Status.MALFORMED_PAYLOAD,
            detail=msg,
        )
        return JsonResponse({"error": msg}, status=400)

    raw_val = payload["value"]
    if isinstance(raw_val, bool):
        msg = "Boolean value is not numeric"
        ExternalAdapterLog.objects.create(
            adapter_name="SensorGatewayAPI",
            station=station,
            status=ExternalAdapterLog.Status.MALFORMED_PAYLOAD,
            detail=msg,
        )
        return JsonResponse({"error": msg}, status=400)
    try:
        numeric_val = float(raw_val)
        if not math.isfinite(numeric_val):
            raise ValueError("Non-finite float")
    except (TypeError, ValueError):
        msg = f"Invalid numeric value '{raw_val}'"
        ExternalAdapterLog.objects.create(
            adapter_name="SensorGatewayAPI",
            station=station,
            status=ExternalAdapterLog.Status.MALFORMED_PAYLOAD,
            detail=msg,
        )
        return JsonResponse({"error": msg}, status=400)

    observed_dt = parse_datetime(str(payload["observed_at"]))
    if observed_dt is None:
        msg = f"Invalid ISO-8601 observed_at '{payload['observed_at']}'"
        ExternalAdapterLog.objects.create(
            adapter_name="SensorGatewayAPI",
            station=station,
            status=ExternalAdapterLog.Status.MALFORMED_PAYLOAD,
            detail=msg,
        )
        return JsonResponse({"error": msg}, status=400)
    if timezone.is_naive(observed_dt):
        observed_dt = timezone.make_aware(observed_dt, timezone.utc)

    source = str(payload.get("source", TelemetryReading.Source.EXTERNAL_GATEWAY)).strip()
    if source not in {c[0] for c in TelemetryReading.Source.choices}:
        source = TelemetryReading.Source.EXTERNAL_GATEWAY

    reading = TelemetryReading.objects.create(
        station=station,
        metric=metric,
        value=numeric_val,
        unit=str(payload["unit"])[:24],
        source=source,
        data_quality=(
            TelemetryReading.DataQuality.SAMPLE
            if source == TelemetryReading.Source.SAMPLE
            else TelemetryReading.DataQuality.UNVERIFIED
        ),
        observed_at=observed_dt,
        recorded_by=request.user if request.user.is_authenticated else None,
        notes=str(payload.get("notes", ""))[:255],
    )
    ExternalAdapterLog.objects.create(
        adapter_name="SensorGatewayAPI",
        station=station,
        status=ExternalAdapterLog.Status.OK,
        detail=f"Ingested {reading.metric}={reading.value}{reading.unit}",
    )
    return JsonResponse(
        {
            "id": reading.id,
            "station": station.code,
            "metric": reading.metric,
            "value": reading.value,
            "data_quality": reading.data_quality,
            "is_out_of_range": reading.is_out_of_range,
        },
        status=201,
    )


@login_required
def sync_queue_view(request):
    """Display offline synchronization queue status (FR-14)."""
    stations = get_accessible_stations(request.user)
    items = SyncQueueItem.objects.filter(station__in=stations).select_related(
        "station", "created_by"
    )
    return render(request, "telemetry/sync_queue.html", {"sync_items": items[:100]})


@require_POST
@require_capability("submit_telemetry")
def stage_offline_demo(request):
    """Stage a sample offline reading in the sync queue to demonstrate FR-14."""
    station = resolve_selected_station(request)
    if station:
        client_id = request.POST.get("client_generated_id") or f"OFFLINE-{uuid.uuid4().hex[:10].upper()}"
        obj, created = SyncQueueItem.objects.get_or_create(
            client_generated_id=client_id,
            defaults={
                "station": station,
                "entity_type": "TelemetryReading",
                "payload_summary": f"Staged offline Cabin Temp 19.5 °C for {station.code}",
                "payload_json": {
                    "metric": TelemetryReading.Metric.CABIN_TEMP,
                    "value": 19.5,
                    "unit": "°C",
                    "source": TelemetryReading.Source.MANUAL,
                    "observed_at": timezone.now().isoformat(),
                },
                "status": SyncQueueItem.Status.PENDING,
                "created_by": request.user,
            },
        )
        if created:
            messages.info(request, f"Offline record staged with ID {client_id}.")
        else:
            messages.warning(request, f"Duplicate client ID {client_id} prevented.")
    return redirect("telemetry:sync_queue")


@require_POST
@require_capability("submit_telemetry")
def retry_sync_item(request, pk: int):
    """Synchronize a pending/failed staged offline record idempotently."""
    item = get_object_or_404(SyncQueueItem, pk=pk)
    enforce_station_access(request.user, item.station)
    if item.status == SyncQueueItem.Status.SYNCHRONIZED:
        messages.info(request, f"{item.client_generated_id} is already synchronized (duplicate prevented).")
        return redirect("telemetry:sync_queue")

    payload = item.payload_json or {}
    observed_dt = parse_datetime(str(payload.get("observed_at", ""))) or timezone.now()
    if timezone.is_naive(observed_dt):
        observed_dt = timezone.make_aware(observed_dt, timezone.utc)

    TelemetryReading.objects.create(
        station=item.station,
        metric=payload.get("metric", TelemetryReading.Metric.CABIN_TEMP),
        value=float(payload.get("value", 19.5)),
        unit=payload.get("unit", "°C"),
        source=payload.get("source", TelemetryReading.Source.MANUAL),
        data_quality=TelemetryReading.DataQuality.VERIFIED,
        observed_at=observed_dt,
        recorded_by=item.created_by or request.user,
        notes=f"Synced from offline queue ({item.client_generated_id})",
    )
    item.status = SyncQueueItem.Status.SYNCHRONIZED
    item.synced_at = timezone.now()
    item.last_error = ""
    item.save(update_fields=["status", "synced_at", "last_error"])

    log_audit(
        actor=request.user,
        action="OFFLINE_SYNC_COMPLETED",
        object_type="SyncQueueItem",
        object_id=item.client_generated_id,
        summary=f"Synchronized staged offline record {item.client_generated_id}",
        station=item.station,
        request=request,
    )
    messages.success(request, f"Synchronized {item.client_generated_id}.")
    return redirect("telemetry:sync_queue")


@require_POST
@require_capability("submit_telemetry")
def simulate_iot_packet(request):
    """Simulate ESP32/MQTT IoT sensor packet (strictly tagged SAMPLE, never LIVE)."""
    import random
    from apps.assets.models import Asset
    from apps.assets.predictive import run_predictive_analysis_for_station

    station = resolve_selected_station(request)
    if not station:
        return redirect("telemetry:telemetry_list")

    anomaly_mode = request.POST.get("anomaly", "0") == "1"
    now = timezone.now()
    generator = Asset.objects.filter(
        station=station, category=Asset.Category.GENERATOR
    ).first()

    gen_temp = 91.4 if anomaly_mode else round(random.uniform(68.0, 76.0), 1)
    battery = 28.5 if anomaly_mode else round(random.uniform(76.0, 96.0), 1)
    packets = [
        (TelemetryReading.Metric.CABIN_TEMP, round(random.uniform(18.5, 21.8), 1), "°C", None),
        (TelemetryReading.Metric.HUMIDITY, round(random.uniform(32.0, 48.0), 1), "%", None),
        (TelemetryReading.Metric.GENERATOR_TEMP, gen_temp, "°C", generator),
        (TelemetryReading.Metric.BATTERY_LEVEL, battery, "%", generator),
        (TelemetryReading.Metric.POWER_LOAD, round(random.uniform(118.0, 158.0), 1), "kW", generator),
    ]
    for metric, val, unit, asset_obj in packets:
        TelemetryReading.objects.create(
            station=station,
            asset=asset_obj,
            metric=metric,
            value=val,
            unit=unit,
            source=TelemetryReading.Source.SAMPLE,
            data_quality=TelemetryReading.DataQuality.SAMPLE,
            observed_at=now,
            recorded_by=request.user,
            notes="Simulated ESP32/MQTT IoT sensor packet (fictional demo data).",
        )

    ExternalAdapterLog.objects.create(
        adapter_name="SimulatedMQTTGateway",
        station=station,
        status=ExternalAdapterLog.Status.OK,
        detail=f"Ingested 5 simulated IoT sensor readings ({'ANOMALY' if anomaly_mode else 'NOMINAL'} mode).",
    )
    alerts = run_predictive_analysis_for_station(station)
    from apps.stations.consumers import broadcast_station_event
    broadcast_station_event(
        station.code,
        "IOT_TELEMETRY",
        f"IoT Burst ({station.code}): Gen {gen_temp}°C, Bat {battery}%",
        f"Predictive alerts active: {len(alerts)}" if anomaly_mode else "Nominal simulated ESP32 packet",
        level="WARNING" if anomaly_mode else "INFO",
    )
    log_audit(
        actor=request.user,
        action="IOT_PACKET_SIMULATED",
        object_type="TelemetryReading",
        summary=f"Simulated IoT sensor burst for {station.code} (anomaly={anomaly_mode})",
        station=station,
        request=request,
    )
    if anomaly_mode:
        messages.warning(
            request,
            f"Simulated IoT overheat anomaly ({gen_temp}°C) ingested for {station.name}. AI Predictive Maintenance flagged {len(alerts)} finding(s).",
        )
    else:
        messages.success(request, f"Simulated 5 IoT sensor readings for {station.name} (tagged SAMPLE DATA).")
    return redirect("telemetry:telemetry_list")


@require_POST
@require_capability("submit_telemetry")
def api_offline_sync(request):
    """Synchronize locally queued IndexedDB records with idempotent client_generated_id deduplication."""
    try:
        payload = json.loads(request.body.decode("utf-8"))
        records = payload.get("records", [])
        if not isinstance(records, list):
            return JsonResponse({"error": "records must be a list"}, status=400)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    synced_ids = []
    dedup_ids = []
    for rec in records:
        cid = str(rec.get("client_generated_id", "")).strip()
        if not cid:
            continue
        existing = SyncQueueItem.objects.filter(client_generated_id=cid).first()
        if existing and existing.status == SyncQueueItem.Status.SYNCHRONIZED:
            dedup_ids.append(cid)
            continue

        station_id = rec.get("station_id")
        station = Station.objects.filter(id=station_id, is_active=True).first() or resolve_selected_station(request)
        if not station:
            continue
        enforce_station_access(request.user, station)

        metric = str(rec.get("metric", TelemetryReading.Metric.CABIN_TEMP))
        if metric not in {c[0] for c in TelemetryReading.Metric.choices}:
            metric = TelemetryReading.Metric.CABIN_TEMP
        value = float(rec.get("value", 20.0))
        unit = str(rec.get("unit", METRIC_DEFAULT_UNITS.get(metric, "")))[:24]
        observed_dt = parse_datetime(str(rec.get("observed_at", ""))) or timezone.now()
        if timezone.is_naive(observed_dt):
            observed_dt = timezone.make_aware(observed_dt, timezone.utc)

        TelemetryReading.objects.create(
            station=station,
            metric=metric,
            value=value,
            unit=unit,
            source=TelemetryReading.Source.MANUAL,
            data_quality=TelemetryReading.DataQuality.VERIFIED,
            observed_at=observed_dt,
            recorded_by=request.user,
            notes=f"Synced from browser IndexedDB ({cid})",
        )
        SyncQueueItem.objects.update_or_create(
            client_generated_id=cid,
            defaults={
                "station": station,
                "entity_type": "TelemetryReading",
                "payload_summary": f"Offline IndexedDB {metric} {value} {unit}",
                "payload_json": rec,
                "status": SyncQueueItem.Status.SYNCHRONIZED,
                "synced_at": timezone.now(),
                "created_by": request.user,
            },
        )
        synced_ids.append(cid)

    return JsonResponse({"synced": synced_ids, "deduplicated": dedup_ids})
