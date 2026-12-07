from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from apps.accounts.audit import log_audit, notify_users
from apps.accounts.models import Notification, User
from apps.accounts.permissions import (
    enforce_station_access,
    get_accessible_stations,
    require_capability,
    resolve_selected_station,
)
from apps.incidents.forms import IncidentCreateForm, IncidentUpdateForm
from apps.incidents.models import Incident, IncidentUpdate


@login_required
def incident_list(request):
    stations = get_accessible_stations(request.user)
    selected_station = resolve_selected_station(request)
    qs = Incident.objects.filter(station__in=stations).select_related(
        "station", "reported_by", "assigned_owner"
    )

    if not request.user.has_global_scope and selected_station:
        qs = qs.filter(station=selected_station)
    elif request.GET.get("station") and selected_station:
        qs = qs.filter(station=selected_station)

    severity = request.GET.get("severity", "").strip()
    status = request.GET.get("status", "").strip()
    if severity:
        qs = qs.filter(severity=severity)
    if status:
        qs = qs.filter(status=status)

    active_high_alerts = Incident.objects.filter(
        station__in=stations,
        severity__in=[Incident.Severity.HIGH, Incident.Severity.CRITICAL],
    ).exclude(status__in=[Incident.Status.RESOLVED, Incident.Status.CLOSED])

    return render(
        request,
        "incidents/incident_list.html",
        {
            "incidents": qs,
            "active_high_alerts": active_high_alerts,
            "severity_choices": Incident.Severity.choices,
            "status_choices": Incident.Status.choices,
            "selected_severity": severity,
            "selected_status": status,
        },
    )


@require_capability("submit_incidents")
def incident_create(request):
    selected_station = resolve_selected_station(request)
    initial = {"station": selected_station} if selected_station else {}
    form = IncidentCreateForm(
        request.POST or None,
        request.FILES or None,
        initial=initial,
        user=request.user,
    )
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            incident = form.save(commit=False)
            enforce_station_access(request.user, incident.station)
            incident.reported_by = request.user

            # Apply escalation rules (FR-08 / FR-09 / TC-08)
            if incident.severity == Incident.Severity.CRITICAL:
                incident.escalation_level = Incident.EscalationLevel.HQ_ESCALATED
                incident.status = Incident.Status.ESCALATED
            elif incident.severity == Incident.Severity.HIGH:
                incident.escalation_level = Incident.EscalationLevel.STATION_LEAD
                incident.status = Incident.Status.ESCALATED

            incident.save()

            IncidentUpdate.objects.create(
                incident=incident,
                author=request.user,
                status_after=incident.status,
                note="Initial incident report submitted.",
            )

        log_audit(
            actor=request.user,
            action="INCIDENT_REPORTED",
            object_type="Incident",
            object_id=incident.tracking_id,
            summary=f"Reported {incident.severity} incident {incident.tracking_id} at {incident.station.name}",
            station=incident.station,
            request=request,
        )

        if incident.severity in (Incident.Severity.HIGH, Incident.Severity.CRITICAL):
            station_leads = User.objects.filter(
                is_active=True,
                station_scope=incident.station,
                role=User.Role.STATION_MANAGER,
            )
            hq_admins = User.objects.filter(is_active=True, role=User.Role.HQ_ADMIN)
            notify_users(
                recipients=list(station_leads) + list(hq_admins),
                title=f"[{incident.severity}] Incident {incident.tracking_id} — {incident.station.name}",
                message=(
                    f"{incident.description[:180]}. Note: Digital alerts do not replace official NCPOR emergency procedures."
                ),
                level=Notification.Level.CRITICAL,
                station=incident.station,
                link_url=reverse("incidents:incident_detail", args=[incident.pk]),
            )
            from apps.stations.consumers import broadcast_station_event
            broadcast_station_event(
                incident.station.code,
                "INCIDENT_ALERT",
                f"[{incident.severity}] {incident.tracking_id}",
                incident.description[:140],
                level="CRITICAL",
            )

        messages.success(
            request,
            f"Incident {incident.tracking_id} recorded. Emergency situations must still follow official station protocols.",
        )
        return redirect("incidents:incident_detail", pk=incident.pk)

    return render(request, "incidents/incident_form.html", {"form": form})


@login_required
def incident_detail(request, pk: int):
    incident = get_object_or_404(
        Incident.objects.select_related("station", "reported_by", "assigned_owner"),
        pk=pk,
    )
    enforce_station_access(request.user, incident.station)
    updates = incident.updates.select_related("author")
    update_form = IncidentUpdateForm(incident=incident)
    return render(
        request,
        "incidents/incident_detail.html",
        {
            "incident": incident,
            "updates": updates,
            "update_form": update_form,
        },
    )


@require_capability("manage_incidents")
def incident_append_update(request, pk: int):
    incident = get_object_or_404(Incident, pk=pk)
    enforce_station_access(request.user, incident.station)
    form = IncidentUpdateForm(request.POST or None, incident=incident)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            upd = form.save(commit=False)
            upd.incident = incident
            upd.author = request.user
            upd.save()

            incident.status = upd.status_after
            owner = form.cleaned_data.get("assigned_owner")
            if owner:
                incident.assigned_owner = owner
            if incident.status in (Incident.Status.RESOLVED, Incident.Status.CLOSED):
                if not incident.resolved_at:
                    incident.resolved_at = timezone.now()
            incident.save(update_fields=["status", "assigned_owner", "resolved_at", "updated_at"])

        log_audit(
            actor=request.user,
            action="INCIDENT_UPDATED",
            object_type="Incident",
            object_id=incident.tracking_id,
            summary=f"Appended update to {incident.tracking_id} (status={incident.status})",
            station=incident.station,
            request=request,
        )
        messages.success(request, f"Update appended to {incident.tracking_id}.")
        return redirect("incidents:incident_detail", pk=incident.pk)

    updates = incident.updates.select_related("author")
    return render(
        request,
        "incidents/incident_detail.html",
        {"incident": incident, "updates": updates, "update_form": form},
    )


@login_required
def alert_history(request):
    stations = get_accessible_stations(request.user)
    escalated_incidents = Incident.objects.filter(
        station__in=stations,
        severity__in=[Incident.Severity.HIGH, Incident.Severity.CRITICAL],
    ).select_related("station", "reported_by")
    critical_notifications = Notification.objects.filter(
        level__in=[Notification.Level.CRITICAL, Notification.Level.WARNING]
    ).filter(station__in=stations).select_related("recipient", "station")[:50]
    return render(
        request,
        "incidents/alert_history.html",
        {
            "escalated_incidents": escalated_incidents,
            "critical_notifications": critical_notifications,
        },
    )
