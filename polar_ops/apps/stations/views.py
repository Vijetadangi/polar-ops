import json
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit
from apps.accounts.models import AuditEvent, SystemSetting
from apps.accounts.permissions import (
    enforce_station_access,
    get_accessible_stations,
    require_capability,
    resolve_selected_station,
    user_has_capability,
)
from apps.assets.models import Asset, PredictiveAlert
from apps.assets.predictive import run_predictive_analysis_for_station
from apps.incidents.models import Incident
from apps.inventory.models import InventoryItem
from apps.operations.models import Task
from apps.personnel.models import PersonnelProfile
from apps.stations.assistant import answer_operational_query
from apps.stations.forms import CommunicationLogForm, StationForm, StationStatusForm
from apps.stations.models import CommunicationLog, Station
from apps.stations.polar_physics import compute_polar_daylight, compute_wind_chill
from apps.telemetry.models import SyncQueueItem, TelemetryReading


def _build_svg_trend(readings, color="#0284c7"):
    """Build lightweight inline SVG polyline coordinates for low-bandwidth telemetry overview."""
    pts = list(reversed(readings[:12]))
    if len(pts) < 2:
        return {"points": "", "min_val": None, "max_val": None, "readings": pts, "dots": []}

    values = [float(r.value) for r in pts]
    min_v = min(values)
    max_v = max(values)
    span = (max_v - min_v) or 1.0
    width = 360
    height = 115
    pad_x = 16
    pad_y = 16
    coords = []
    dots = []
    for idx, (val, r) in enumerate(zip(values, pts)):
        x = pad_x + (idx * (width - 2 * pad_x) / (len(values) - 1))
        y = height - pad_y - ((val - min_v) / span) * (height - 2 * pad_y)
        coords.append(f"{x:.1f},{y:.1f}")
        dots.append(
            {
                "x": f"{x:.1f}",
                "y": f"{y:.1f}",
                "val": val,
                "label": r.observed_at.strftime("%H:%M"),
            }
        )
    return {
        "points": " ".join(coords),
        "min_val": round(min_v, 1),
        "max_val": round(max_v, 1),
        "readings": pts,
        "dots": dots,
        "color": color,
    }


@login_required
def dashboard(request, station_id: int | None = None):
    if station_id is not None:
        station = get_object_or_404(Station, pk=station_id, is_active=True)
        enforce_station_access(request.user, station)
        request.session["selected_station_id"] = station.id
    else:
        station = resolve_selected_station(request)

    if station is None:
        return render(
            request,
            "stations/dashboard.html",
            {"station": None, "weather_outage": False},
        )

    now = timezone.now()
    today = timezone.localdate()

    accessible_count = get_accessible_stations(request.user).count()
    roster_qs = PersonnelProfile.objects.filter(station=station, is_active=True)
    roster_total = roster_qs.count()
    checked_in_count = roster_qs.filter(
        shift_status__in=[
            PersonnelProfile.ShiftStatus.ON_DUTY,
            PersonnelProfile.ShiftStatus.CHECKED_IN,
        ]
    ).count()

    open_tasks_qs = Task.objects.filter(
        station=station,
        status__in=[Task.Status.OPEN, Task.Status.IN_PROGRESS, Task.Status.BLOCKED],
    )
    open_tasks_count = open_tasks_qs.count()
    overdue_tasks_count = open_tasks_qs.filter(due_date__lt=today).count()

    low_stock_items = InventoryItem.objects.filter(
        station=station, balance__lte=F("minimum_threshold")
    ).order_by("balance")
    low_stock_count = low_stock_items.count()

    fuel_items = InventoryItem.objects.filter(
        station=station, category=InventoryItem.Category.FUEL
    )
    primary_fuel = fuel_items.first()
    fuel_days_remaining = primary_fuel.days_remaining if primary_fuel else None

    active_incidents_qs = Incident.objects.filter(station=station).exclude(
        status__in=[Incident.Status.RESOLVED, Incident.Status.CLOSED]
    )
    active_incidents_count = active_incidents_qs.count()
    critical_incidents = active_incidents_qs.filter(
        severity__in=[Incident.Severity.HIGH, Incident.Severity.CRITICAL]
    )

    degraded_assets_count = Asset.objects.filter(station=station).exclude(
        condition=Asset.Condition.OPERATIONAL
    ).count()

    open_predictive_alerts = PredictiveAlert.objects.filter(
        station=station, status=PredictiveAlert.Status.OPEN
    ).select_related("asset")

    recent_readings = list(
        TelemetryReading.objects.filter(station=station).order_by("-observed_at")[:24]
    )
    latest_by_metric = {}
    for r in recent_readings:
        if r.metric not in latest_by_metric:
            latest_by_metric[r.metric] = r

    latest_reading = recent_readings[0] if recent_readings else None
    temp_readings = [
        r for r in recent_readings if r.metric == TelemetryReading.Metric.AMBIENT_TEMP
    ]
    power_readings = [
        r for r in recent_readings if r.metric == TelemetryReading.Metric.POWER_LOAD
    ]
    trend_source = temp_readings if len(temp_readings) >= 2 else recent_readings
    svg_trend = _build_svg_trend(trend_source, color="#0284c7")
    power_trend = _build_svg_trend(power_readings, color="#059669")

    weather_outage = SystemSetting.get_bool("WEATHER_API_SIMULATED_OUTAGE", False)
    pending_sync_count = SyncQueueItem.objects.filter(
        station=station,
        status__in=[SyncQueueItem.Status.PENDING, SyncQueueItem.Status.FAILED],
    ).count()

    recent_activity = AuditEvent.objects.filter(station=station).select_related("actor")[:8]
    recent_tasks = open_tasks_qs.select_related("assigned_to").order_by("due_date")[:5]

    latest_amb_temp = latest_by_metric.get(TelemetryReading.Metric.AMBIENT_TEMP)
    latest_wind_spd = latest_by_metric.get(TelemetryReading.Metric.WIND_SPEED)
    solar_window = compute_polar_daylight(station.latitude, now)
    wind_chill = compute_wind_chill(
        latest_amb_temp.value if latest_amb_temp else None,
        latest_wind_spd.value if latest_wind_spd else None,
    )

    return render(
        request,
        "stations/dashboard.html",
        {
            "station": station,
            "accessible_count": accessible_count,
            "roster_total": roster_total,
            "checked_in_count": checked_in_count,
            "open_tasks_count": open_tasks_count,
            "overdue_tasks_count": overdue_tasks_count,
            "low_stock_items": low_stock_items[:5],
            "low_stock_count": low_stock_count,
            "primary_fuel": primary_fuel,
            "fuel_days_remaining": fuel_days_remaining,
            "active_incidents_count": active_incidents_count,
            "critical_incidents": critical_incidents,
            "degraded_assets_count": degraded_assets_count,
            "open_predictive_alerts": open_predictive_alerts[:4],
            "latest_reading": latest_reading,
            "latest_by_metric": latest_by_metric,
            "svg_trend": svg_trend,
            "power_trend": power_trend,
            "weather_outage": weather_outage,
            "pending_sync_count": pending_sync_count,
            "recent_activity": recent_activity,
            "recent_tasks": recent_tasks,
            "solar_window": solar_window,
            "wind_chill": wind_chill,
            "now": now,
        },
    )


@login_required
def station_list(request):
    stations = get_accessible_stations(request.user)
    station_rows = []
    today = timezone.localdate()
    for st in stations:
        station_rows.append(
            {
                "station": st,
                "personnel_count": PersonnelProfile.objects.filter(
                    station=st, is_active=True
                ).count(),
                "open_tasks": Task.objects.filter(
                    station=st,
                    status__in=[Task.Status.OPEN, Task.Status.IN_PROGRESS, Task.Status.BLOCKED],
                ).count(),
                "overdue_tasks": Task.objects.filter(
                    station=st,
                    status__in=[Task.Status.OPEN, Task.Status.IN_PROGRESS, Task.Status.BLOCKED],
                    due_date__lt=today,
                ).count(),
                "low_stock": InventoryItem.objects.filter(
                    station=st, balance__lte=F("minimum_threshold")
                ).count(),
                "open_incidents": Incident.objects.filter(station=st)
                .exclude(status__in=[Incident.Status.RESOLVED, Incident.Status.CLOSED])
                .count(),
            }
        )
    return render(request, "stations/station_list.html", {"station_rows": station_rows})


@login_required
def station_detail(request, pk: int):
    station = get_object_or_404(Station, pk=pk)
    enforce_station_access(request.user, station)
    request.session["selected_station_id"] = station.id
    return render(request, "stations/station_detail.html", {"station": station})


@require_capability("manage_stations")
def station_create(request):
    form = StationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        station = form.save()
        log_audit(
            actor=request.user,
            action="STATION_CREATED",
            object_type="Station",
            object_id=station.id,
            summary=f"Created station {station.name} ({station.code})",
            station=station,
            request=request,
        )
        messages.success(request, f"Station '{station.name}' created.")
        return redirect("stations:station_detail", pk=station.pk)
    return render(request, "stations/station_form.html", {"form": form, "mode": "Create"})


@require_capability("manage_stations", "manage_stations_local")
def station_edit(request, pk: int):
    station = get_object_or_404(Station, pk=pk)
    enforce_station_access(request.user, station)

    is_global_admin = user_has_capability(request.user, "manage_stations")
    form_cls = StationForm if is_global_admin else StationStatusForm
    form = form_cls(request.POST or None, instance=station)

    if request.method == "POST" and form.is_valid():
        updated = form.save()
        log_audit(
            actor=request.user,
            action="STATION_UPDATED",
            object_type="Station",
            object_id=updated.id,
            summary=f"Updated station {updated.name} status={updated.status}",
            station=updated,
            request=request,
        )
        messages.success(request, f"Station '{updated.name}' updated.")
        return redirect("stations:station_detail", pk=updated.pk)

    return render(
        request,
        "stations/station_form.html",
        {"form": form, "mode": "Update", "station": station},
    )


@login_required
def station_map(request):
    """Interactive Antarctic Station Map showing Maitri & Bharati locations, weather, logistics, and emergency points."""
    stations = list(get_accessible_stations(request.user))
    map_nodes = []
    for st in stations:
        latest_temp = TelemetryReading.objects.filter(
            station=st, metric=TelemetryReading.Metric.AMBIENT_TEMP
        ).first()
        latest_wind = TelemetryReading.objects.filter(
            station=st, metric=TelemetryReading.Metric.WIND_SPEED
        ).first()
        fuel = InventoryItem.objects.filter(
            station=st, category=InventoryItem.Category.FUEL
        ).first()
        open_inc = Incident.objects.filter(station=st).exclude(
            status__in=[Incident.Status.RESOLVED, Incident.Status.CLOSED]
        ).count()
        low_stock = InventoryItem.objects.filter(
            station=st, balance__lte=F("minimum_threshold")
        ).count()

        map_nodes.append(
            {
                "id": st.id,
                "name": st.name,
                "code": st.code,
                "region": st.region,
                "coordinates": st.coordinates,
                "lat": st.latitude,
                "lon": st.longitude,
                "status": st.status,
                "status_label": st.get_status_display(),
                "comms": st.comms_status,
                "temp": f"{latest_temp.value} {latest_temp.unit}" if latest_temp else "N/A",
                "wind": f"{latest_wind.value} {latest_wind.unit}" if latest_wind else "N/A",
                "fuel": f"{fuel.balance} {fuel.unit} (~{fuel.days_remaining}d)" if fuel and fuel.days_remaining else (f"{fuel.balance} {fuel.unit}" if fuel else "N/A"),
                "open_incidents": open_inc,
                "low_stock": low_stock,
            }
        )

    return render(
        request,
        "stations/station_map.html",
        {"map_nodes": map_nodes, "map_nodes_json": json.dumps(map_nodes)},
    )


@login_required
def comms_log_list(request):
    """Communication log across VSAT, Iridium, HF, and VHF channels."""
    stations = get_accessible_stations(request.user)
    selected_station = resolve_selected_station(request)
    logs = CommunicationLog.objects.filter(station__in=stations).select_related(
        "station", "logged_by"
    )
    initial = {"station": selected_station} if selected_station else {}
    form = CommunicationLogForm(request.POST or None, initial=initial, user=request.user)

    if request.method == "POST" and not request.user.is_read_only:
        if form.is_valid():
            entry = form.save(commit=False)
            enforce_station_access(request.user, entry.station)
            entry.logged_by = request.user
            entry.save()
            log_audit(
                actor=request.user,
                action="COMMS_LOGGED",
                object_type="CommunicationLog",
                object_id=entry.id,
                summary=f"Logged {entry.channel} {entry.direction} communication with {entry.correspondent}",
                station=entry.station,
                request=request,
            )
            messages.success(request, "Communication log entry saved.")
            return redirect("stations:comms_log")

    return render(
        request,
        "stations/comms_log.html",
        {"logs": logs[:80], "form": form},
    )


@login_required
def weather_forecast(request):
    """Simulated 5-day Antarctic weather forecast & environmental outlook (academic demo)."""
    station = resolve_selected_station(request)
    weather_outage = SystemSetting.get_bool("WEATHER_API_SIMULATED_OUTAGE", False)
    today = timezone.localdate()

    # Deterministic illustrative 5-day forecast based on station code
    is_bharati = station and station.code == "BHA"
    base_temp = -17 if is_bharati else -22
    forecast = []
    conditions = [
        ("Clear Polar Sky", 28, 1012, "Favorable for outdoor / helipad operations"),
        ("Katabatic Gusts", 64, 998, "Restrict high-elevation antenna work"),
        ("Drifting Snow", 52, 992, "Monitor visibility & field team VHF check-ins"),
        ("Partly Cloudy", 34, 1005, "Nominal logistics & solar auxiliary"),
        ("Cold Calm", 18, 1018, "Optimal window for outdoor maintenance"),
    ]
    for idx, (cond, wind, press, advisory) in enumerate(conditions):
        forecast.append(
            {
                "date": today + timedelta(days=idx),
                "condition": cond,
                "min_temp": base_temp - (idx % 3) * 2 - 3,
                "max_temp": base_temp + (idx % 2) * 2,
                "wind_kmh": wind,
                "pressure_hpa": press,
                "advisory": advisory,
            }
        )

    return render(
        request,
        "stations/weather_forecast.html",
        {
            "station": station,
            "forecast": forecast,
            "weather_outage": weather_outage,
        },
    )


@login_required
def assistant_view(request):
    """AI Operations Assistant page."""
    query = request.POST.get("query", "").strip() if request.method == "POST" else request.GET.get("q", "").strip()
    result = answer_operational_query(request.user, query, request=request) if query else None
    return render(
        request,
        "stations/assistant.html",
        {
            "query": query,
            "result": result,
            "sample_prompts": [
                "How many tasks are pending?",
                "Which inventory items are running low?",
                "Show the latest reported incidents",
                "Which equipment needs maintenance?",
                "What is the current weather and power telemetry?",
                "Who is on duty right now?",
            ],
        },
    )


@require_POST
@login_required
def assistant_ask_api(request):
    """JSON endpoint for the floating AI Operations Assistant drawer."""
    try:
        data = json.loads(request.body.decode("utf-8"))
        query = str(data.get("query", ""))
    except (UnicodeDecodeError, json.JSONDecodeError):
        query = request.POST.get("query", "")
    result = answer_operational_query(request.user, query, request=request)
    return JsonResponse(result)


def manifest_json(request):
    """PWA Web App Manifest for low-bandwidth / offline-capable installation."""
    manifest = {
        "name": "POLAR OPS — Antarctic Station Platform",
        "short_name": "POLAR OPS",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0f2942",
        "theme_color": "#0f2942",
        "description": "Digital Platform for Remote Management of Indian Antarctic Research Stations",
    }
    return JsonResponse(manifest)


def service_worker_js(request):
    """Lightweight offline-first Service Worker caching core UI shell."""
    sw_code = """
const CACHE_NAME = 'polar-ops-v1';
const SHELL_URLS = [
  '/',
  '/static/css/polar_ops.css',
  '/static/js/polar_ops.js',
  '/static/js/offline_pwa.js',
  '/telemetry/sync-queue/'
];

self.addEventListener('install', function(event) {
  event.waitUntil(
    caches.open(CACHE_NAME).then(function(cache) {
      return cache.addAll(SHELL_URLS).catch(function() { return null; });
    })
  );
  self.skipWaiting();
});

self.addEventListener('activate', function(event) {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', function(event) {
  if (event.request.method !== 'GET') return;
  event.respondWith(
    fetch(event.request).then(function(response) {
      return response;
    }).catch(function() {
      return caches.match(event.request);
    })
  );
});
"""
    return HttpResponse(sw_code.strip(), content_type="application/javascript")


@login_required
def station_simulator(request):
    """Digital Twin 'What-If' Expedition & Resupply Stress Simulator."""
    station = resolve_selected_station(request)
    fuel_item = (
        InventoryItem.objects.filter(
            station=station, category=InventoryItem.Category.FUEL
        ).first()
        if station
        else None
    )
    latest_bat = (
        TelemetryReading.objects.filter(
            station=station, metric=TelemetryReading.Metric.BATTERY_LEVEL
        ).first()
        if station
        else None
    )
    roster_count = (
        PersonnelProfile.objects.filter(station=station, is_active=True).count()
        if station
        else 0
    )

    base_fuel_bal = float(fuel_item.balance) if fuel_item else 40000.0
    base_fuel_rate = float(fuel_item.daily_consumption_rate or 450.0) if fuel_item else 450.0
    base_battery = float(latest_bat.value) if latest_bat else 84.0

    try:
        sim_temp = float(request.GET.get("temp", "-24"))
    except ValueError:
        sim_temp = -24.0
    try:
        sim_wind = float(request.GET.get("wind", "48"))
    except ValueError:
        sim_wind = 48.0
    try:
        resupply_delay = int(request.GET.get("delay", "60"))
    except ValueError:
        resupply_delay = 60
    try:
        gen_outage_pct = int(request.GET.get("outage", "0"))
    except ValueError:
        gen_outage_pct = 0

    # Heating demand increases as ambient temperature drops below -20°C
    cold_penalty = 1.0 + max(0.0, (-20.0 - sim_temp) * 0.015)
    adjusted_daily_burn = round(base_fuel_rate * cold_penalty, 1)
    projected_days = round(base_fuel_bal / max(1.0, adjusted_daily_burn), 1)
    exhaustion_date = timezone.localdate() + timedelta(days=int(projected_days))
    resupply_margin_days = round(projected_days - resupply_delay, 1)

    wind_chill = compute_wind_chill(sim_temp, sim_wind)
    solar = compute_polar_daylight(station.latitude if station else -70.7658)
    battery_hours = round((base_battery / 100.0) * 36.0 * (1.0 - (gen_outage_pct / 200.0)), 1)

    recommendations = []
    if resupply_margin_days < 15:
        recommendations.append(
            f"CRITICAL: Fuel autonomy ({projected_days}d) leaves less than 15 days buffer over {resupply_delay}d resupply delay. Initiate non-essential heating setback."
        )
    else:
        recommendations.append(
            f"NOMINAL: Fuel reserves cover {resupply_delay}d resupply window with {resupply_margin_days}d safety margin."
        )
    if gen_outage_pct >= 50:
        recommendations.append(
            f"Generator derated by {gen_outage_pct}%: Battery reserve supports ~{battery_hours}h critical life-support load; shed laboratory loads."
        )
    if wind_chill["eva_status"] != "NOMINAL POLAR EVA":
        recommendations.append(f"Outdoor Safety: {wind_chill['eva_status']} — {wind_chill['advisory']}")

    return render(
        request,
        "stations/simulator.html",
        {
            "station": station,
            "fuel_item": fuel_item,
            "roster_count": roster_count,
            "base_fuel_bal": base_fuel_bal,
            "base_battery": base_battery,
            "sim_temp": sim_temp,
            "sim_wind": sim_wind,
            "resupply_delay": resupply_delay,
            "gen_outage_pct": gen_outage_pct,
            "adjusted_daily_burn": adjusted_daily_burn,
            "projected_days": projected_days,
            "exhaustion_date": exhaustion_date,
            "resupply_margin_days": resupply_margin_days,
            "battery_hours": battery_hours,
            "wind_chill": wind_chill,
            "solar": solar,
            "recommendations": recommendations,
        },
    )
