from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit
from apps.accounts.permissions import (
    enforce_station_access,
    get_accessible_stations,
    require_capability,
    resolve_selected_station,
)
from apps.personnel.forms import DutyAssignmentForm, PersonnelProfileForm
from apps.personnel.models import DutyAssignment, PersonnelProfile


@login_required
def roster_list(request):
    stations = get_accessible_stations(request.user)
    selected_station = resolve_selected_station(request)
    qs = PersonnelProfile.objects.filter(station__in=stations).select_related("station", "user")

    if request.GET.get("station") and selected_station:
        qs = qs.filter(station=selected_station)
    elif not request.user.has_global_scope and selected_station:
        qs = qs.filter(station=selected_station)

    status_filter = request.GET.get("status", "").strip()
    if status_filter == "inactive":
        qs = qs.filter(is_active=False)
    elif status_filter == "all":
        pass
    else:
        qs = qs.filter(is_active=True)

    return render(
        request,
        "personnel/roster_list.html",
        {
            "personnel_list": qs,
            "selected_station": selected_station,
            "status_filter": status_filter,
        },
    )


@require_capability("manage_personnel")
def personnel_create(request):
    selected_station = resolve_selected_station(request)
    initial = {"station": selected_station} if selected_station else {}
    form = PersonnelProfileForm(request.POST or None, initial=initial, user=request.user)
    if request.method == "POST" and form.is_valid():
        person = form.save(commit=False)
        enforce_station_access(request.user, person.station)
        person.save()
        log_audit(
            actor=request.user,
            action="PERSONNEL_CREATED",
            object_type="PersonnelProfile",
            object_id=person.id,
            summary=f"Added {person.full_name} ({person.expedition_code}) to {person.station.name}",
            station=person.station,
            request=request,
        )
        messages.success(request, f"Personnel record for {person.full_name} created.")
        return redirect("personnel:roster_list")
    return render(request, "personnel/personnel_form.html", {"form": form, "mode": "Add"})


@require_capability("manage_personnel")
def personnel_edit(request, pk: int):
    person = get_object_or_404(PersonnelProfile, pk=pk)
    enforce_station_access(request.user, person.station)
    form = PersonnelProfileForm(request.POST or None, instance=person, user=request.user)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        enforce_station_access(request.user, updated.station)
        updated.save()
        log_audit(
            actor=request.user,
            action="PERSONNEL_UPDATED",
            object_type="PersonnelProfile",
            object_id=updated.id,
            summary=f"Updated roster record for {updated.full_name} ({updated.shift_status})",
            station=updated.station,
            request=request,
        )
        messages.success(request, f"Updated {updated.full_name}.")
        return redirect("personnel:roster_list")
    return render(
        request,
        "personnel/personnel_form.html",
        {"form": form, "mode": "Edit", "person": person},
    )


@require_POST
@require_capability("manage_personnel")
def personnel_toggle_active(request, pk: int):
    person = get_object_or_404(PersonnelProfile, pk=pk)
    enforce_station_access(request.user, person.station)
    person.is_active = not person.is_active
    person.save(update_fields=["is_active", "updated_at"])
    state_label = "activated" if person.is_active else "deactivated"
    log_audit(
        actor=request.user,
        action="PERSONNEL_STATUS_CHANGED",
        object_type="PersonnelProfile",
        object_id=person.id,
        summary=f"Personnel {person.full_name} {state_label}",
        station=person.station,
        request=request,
    )
    messages.success(request, f"{person.full_name} {state_label}.")
    return redirect("personnel:roster_list")


@login_required
def duty_list(request):
    stations = get_accessible_stations(request.user)
    assignments = DutyAssignment.objects.filter(station__in=stations).select_related(
        "station", "personnel", "created_by"
    )
    return render(request, "personnel/duty_list.html", {"assignments": assignments[:100]})


@require_capability("manage_personnel")
def duty_create(request):
    selected_station = resolve_selected_station(request)
    initial = {"station": selected_station} if selected_station else {}
    form = DutyAssignmentForm(request.POST or None, initial=initial, user=request.user)
    if request.method == "POST" and form.is_valid():
        duty = form.save(commit=False)
        enforce_station_access(request.user, duty.station)
        enforce_station_access(request.user, duty.personnel.station)
        duty.created_by = request.user
        duty.save()
        log_audit(
            actor=request.user,
            action="DUTY_ASSIGNED",
            object_type="DutyAssignment",
            object_id=duty.id,
            summary=f"Assigned {duty.personnel.full_name} to {duty.shift_name} on {duty.shift_date}",
            station=duty.station,
            request=request,
        )
        messages.success(request, "Duty assignment recorded.")
        return redirect("personnel:duty_list")
    return render(request, "personnel/duty_form.html", {"form": form})
