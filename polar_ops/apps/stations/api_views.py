from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.db.models import F
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from apps.accounts.models import ApiToken
from apps.accounts.permissions import enforce_station_access, get_accessible_stations
from apps.assets.models import Asset, PredictiveAlert
from apps.incidents.models import Incident
from apps.inventory.models import InventoryItem
from apps.operations.models import Task
from apps.stations.models import Station
from apps.stations.polar_physics import compute_polar_daylight, compute_wind_chill
from apps.telemetry.models import TelemetryReading


def api_auth_required(view_func):
    """Authenticate REST API v1 via active Django session OR Bearer/X-API-Key token."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_active:
            try:
                return view_func(request, *args, **kwargs)
            except PermissionDenied as exc:
                return JsonResponse({"error": str(exc)}, status=403)

        auth_header = request.headers.get("Authorization", "").strip()
        raw_token = ""
        if auth_header.lower().startswith("bearer "):
            raw_token = auth_header[7:].strip()
        elif request.headers.get("X-API-Key"):
            raw_token = request.headers.get("X-API-Key", "").strip()

        if raw_token:
            token_hash = ApiToken.hash_raw_token(raw_token)
            token_obj = (
                ApiToken.objects.select_related("user", "user__station_scope")
                .filter(token_hash=token_hash, is_active=True, user__is_active=True)
                .first()
            )
            if token_obj:
                request.user = token_obj.user
                token_obj.last_used_at = timezone.now()
                token_obj.save(update_fields=["last_used_at"])
                try:
                    return view_func(request, *args, **kwargs)
                except PermissionDenied as exc:
                    return JsonResponse({"error": str(exc)}, status=403)

        return JsonResponse(
            {"error": "Authentication required (session cookie or Authorization: Bearer <token>)."},
            status=401,
        )

    return _wrapped


def healthz(request):
    """Unauthenticated readiness & liveness probe for Docker, Render, and load balancers."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        db_ok = True
        station_count = Station.objects.filter(is_active=True).count()
    except Exception:
        return JsonResponse({"status": "error", "database": "unreachable"}, status=503)

    return JsonResponse(
        {
            "status": "ok",
            "service": "polar-ops",
            "database": "connected" if db_ok else "unreachable",
            "active_stations": station_count,
            "timestamp_utc": timezone.now().isoformat(),
        }
    )


@api_auth_required
def api_stations_list(request):
    stations = get_accessible_stations(request.user)
    data = [
        {
            "id": st.id,
            "code": st.code,
            "name": st.name,
            "region": st.region,
            "coordinates": st.coordinates,
            "latitude": st.latitude,
            "longitude": st.longitude,
            "status": st.status,
            "comms_status": st.comms_status,
            "power_status": st.power_status,
            "updated_at": st.updated_at.isoformat(),
        }
        for st in stations
    ]
    return JsonResponse({"count": len(data), "stations": data})


@api_auth_required
def api_station_summary(request, code: str):
    station = get_object_or_404(Station, code__iexact=code, is_active=True)
    enforce_station_access(request.user, station)

    today = timezone.localdate()
    open_tasks = Task.objects.filter(
        station=station,
        status__in=[Task.Status.OPEN, Task.Status.IN_PROGRESS, Task.Status.BLOCKED],
    )
    overdue_tasks = open_tasks.filter(due_date__lt=today).count()
    low_stock = InventoryItem.objects.filter(
        station=station, balance__lte=F("minimum_threshold")
    ).count()
    fuel = InventoryItem.objects.filter(
        station=station, category=InventoryItem.Category.FUEL
    ).first()
    active_incidents = Incident.objects.filter(station=station).exclude(
        status__in=[Incident.Status.RESOLVED, Incident.Status.CLOSED]
    ).count()
    open_pdm = PredictiveAlert.objects.filter(
        station=station, status=PredictiveAlert.Status.OPEN
    ).count()

    latest_temp = TelemetryReading.objects.filter(
        station=station, metric=TelemetryReading.Metric.AMBIENT_TEMP
    ).first()
    latest_wind = TelemetryReading.objects.filter(
        station=station, metric=TelemetryReading.Metric.WIND_SPEED
    ).first()

    solar = compute_polar_daylight(station.latitude)
    wind_chill = compute_wind_chill(
        latest_temp.value if latest_temp else None,
        latest_wind.value if latest_wind else None,
    )

    return JsonResponse(
        {
            "station": {
                "code": station.code,
                "name": station.name,
                "status": station.status,
                "region": station.region,
            },
            "kpis": {
                "open_tasks": open_tasks.count(),
                "overdue_tasks": overdue_tasks,
                "low_stock_items": low_stock,
                "fuel_days_remaining": fuel.days_remaining if fuel else None,
                "active_incidents": active_incidents,
                "open_predictive_alerts": open_pdm,
            },
            "polar_environment": {
                "solar_daylight": solar,
                "wind_chill": wind_chill,
            },
        }
    )


@api_auth_required
def api_tasks_list(request):
    stations = get_accessible_stations(request.user)
    tasks = Task.objects.filter(station__in=stations).select_related("station", "assigned_to")[:50]
    return JsonResponse(
        {
            "count": len(tasks),
            "tasks": [
                {
                    "id": t.id,
                    "station": t.station.code,
                    "title": t.title,
                    "task_type": t.task_type,
                    "priority": t.priority,
                    "status": t.status,
                    "is_overdue": t.is_overdue,
                    "due_date": t.due_date.isoformat() if t.due_date else None,
                    "assigned_to": t.assigned_to.username if t.assigned_to else None,
                }
                for t in tasks
            ],
        }
    )


@api_auth_required
def api_inventory_list(request):
    stations = get_accessible_stations(request.user)
    items = InventoryItem.objects.filter(station__in=stations).select_related("station")[:50]
    return JsonResponse(
        {
            "count": len(items),
            "inventory": [
                {
                    "id": i.id,
                    "station": i.station.code,
                    "item_code": i.item_code,
                    "name": i.name,
                    "category": i.category,
                    "balance": float(i.balance),
                    "minimum_threshold": float(i.minimum_threshold),
                    "unit": i.unit,
                    "is_low_stock": i.is_low_stock,
                    "days_remaining": i.days_remaining,
                    "expiry_date": i.expiry_date.isoformat() if i.expiry_date else None,
                }
                for i in items
            ],
        }
    )


@api_auth_required
def api_incidents_list(request):
    stations = get_accessible_stations(request.user)
    incidents = Incident.objects.filter(station__in=stations).select_related("station")[:50]
    return JsonResponse(
        {
            "count": len(incidents),
            "incidents": [
                {
                    "tracking_id": inc.tracking_id,
                    "station": inc.station.code,
                    "category": inc.category,
                    "severity": inc.severity,
                    "status": inc.status,
                    "escalation_level": inc.escalation_level,
                    "reported_at": inc.reported_at.isoformat(),
                }
                for inc in incidents
            ],
        }
    )


@api_auth_required
def api_telemetry_list(request):
    stations = get_accessible_stations(request.user)
    readings = TelemetryReading.objects.filter(station__in=stations).select_related("station")[:50]
    return JsonResponse(
        {
            "count": len(readings),
            "readings": [
                {
                    "id": r.id,
                    "station": r.station.code,
                    "metric": r.metric,
                    "value": r.value,
                    "unit": r.unit,
                    "source": r.source,
                    "data_quality": r.data_quality,
                    "is_sample": r.is_sample,
                    "is_stale": r.is_stale,
                    "is_out_of_range": r.is_out_of_range,
                    "observed_at": r.observed_at.isoformat(),
                }
                for r in readings
            ],
        }
    )


@login_required
def api_docs_view(request):
    """Interactive REST API Explorer for evaluators and technical reviewers."""
    stations = list(get_accessible_stations(request.user))
    sample_code = stations[0].code if stations else "MAI"
    endpoints = [
        ("GET", "/healthz/", "Public liveness & database readiness probe (Docker/Render)"),
        ("GET", "/api/v1/stations/", "List station metadata scoped to authenticated user"),
        ("GET", f"/api/v1/stations/{sample_code}/summary/", "Station KPIs, fuel autonomy, solar & wind-chill physics"),
        ("GET", "/api/v1/tasks/", "Station-scoped operational & maintenance tasks"),
        ("GET", "/api/v1/inventory/", "Stock balances, low-stock flags, and fuel autonomy"),
        ("GET", "/api/v1/incidents/", "Incident queue with escalation & severity"),
        ("GET", "/api/v1/telemetry/", "Telemetry readings with sample/stale/out-of-range metadata"),
        ("POST", "/telemetry/api/ingest/", "Authenticated sensor gateway ingestion endpoint (X-Telemetry-Token)"),
        ("POST", "/telemetry/api/sync/", "Idempotent offline IndexedDB batch sync endpoint"),
        ("WS", f"/ws/stations/{sample_code}/", "Django Channels WebSocket real-time operational alert stream"),
    ]
    return render(request, "stations/api_docs.html", {"endpoints": endpoints})
