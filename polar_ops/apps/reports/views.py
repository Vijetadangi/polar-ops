import csv
from datetime import datetime, time

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, F
from django.http import HttpResponse
from django.shortcuts import render
from django.utils import timezone
from django.utils.dateparse import parse_date

from apps.accounts.audit import log_audit
from apps.accounts.models import AuditEvent
from apps.accounts.permissions import (
    enforce_station_access,
    get_accessible_stations,
    require_capability,
    resolve_selected_station,
)
from apps.assets.models import Asset, PredictiveAlert
from apps.incidents.models import Incident
from apps.inventory.models import InventoryItem, InventoryTransaction
from apps.operations.models import Task
from apps.personnel.models import PersonnelProfile
from apps.reports.pdf_utils import build_simple_pdf
from apps.stations.models import Station
from apps.telemetry.models import TelemetryReading


def _get_report_context(request):
    stations = get_accessible_stations(request.user)
    station_param = request.GET.get("station", "").strip()
    start_str = request.GET.get("start_date", "").strip()
    end_str = request.GET.get("end_date", "").strip()
    module = request.GET.get("module", "ALL").strip().upper()

    selected_station = None
    if station_param:
        selected_station = stations.filter(id=station_param).first()
        if selected_station is None and station_param.isdigit():
            station_obj = Station.objects.filter(id=int(station_param)).first()
            if station_obj:
                enforce_station_access(request.user, station_obj)
    elif not request.user.has_global_scope:
        selected_station = stations.first()

    target_stations = (
        Station.objects.filter(id=selected_station.id) if selected_station else stations
    )

    start_date = parse_date(start_str) if start_str else None
    end_date = parse_date(end_str) if end_str else None

    tasks_qs = Task.objects.filter(station__in=target_stations).select_related(
        "station", "assigned_to"
    )
    incidents_qs = Incident.objects.filter(station__in=target_stations).select_related(
        "station", "reported_by"
    )
    inventory_qs = InventoryItem.objects.filter(station__in=target_stations).select_related(
        "station"
    )
    txns_qs = InventoryTransaction.objects.filter(
        item__station__in=target_stations
    ).select_related("item", "item__station", "actor")
    assets_qs = Asset.objects.filter(station__in=target_stations).select_related("station")
    telemetry_qs = TelemetryReading.objects.filter(
        station__in=target_stations
    ).select_related("station")

    if start_date:
        start_dt = timezone.make_aware(datetime.combine(start_date, time.min))
        tasks_qs = tasks_qs.filter(created_at__gte=start_dt)
        incidents_qs = incidents_qs.filter(reported_at__gte=start_dt)
        txns_qs = txns_qs.filter(created_at__gte=start_dt)
        telemetry_qs = telemetry_qs.filter(observed_at__gte=start_dt)
    if end_date:
        end_dt = timezone.make_aware(datetime.combine(end_date, time.max))
        tasks_qs = tasks_qs.filter(created_at__lte=end_dt)
        incidents_qs = incidents_qs.filter(reported_at__lte=end_dt)
        txns_qs = txns_qs.filter(created_at__lte=end_dt)
        telemetry_qs = telemetry_qs.filter(observed_at__lte=end_dt)

    return {
        "stations": stations,
        "selected_station": selected_station,
        "start_date": start_str,
        "end_date": end_str,
        "module": module,
        "tasks": tasks_qs[:200],
        "tasks_count": tasks_qs.count(),
        "incidents": incidents_qs[:200],
        "incidents_count": incidents_qs.count(),
        "inventory_items": inventory_qs[:200],
        "low_stock_count": inventory_qs.filter(balance__lte=F("minimum_threshold")).count(),
        "transactions": txns_qs[:200],
        "assets": assets_qs[:200],
        "telemetry_readings": telemetry_qs[:200],
    }


@require_capability("view_reports")
def operational_summary(request):
    ctx = _get_report_context(request)
    return render(request, "reports/operational_summary.html", ctx)


@require_capability("export_reports")
def export_csv(request):
    ctx = _get_report_context(request)
    module = ctx["module"]
    station_label = ctx["selected_station"].code if ctx["selected_station"] else "ALL"

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = (
        f'attachment; filename="polar_ops_{station_label}_{module.lower()}_report.csv"'
    )
    writer = csv.writer(response)
    writer.writerow(
        ["POLAR OPS Operational Report", f"Station Scope: {station_label}", f"Generated: {timezone.now():%Y-%m-%d %H:%M UTC}"]
    )
    writer.writerow([])

    if module in ("ALL", "TASKS"):
        writer.writerow(["SECTION: TASKS"])
        writer.writerow(["Station", "Title", "Type", "Priority", "Status", "Due Date", "Assignee"])
        for t in ctx["tasks"]:
            writer.writerow(
                [
                    t.station.code,
                    t.title,
                    t.get_task_type_display(),
                    t.priority,
                    t.status,
                    t.due_date or "",
                    t.assigned_to.username if t.assigned_to else "Unassigned",
                ]
            )
        writer.writerow([])

    if module in ("ALL", "INVENTORY"):
        writer.writerow(["SECTION: INVENTORY"])
        writer.writerow(["Station", "Item Code", "Name", "Balance", "Unit", "Threshold", "Low Stock"])
        for item in ctx["inventory_items"]:
            writer.writerow(
                [
                    item.station.code,
                    item.item_code,
                    item.name,
                    item.balance,
                    item.unit,
                    item.minimum_threshold,
                    "YES" if item.is_low_stock else "NO",
                ]
            )
        writer.writerow([])

    if module in ("ALL", "INCIDENTS"):
        writer.writerow(["SECTION: INCIDENTS"])
        writer.writerow(["Tracking ID", "Station", "Category", "Severity", "Status", "Escalation", "Reported At"])
        for inc in ctx["incidents"]:
            writer.writerow(
                [
                    inc.tracking_id,
                    inc.station.code,
                    inc.category,
                    inc.severity,
                    inc.status,
                    inc.escalation_level,
                    f"{inc.reported_at:%Y-%m-%d %H:%M UTC}",
                ]
            )
        writer.writerow([])

    if module in ("ALL", "TELEMETRY"):
        writer.writerow(["SECTION: TELEMETRY"])
        writer.writerow(["Station", "Metric", "Value", "Unit", "Source", "Quality", "Observed At"])
        for r in ctx["telemetry_readings"]:
            writer.writerow(
                [
                    r.station.code,
                    r.metric,
                    r.value,
                    r.unit,
                    r.source,
                    r.data_quality,
                    f"{r.observed_at:%Y-%m-%d %H:%M UTC}",
                ]
            )

    log_audit(
        actor=request.user,
        action="REPORT_EXPORTED_CSV",
        object_type="Report",
        object_id=module,
        summary=f"Exported CSV report (station={station_label}, module={module})",
        station=ctx["selected_station"],
        request=request,
    )
    return response


@require_capability("export_reports")
def export_pdf(request):
    ctx = _get_report_context(request)
    module = ctx["module"]
    station_label = ctx["selected_station"].name if ctx["selected_station"] else "All Accessible Stations"

    lines = [
        f"Station Scope: {station_label}",
        f"Date Filter: {ctx['start_date'] or 'Beginning'} to {ctx['end_date'] or 'Present'}",
        f"Summary Counts -> Tasks: {ctx['tasks_count']} | Incidents: {ctx['incidents_count']} | Low Stock Items: {ctx['low_stock_count']}",
        "-" * 85,
    ]

    if module in ("ALL", "TASKS"):
        lines.append("TASKS & MAINTENANCE:")
        for t in ctx["tasks"][:40]:
            assignee = t.assigned_to.username if t.assigned_to else "Unassigned"
            lines.append(f"  [{t.station.code}] {t.title} | {t.priority} | {t.status} | Due: {t.due_date or '-'} | {assignee}")
        lines.append("")

    if module in ("ALL", "INVENTORY"):
        lines.append("INVENTORY BALANCES:")
        for item in ctx["inventory_items"][:40]:
            flag = " [LOW STOCK]" if item.is_low_stock else ""
            lines.append(
                f"  [{item.station.code}] {item.item_code} {item.name}: {item.balance} {item.unit} (Min: {item.minimum_threshold}){flag}"
            )
        lines.append("")

    if module in ("ALL", "INCIDENTS"):
        lines.append("INCIDENTS & ESCALATION:")
        for inc in ctx["incidents"][:40]:
            lines.append(
                f"  {inc.tracking_id} [{inc.station.code}] {inc.severity} | {inc.status} | {inc.description[:55]}"
            )
        lines.append("")

    if module in ("ALL", "TELEMETRY"):
        lines.append("TELEMETRY OBSERVATIONS:")
        for r in ctx["telemetry_readings"][:30]:
            lines.append(
                f"  [{r.station.code}] {r.metric}: {r.value} {r.unit} | Source: {r.source} | Quality: {r.data_quality}"
            )

    pdf_bytes = build_simple_pdf(
        title="POLAR OPS - Operational Summary Report",
        subtitle=f"NCPOR Academic Prototype | Generated {timezone.localtime():%Y-%m-%d %H:%M %Z}",
        lines=lines,
    )

    log_audit(
        actor=request.user,
        action="REPORT_EXPORTED_PDF",
        object_type="Report",
        object_id=module,
        summary=f"Exported PDF report (station={station_label}, module={module})",
        station=ctx["selected_station"],
        request=request,
    )

    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="polar_ops_{module.lower()}_report.pdf"'
    return response


@require_capability("view_audit")
def audit_log_list(request):
    stations = get_accessible_stations(request.user)
    qs = AuditEvent.objects.select_related("actor", "station")

    if not request.user.has_global_scope:
        qs = qs.filter(station__in=stations)

    action_filter = request.GET.get("action", "").strip()
    actor_filter = request.GET.get("actor", "").strip()
    object_type = request.GET.get("object_type", "").strip()
    station_id = request.GET.get("station", "").strip()

    if action_filter:
        qs = qs.filter(action__icontains=action_filter)
    if actor_filter:
        qs = qs.filter(actor_username__icontains=actor_filter)
    if object_type:
        qs = qs.filter(object_type__icontains=object_type)
    if station_id:
        qs = qs.filter(station_id=station_id)

    paginator = Paginator(qs, 25)
    page_obj = paginator.get_page(request.GET.get("page"))

    return render(
        request,
        "reports/audit_log.html",
        {
            "events": page_obj,
            "page_obj": page_obj,
            "stations": stations,
            "action_filter": action_filter,
            "actor_filter": actor_filter,
            "object_type": object_type,
            "station_id": station_id,
        },
    )


@login_required
def analytics_view(request):
    """Advanced Analytics, Fuel Autonomy, Equipment Health & System Architecture Diagrams."""
    stations = get_accessible_stations(request.user)
    selected_station = resolve_selected_station(request)
    target_stations = (
        stations.filter(id=selected_station.id)
        if (selected_station and not request.user.has_global_scope)
        else stations
    )

    # Task status counts
    task_counts = {
        row["status"]: row["c"]
        for row in Task.objects.filter(station__in=target_stations)
        .values("status")
        .annotate(c=Count("id"))
    }
    task_bars = [
        ("Open", task_counts.get(Task.Status.OPEN, 0), "#0284c7"),
        ("In Progress", task_counts.get(Task.Status.IN_PROGRESS, 0), "#d97706"),
        ("Blocked", task_counts.get(Task.Status.BLOCKED, 0), "#dc2626"),
        ("Completed", task_counts.get(Task.Status.COMPLETED, 0), "#059669"),
    ]
    task_max = max([b[1] for b in task_bars] + [1])

    # Incident severity counts
    inc_counts = {
        row["severity"]: row["c"]
        for row in Incident.objects.filter(station__in=target_stations)
        .values("severity")
        .annotate(c=Count("id"))
    }
    incident_bars = [
        ("Critical", inc_counts.get(Incident.Severity.CRITICAL, 0), "#991b1b"),
        ("High", inc_counts.get(Incident.Severity.HIGH, 0), "#dc2626"),
        ("Medium", inc_counts.get(Incident.Severity.MEDIUM, 0), "#d97706"),
        ("Low", inc_counts.get(Incident.Severity.LOW, 0), "#0284c7"),
    ]
    inc_max = max([b[1] for b in incident_bars] + [1])

    # Asset condition breakdown
    asset_counts = {
        row["condition"]: row["c"]
        for row in Asset.objects.filter(station__in=target_stations)
        .values("condition")
        .annotate(c=Count("id"))
    }
    asset_bars = [
        ("Operational", asset_counts.get(Asset.Condition.OPERATIONAL, 0), "#059669"),
        ("Degraded", asset_counts.get(Asset.Condition.DEGRADED, 0), "#d97706"),
        ("Maint. Req", asset_counts.get(Asset.Condition.MAINTENANCE_REQUIRED, 0), "#dc2626"),
        ("Out of Svc", asset_counts.get(Asset.Condition.OUT_OF_SERVICE, 0), "#475569"),
    ]
    asset_max = max([b[1] for b in asset_bars] + [1])

    # Personnel duty stats
    personnel_counts = {
        row["shift_status"]: row["c"]
        for row in PersonnelProfile.objects.filter(station__in=target_stations, is_active=True)
        .values("shift_status")
        .annotate(c=Count("id"))
    }
    personnel_bars = [
        ("On Duty", personnel_counts.get(PersonnelProfile.ShiftStatus.ON_DUTY, 0), "#059669"),
        ("Checked In", personnel_counts.get(PersonnelProfile.ShiftStatus.CHECKED_IN, 0), "#0284c7"),
        ("Standby", personnel_counts.get(PersonnelProfile.ShiftStatus.STANDBY, 0), "#d97706"),
        ("Off Duty", personnel_counts.get(PersonnelProfile.ShiftStatus.OFF_DUTY, 0), "#64748b"),
    ]
    pers_max = max([b[1] for b in personnel_bars] + [1])

    # Inventory consumption & fuel autonomy
    fuel_items = list(
        InventoryItem.objects.filter(
            station__in=target_stations, category=InventoryItem.Category.FUEL
        ).select_related("station")
    )
    expiring_supplies = [
        item
        for item in InventoryItem.objects.filter(station__in=target_stations)
        .exclude(expiry_date__isnull=True)
        .select_related("station")
        if item.is_expiring_soon
    ]
    recent_movements = InventoryTransaction.objects.filter(
        item__station__in=target_stations
    ).select_related("item", "item__station")[:12]

    # Power & Generator Temp series
    power_series = list(
        reversed(
            TelemetryReading.objects.filter(
                station__in=target_stations, metric=TelemetryReading.Metric.POWER_LOAD
            ).order_by("-observed_at")[:10]
        )
    )
    gen_temp_series = list(
        reversed(
            TelemetryReading.objects.filter(
                station__in=target_stations, metric=TelemetryReading.Metric.GENERATOR_TEMP
            ).order_by("-observed_at")[:10]
        )
    )
    predictive_alerts = PredictiveAlert.objects.filter(
        station__in=target_stations, status=PredictiveAlert.Status.OPEN
    ).select_related("asset", "station")

    return render(
        request,
        "reports/analytics.html",
        {
            "selected_station": selected_station,
            "task_bars": [(lbl, val, col, int((val / task_max) * 100)) for lbl, val, col in task_bars],
            "incident_bars": [(lbl, val, col, int((val / inc_max) * 100)) for lbl, val, col in incident_bars],
            "asset_bars": [(lbl, val, col, int((val / asset_max) * 100)) for lbl, val, col in asset_bars],
            "personnel_bars": [(lbl, val, col, int((val / pers_max) * 100)) for lbl, val, col in personnel_bars],
            "fuel_items": fuel_items,
            "expiring_supplies": expiring_supplies,
            "recent_movements": recent_movements,
            "power_series": power_series,
            "gen_temp_series": gen_temp_series,
            "predictive_alerts": predictive_alerts,
        },
    )
