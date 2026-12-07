from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit, notify_users
from apps.accounts.models import Notification, User
from apps.accounts.permissions import (
    enforce_station_access,
    get_accessible_stations,
    require_capability,
    resolve_selected_station,
)
from apps.assets.forms import AssetForm, AssetInspectionForm
from apps.assets.models import Asset, AssetInspection, PredictiveAlert
from apps.assets.predictive import run_predictive_analysis_for_station
from apps.operations.models import Task


@login_required
def asset_list(request):
    stations = get_accessible_stations(request.user)
    selected_station = resolve_selected_station(request)
    qs = Asset.objects.filter(station__in=stations).select_related("station")

    if not request.user.has_global_scope and selected_station:
        qs = qs.filter(station=selected_station)
    elif request.GET.get("station") and selected_station:
        qs = qs.filter(station=selected_station)

    category = request.GET.get("category", "").strip()
    condition = request.GET.get("condition", "").strip()
    if category:
        qs = qs.filter(category=category)
    if condition:
        qs = qs.filter(condition=condition)

    return render(
        request,
        "assets/asset_list.html",
        {
            "assets": qs,
            "category_choices": Asset.Category.choices,
            "condition_choices": Asset.Condition.choices,
            "selected_category": category,
            "selected_condition": condition,
        },
    )


@login_required
def asset_detail(request, pk: int):
    asset = get_object_or_404(Asset.objects.select_related("station"), pk=pk)
    enforce_station_access(request.user, asset.station)
    inspections = asset.inspections.select_related("inspector")
    tasks = asset.tasks.select_related("assigned_to").order_by("-created_at")[:10]
    return render(
        request,
        "assets/asset_detail.html",
        {"asset": asset, "inspections": inspections, "tasks": tasks},
    )


@require_capability("manage_assets")
def asset_create(request):
    selected_station = resolve_selected_station(request)
    initial = {"station": selected_station} if selected_station else {}
    form = AssetForm(request.POST or None, initial=initial, user=request.user)
    if request.method == "POST" and form.is_valid():
        asset = form.save(commit=False)
        enforce_station_access(request.user, asset.station)
        asset.save()
        log_audit(
            actor=request.user,
            action="ASSET_CREATED",
            object_type="Asset",
            object_id=asset.id,
            summary=f"Registered asset {asset.asset_tag} ({asset.name})",
            station=asset.station,
            request=request,
        )
        messages.success(request, f"Asset '{asset.asset_tag}' registered.")
        return redirect("assets:asset_detail", pk=asset.pk)
    return render(request, "assets/asset_form.html", {"form": form, "mode": "Register"})


@require_capability("manage_assets")
def asset_edit(request, pk: int):
    asset = get_object_or_404(Asset, pk=pk)
    enforce_station_access(request.user, asset.station)
    form = AssetForm(request.POST or None, instance=asset, user=request.user)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        enforce_station_access(request.user, updated.station)
        updated.save()
        log_audit(
            actor=request.user,
            action="ASSET_UPDATED",
            object_type="Asset",
            object_id=updated.id,
            summary=f"Updated asset {updated.asset_tag} condition={updated.condition}",
            station=updated.station,
            request=request,
        )
        messages.success(request, f"Asset '{updated.asset_tag}' updated.")
        return redirect("assets:asset_detail", pk=updated.pk)
    return render(request, "assets/asset_form.html", {"form": form, "mode": "Edit", "asset": asset})


@require_capability("inspect_assets")
def inspection_create(request, pk: int):
    asset = get_object_or_404(Asset, pk=pk)
    enforce_station_access(request.user, asset.station)
    initial = {
        "inspected_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
        "condition_observed": asset.condition,
    }
    form = AssetInspectionForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            inspection = form.save(commit=False)
            inspection.asset = asset
            inspection.inspector = request.user
            inspection.save()

            asset.condition = inspection.condition_observed
            asset.last_inspected_at = inspection.inspected_at
            if inspection.next_due_date:
                asset.next_inspection_due = inspection.next_due_date
            asset.save(
                update_fields=[
                    "condition",
                    "last_inspected_at",
                    "next_inspection_due",
                    "updated_at",
                ]
            )
        log_audit(
            actor=request.user,
            action="ASSET_INSPECTED",
            object_type="AssetInspection",
            object_id=inspection.id,
            summary=f"Inspected {asset.asset_tag}: {inspection.condition_observed}",
            station=asset.station,
            request=request,
        )
        messages.success(request, f"Inspection recorded for {asset.asset_tag}.")
        return redirect("assets:asset_detail", pk=asset.pk)
    return render(
        request,
        "assets/inspection_form.html",
        {"form": form, "asset": asset},
    )


@login_required
def inspection_history(request):
    stations = get_accessible_stations(request.user)
    inspections = AssetInspection.objects.filter(asset__station__in=stations).select_related(
        "asset", "asset__station", "inspector"
    )
    return render(
        request,
        "assets/inspection_history.html",
        {"inspections": inspections[:100]},
    )


@login_required
def predictive_list(request):
    stations = get_accessible_stations(request.user)
    selected_station = resolve_selected_station(request)
    if not PredictiveAlert.objects.filter(station__in=stations).exists():
        for st in stations:
            run_predictive_analysis_for_station(st)

    alerts = PredictiveAlert.objects.filter(station__in=stations).select_related(
        "station", "asset"
    )
    if not request.user.has_global_scope and selected_station:
        alerts = alerts.filter(station=selected_station)

    return render(
        request,
        "assets/predictive_list.html",
        {"alerts": alerts, "selected_station": selected_station},
    )


@require_POST
@require_capability("inspect_assets", "manage_assets")
def run_predictive_scan(request):
    stations = get_accessible_stations(request.user)
    total = 0
    for st in stations:
        total += len(run_predictive_analysis_for_station(st))
    log_audit(
        actor=request.user,
        action="PREDICTIVE_SCAN_RUN",
        object_type="PredictiveAlert",
        summary=f"Ran AI predictive maintenance scan across {stations.count()} station(s); {total} active finding(s).",
        station=resolve_selected_station(request),
        request=request,
    )
    messages.info(request, f"Predictive maintenance scan completed ({total} active finding(s)).")
    return redirect("assets:predictive_list")


@require_POST
@require_capability("manage_tasks", "inspect_assets")
def create_task_from_alert(request, pk: int):
    alert = get_object_or_404(PredictiveAlert.objects.select_related("station", "asset"), pk=pk)
    enforce_station_access(request.user, alert.station)

    if alert.status == PredictiveAlert.Status.TASK_CREATED and alert.linked_task_id:
        messages.info(request, "A maintenance task has already been scheduled for this alert.")
        return redirect("operations:task_detail", pk=alert.linked_task_id)

    assignee = User.objects.filter(
        station_scope=alert.station,
        role=User.Role.ENGINEER,
        is_active=True,
    ).first()

    with transaction.atomic():
        task = Task.objects.create(
            station=alert.station,
            title=f"[AI PdM] {alert.recommended_action[:130]}",
            description=(
                f"Auto-recommended by Predictive Maintenance (Risk: {alert.risk_score}%, Confidence: {alert.confidence}%).\n\n"
                f"Finding: {alert.finding}"
            ),
            task_type=Task.TaskType.MAINTENANCE,
            priority=Task.Priority.HIGH if alert.risk_score >= 75 else Task.Priority.NORMAL,
            status=Task.Status.OPEN,
            assigned_to=assignee,
            created_by=request.user,
            asset=alert.asset,
            due_date=timezone.localdate() + timezone.timedelta(days=2),
        )
        alert.status = PredictiveAlert.Status.TASK_CREATED
        alert.linked_task_id = task.id
        alert.save(update_fields=["status", "linked_task_id"])

    if assignee:
        notify_users(
            recipients=[assignee],
            title=f"AI Maintenance Task Assigned: {alert.asset.asset_tag}",
            message=alert.recommended_action,
            level=Notification.Level.WARNING,
            station=alert.station,
            link_url=reverse("operations:task_detail", args=[task.pk]),
        )

    log_audit(
        actor=request.user,
        action="PREDICTIVE_TASK_CREATED",
        object_type="Task",
        object_id=task.id,
        summary=f"Created maintenance task from predictive alert on {alert.asset.asset_tag}",
        station=alert.station,
        request=request,
    )
    messages.success(request, f"Maintenance task #{task.id} scheduled for {alert.asset.asset_tag}.")
    return redirect("operations:task_detail", pk=task.pk)


@require_POST
@require_capability("manage_assets", "inspect_assets")
def dismiss_predictive_alert(request, pk: int):
    alert = get_object_or_404(PredictiveAlert, pk=pk)
    enforce_station_access(request.user, alert.station)
    alert.status = PredictiveAlert.Status.DISMISSED
    alert.save(update_fields=["status"])
    messages.info(request, "Predictive recommendation dismissed after human review.")
    return redirect("assets:predictive_list")
