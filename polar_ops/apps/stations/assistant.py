"""
RBAC- and station-scope-aware AI Operations Assistant for POLAR OPS.
Answers operational questions using verified relational database state within
the authenticated user's station scope and permissions.
"""

from django.db.models import F
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.permissions import get_accessible_stations, resolve_selected_station, user_has_capability
from apps.assets.models import Asset, PredictiveAlert
from apps.assets.predictive import run_predictive_analysis_for_station
from apps.incidents.models import Incident
from apps.inventory.models import InventoryItem
from apps.operations.models import Task
from apps.personnel.models import PersonnelProfile
from apps.telemetry.models import TelemetryReading


def answer_operational_query(user: User, query: str, request=None) -> dict:
    """Process a natural-language question and return structured answer + links."""
    q = (query or "").strip().lower()
    stations = get_accessible_stations(user)
    active_station = resolve_selected_station(request) if request else stations.first()
    target_stations = (
        stations.filter(id=active_station.id)
        if (active_station and not user.has_global_scope)
        else stations
    )
    scope_label = active_station.name if (active_station and not user.has_global_scope) else "All Accessible Stations"

    if not q:
        return {
            "answer": "Ask me about pending tasks, low inventory, fuel autonomy, recent incidents, predictive maintenance, personnel on duty, or weather telemetry.",
            "items": [],
            "links": [],
        }

    # 1. Tasks / Pending / Overdue
    if any(k in q for k in ("task", "pending", "overdue", "work order", "todo")):
        open_qs = Task.objects.filter(
            station__in=target_stations,
            status__in=[Task.Status.OPEN, Task.Status.IN_PROGRESS, Task.Status.BLOCKED],
        ).select_related("station", "assigned_to")
        today = timezone.localdate()
        overdue_qs = open_qs.filter(due_date__lt=today)
        items = [
            f"[{t.station.code}] {t.title} — {t.get_status_display()} (Priority: {t.priority}, Due: {t.due_date or '—'})"
            for t in open_qs[:6]
        ]
        return {
            "answer": (
                f"In {scope_label}, there are {open_qs.count()} pending/open task(s), "
                f"of which {overdue_qs.count()} are overdue."
            ),
            "items": items,
            "links": [{"label": "Open Task Board", "url": reverse("operations:task_list")}],
        }

    # 2. Fuel / Inventory / Low Stock / Expiring Food & Medical
    if any(k in q for k in ("inventory", "stock", "low", "fuel", "supply", "food", "medical", "expir")):
        inv_qs = InventoryItem.objects.filter(station__in=target_stations).select_related("station")
        low_qs = inv_qs.filter(balance__lte=F("minimum_threshold"))
        fuel_qs = inv_qs.filter(category=InventoryItem.Category.FUEL)

        details = [
            f"[{i.station.code}] {i.item_code} ({i.name}): {i.balance} {i.unit} (Min: {i.minimum_threshold})"
            for i in low_qs[:5]
        ]
        fuel_notes = []
        for f_item in fuel_qs:
            days = f_item.days_remaining
            if days is not None:
                fuel_notes.append(f"{f_item.station.code} {f_item.name}: ~{days} days remaining ({f_item.balance} {f_item.unit})")
            else:
                fuel_notes.append(f"{f_item.station.code} {f_item.name}: {f_item.balance} {f_item.unit}")

        expiring = [
            f"[{i.station.code}] {i.name} expires {i.expiry_date}"
            for i in inv_qs.exclude(expiry_date__isnull=True)
            if i.is_expiring_soon
        ]

        answer_parts = [f"{low_qs.count()} inventory item(s) are at or below threshold in {scope_label}."]
        if fuel_notes:
            answer_parts.append("Fuel status: " + "; ".join(fuel_notes) + ".")
        if expiring:
            answer_parts.append(f"{len(expiring)} food/medical item(s) expire within 30 days.")

        return {
            "answer": " ".join(answer_parts),
            "items": details + expiring[:3],
            "links": [
                {"label": "View Low Stock", "url": reverse("inventory:item_list") + "?low_stock=1"},
                {"label": "All Inventory", "url": reverse("inventory:item_list")},
            ],
        }

    # 3. Incidents / Alerts / Emergency
    if any(k in q for k in ("incident", "alert", "emergency", "safety", "critical")):
        inc_qs = Incident.objects.filter(station__in=target_stations).select_related("station")
        open_inc = inc_qs.exclude(status__in=[Incident.Status.RESOLVED, Incident.Status.CLOSED])
        items = [
            f"{inc.tracking_id} [{inc.station.code}] {inc.severity} — {inc.get_status_display()}: {inc.description[:90]}"
            for inc in inc_qs[:5]
        ]
        return {
            "answer": (
                f"There are {open_inc.count()} active incident(s) ({inc_qs.count()} total logged) in {scope_label}. "
                f"Reminder: Official emergencies must follow NCPOR station protocols."
            ),
            "items": items,
            "links": [{"label": "Incident Queue", "url": reverse("incidents:incident_list")}],
        }

    # 4. Equipment / Predictive Maintenance / Generator
    if any(k in q for k in ("equipment", "asset", "maintenance", "predict", "generator", "ai", "health", "inspect")):
        for st in target_stations:
            run_predictive_analysis_for_station(st)
        alerts = PredictiveAlert.objects.filter(
            station__in=target_stations, status=PredictiveAlert.Status.OPEN
        ).select_related("asset", "station")
        degraded = Asset.objects.filter(station__in=target_stations).exclude(
            condition=Asset.Condition.OPERATIONAL
        )
        items = [
            f"[{a.station.code}] {a.asset.asset_tag} — Risk {a.risk_score}% (Confidence {a.confidence}%): {a.recommended_action}"
            for a in alerts[:5]
        ]
        return {
            "answer": (
                f"AI Predictive Maintenance identified {alerts.count()} active recommendation(s) "
                f"and {degraded.count()} degraded/non-operational asset(s) in {scope_label}."
            ),
            "items": items,
            "links": [
                {"label": "Predictive Maintenance", "url": reverse("assets:predictive_list")},
                {"label": "Equipment Register", "url": reverse("assets:asset_list")},
            ],
        }

    # 5. Weather / Telemetry / IoT / Power / Battery / Temperature
    if any(k in q for k in ("weather", "temp", "wind", "telemetry", "sensor", "iot", "power", "battery", "humid")):
        readings = TelemetryReading.objects.filter(station__in=target_stations).select_related("station")[:6]
        items = [
            f"[{r.station.code}] {r.get_metric_display()}: {r.value} {r.unit} "
            f"({'SAMPLE' if r.is_sample else r.get_source_display()}{', STALE' if r.is_stale else ''})"
            for r in readings
        ]
        return {
            "answer": f"Latest environmental & IoT readings in {scope_label} (all sample/simulated tags preserved):",
            "items": items,
            "links": [
                {"label": "Live Telemetry & IoT", "url": reverse("telemetry:telemetry_list")},
                {"label": "Station Map", "url": reverse("stations:station_map")},
            ],
        }

    # 6. Personnel / Roster / Duty
    if any(k in q for k in ("personnel", "staff", "roster", "duty", "who", "team", "employee")):
        roster = PersonnelProfile.objects.filter(station__in=target_stations, is_active=True).select_related("station")
        on_duty = roster.filter(
            shift_status__in=[PersonnelProfile.ShiftStatus.ON_DUTY, PersonnelProfile.ShiftStatus.CHECKED_IN]
        )
        items = [
            f"[{p.station.code}] {p.full_name} — {p.role_title} ({p.get_shift_status_display()})"
            for p in on_duty[:6]
        ]
        return {
            "answer": f"{roster.count()} active personnel on roster in {scope_label} ({on_duty.count()} on duty / checked in).",
            "items": items,
            "links": [{"label": "Personnel Roster", "url": reverse("personnel:roster_list")}],
        }

    # 7. Map / Stations
    if any(k in q for k in ("map", "maitri", "bharati", "station", "location")):
        items = [
            f"{st.name} ({st.code}): {st.get_status_display()} — {st.region} ({st.coordinates})"
            for st in target_stations
        ]
        return {
            "answer": f"Station status summary for {scope_label}:",
            "items": items,
            "links": [{"label": "Interactive Station Map", "url": reverse("stations:station_map")}],
        }

    # Fallback helpful prompt
    links = [{"label": "Command Center", "url": reverse("stations:dashboard")}]
    if user_has_capability(user, "view_reports"):
        links.append({"label": "Analytics & Reports", "url": reverse("reports:analytics")})
    return {
        "answer": (
            "I can answer questions about your accessible stations (" + scope_label + "). "
            "Try asking: 'How many tasks are pending?', 'Which inventory items are running low?', "
            "'Show the latest reported incidents', 'Which equipment needs maintenance?', or 'What is the current weather?'."
        ),
        "items": [],
        "links": links,
    }
