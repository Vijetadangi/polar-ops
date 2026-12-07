from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.audit import log_audit, notify_users
from apps.accounts.models import Notification
from apps.accounts.permissions import (
    enforce_station_access,
    get_accessible_stations,
    require_capability,
    resolve_selected_station,
    user_has_capability,
)
from apps.operations.forms import ShiftLogForm, TaskForm, TaskUpdateForm
from apps.operations.models import ShiftLog, Task


@login_required
def task_list(request):
    stations = get_accessible_stations(request.user)
    selected_station = resolve_selected_station(request)
    qs = Task.objects.filter(station__in=stations).select_related(
        "station", "assigned_to", "asset", "created_by"
    )

    if not request.user.has_global_scope and selected_station:
        qs = qs.filter(station=selected_station)
    elif request.GET.get("station") and selected_station:
        qs = qs.filter(station=selected_station)

    status_filter = request.GET.get("status", "").strip()
    type_filter = request.GET.get("task_type", "").strip()
    overdue_only = request.GET.get("overdue", "") == "1"

    if status_filter:
        qs = qs.filter(status=status_filter)
    if type_filter:
        qs = qs.filter(task_type=type_filter)
    if overdue_only:
        qs = qs.filter(
            status__in=[Task.Status.OPEN, Task.Status.IN_PROGRESS, Task.Status.BLOCKED],
            due_date__lt=timezone.localdate(),
        )

    return render(
        request,
        "operations/task_list.html",
        {
            "tasks": qs,
            "status_choices": Task.Status.choices,
            "type_choices": Task.TaskType.choices,
            "status_filter": status_filter,
            "type_filter": type_filter,
            "overdue_only": overdue_only,
        },
    )


@require_capability("manage_tasks", "submit_requests")
def task_create(request):
    can_manage = user_has_capability(request.user, "manage_tasks")
    selected_station = resolve_selected_station(request)
    initial = {"station": selected_station} if selected_station else {}

    form = TaskForm(
        request.POST or None,
        initial=initial,
        user=request.user,
        is_request_only=not can_manage,
    )
    if request.method == "POST" and form.is_valid():
        task = form.save(commit=False)
        enforce_station_access(request.user, task.station)
        if task.asset_id and task.asset.station_id != task.station_id:
            form.add_error("asset", "Selected asset belongs to a different station.")
        else:
            task.created_by = request.user
            if not can_manage:
                task.task_type = Task.TaskType.RESEARCH_REQUEST
                task.assigned_to = None
            task.save()
            log_audit(
                actor=request.user,
                action="TASK_CREATED",
                object_type="Task",
                object_id=task.id,
                summary=f"Created task '{task.title}' (priority={task.priority})",
                station=task.station,
                request=request,
            )
            if task.assigned_to:
                notify_users(
                    recipients=[task.assigned_to],
                    title=f"Task Assigned: {task.title}",
                    message=f"You were assigned task '{task.title}' at {task.station.name}.",
                    level=Notification.Level.WARNING
                    if task.priority in (Task.Priority.HIGH, Task.Priority.CRITICAL)
                    else Notification.Level.INFO,
                    station=task.station,
                    link_url=reverse("operations:task_detail", args=[task.pk]),
                )
            messages.success(request, f"Task '{task.title}' created.")
            return redirect("operations:task_detail", pk=task.pk)

    return render(
        request,
        "operations/task_form.html",
        {"form": form, "is_request_only": not can_manage},
    )


@login_required
def task_detail(request, pk: int):
    task = get_object_or_404(
        Task.objects.select_related("station", "assigned_to", "created_by", "asset"), pk=pk
    )
    enforce_station_access(request.user, task.station)
    return render(request, "operations/task_detail.html", {"task": task})


@require_capability("manage_tasks", "update_tasks")
def task_update(request, pk: int):
    task = get_object_or_404(Task, pk=pk)
    enforce_station_access(request.user, task.station)
    can_reassign = user_has_capability(request.user, "manage_tasks")
    previous_assignee_id = task.assigned_to_id
    previous_status = task.status

    form = TaskUpdateForm(
        request.POST or None,
        request.FILES or None,
        instance=task,
        can_reassign=can_reassign,
    )
    if request.method == "POST":
        if form.is_valid():
            updated = form.save(commit=False)
            if updated.status == Task.Status.COMPLETED and not updated.completed_at:
                updated.completed_at = timezone.now()
            elif updated.status != Task.Status.COMPLETED:
                updated.completed_at = None
            updated.save()
            log_audit(
                actor=request.user,
                action="TASK_UPDATED",
                object_type="Task",
                object_id=updated.id,
                summary=f"Task '{updated.title}' updated: {previous_status} -> {updated.status}",
                station=updated.station,
                request=request,
            )
            if updated.assigned_to and updated.assigned_to_id != previous_assignee_id:
                notify_users(
                    recipients=[updated.assigned_to],
                    title=f"Task Assigned: {updated.title}",
                    message=f"You were assigned task '{updated.title}' at {updated.station.name}.",
                    station=updated.station,
                    link_url=reverse("operations:task_detail", args=[updated.pk]),
                )
            messages.success(request, f"Task '{updated.title}' updated.")
            return redirect("operations:task_detail", pk=updated.pk)
        else:
            # Preserve status/notes changes if only evidence_file failed validation (Section 3.2.3)
            if "evidence_file" in form.errors and len(form.errors) == 1:
                new_status = request.POST.get("status", task.status)
                try:
                    task.validate_transition(new_status)
                    task.status = new_status
                    task.completion_notes = request.POST.get(
                        "completion_notes", task.completion_notes
                    )
                    if task.status == Task.Status.COMPLETED and not task.completed_at:
                        task.completed_at = timezone.now()
                    task.save(update_fields=["status", "completion_notes", "completed_at", "updated_at"])
                    messages.warning(
                        request,
                        "Task details were saved, but the evidence attachment failed validation and was not stored.",
                    )
                except ValidationError:
                    pass

    return render(request, "operations/task_update_form.html", {"form": form, "task": task})


@login_required
def shift_log_list(request):
    stations = get_accessible_stations(request.user)
    logs = ShiftLog.objects.filter(station__in=stations).select_related("station", "author")
    return render(request, "operations/shift_log_list.html", {"shift_logs": logs[:100]})


@require_capability("manage_tasks", "update_tasks")
def shift_log_create(request):
    selected_station = resolve_selected_station(request)
    initial = {"station": selected_station} if selected_station else {}
    form = ShiftLogForm(request.POST or None, initial=initial, user=request.user)
    if request.method == "POST" and form.is_valid():
        entry = form.save(commit=False)
        enforce_station_access(request.user, entry.station)
        entry.author = request.user
        entry.save()
        log_audit(
            actor=request.user,
            action="SHIFT_LOG_CREATED",
            object_type="ShiftLog",
            object_id=entry.id,
            summary=f"Recorded shift handover log '{entry.shift_label}'",
            station=entry.station,
            request=request,
        )
        messages.success(request, "Shift log recorded.")
        return redirect("operations:shift_log_list")
    return render(request, "operations/shift_log_form.html", {"form": form})
