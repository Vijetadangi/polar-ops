from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import HttpRequest

from apps.accounts.models import AuditEvent, User
from apps.stations.models import Station

# Role permission matrix (Server-side enforcement per FR-02 / Section 2.3)
ROLE_CAPABILITIES = {
    User.Role.HQ_ADMIN: {
        "manage_users",
        "manage_stations",
        "manage_settings",
        "manage_personnel",
        "manage_tasks",
        "update_tasks",
        "submit_requests",
        "manage_assets",
        "inspect_assets",
        "manage_inventory",
        "adjust_inventory",
        "request_replenishment",
        "submit_incidents",
        "manage_incidents",
        "submit_telemetry",
        "manage_documents",
        "view_documents",
        "view_reports",
        "export_reports",
        "view_audit",
    },
    User.Role.STATION_MANAGER: {
        "manage_stations_local",
        "manage_personnel",
        "manage_tasks",
        "update_tasks",
        "submit_requests",
        "manage_assets",
        "inspect_assets",
        "manage_inventory",
        "adjust_inventory",
        "request_replenishment",
        "submit_incidents",
        "manage_incidents",
        "submit_telemetry",
        "manage_documents",
        "view_documents",
        "view_reports",
        "export_reports",
        "view_audit",
    },
    User.Role.ENGINEER: {
        "update_tasks",
        "submit_requests",
        "inspect_assets",
        "submit_incidents",
        "submit_telemetry",
        "view_documents",
    },
    User.Role.RESEARCHER: {
        "submit_requests",
        "submit_incidents",
        "view_documents",
    },
    User.Role.LOGISTICS: {
        "manage_inventory",
        "request_replenishment",
        "submit_incidents",
        "view_documents",
        "view_reports",
        "export_reports",
    },
    User.Role.AUDITOR: {
        "view_documents",
        "view_reports",
        "export_reports",
        "view_audit",
    },
}


def user_has_capability(user: User, capability: str) -> bool:
    if not user or not user.is_authenticated or not user.is_active:
        return False
    if user.is_superuser:
        return True
    return capability in ROLE_CAPABILITIES.get(user.role, set())


def require_capability(*capabilities: str):
    """Decorator enforcing server-side role permissions on views."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request: HttpRequest, *args, **kwargs):
            if not any(user_has_capability(request.user, cap) for cap in capabilities):
                AuditEvent.objects.create(
                    actor=request.user,
                    actor_username=request.user.username,
                    station=request.user.station_scope,
                    action="ACCESS_DENIED",
                    object_type="View",
                    object_id=request.path[:64],
                    summary=f"Denied access to {request.path} (missing capability: {', '.join(capabilities)})",
                )
                raise PermissionDenied("You do not have permission to perform this action.")
            return view_func(request, *args, **kwargs)

        return _wrapped

    return decorator


def require_roles(*roles: str):
    """Decorator restricting view access to explicit roles."""

    def decorator(view_func):
        @login_required
        @wraps(view_func)
        def _wrapped(request: HttpRequest, *args, **kwargs):
            if request.user.is_superuser or request.user.role in roles:
                return view_func(request, *args, **kwargs)
            AuditEvent.objects.create(
                actor=request.user,
                actor_username=request.user.username,
                station=request.user.station_scope,
                action="ACCESS_DENIED",
                object_type="View",
                object_id=request.path[:64],
                summary=f"Denied role access to {request.path}",
            )
            raise PermissionDenied("Your role is not authorized for this page.")

        return _wrapped

    return decorator


def get_accessible_stations(user: User):
    """Return queryset of stations accessible to the authenticated user."""
    if not user or not user.is_authenticated:
        return Station.objects.none()
    if user.has_global_scope:
        return Station.objects.filter(is_active=True)
    if user.station_scope_id:
        return Station.objects.filter(id=user.station_scope_id, is_active=True)
    return Station.objects.none()


def resolve_selected_station(request: HttpRequest) -> Station | None:
    """Resolve active station from query param / session while enforcing station scope."""
    stations = get_accessible_stations(request.user)
    if not stations.exists():
        return None

    if not request.user.has_global_scope:
        return stations.first()

    requested_id = request.GET.get("station") or request.session.get("selected_station_id")
    if requested_id:
        try:
            station = stations.filter(id=int(requested_id)).first()
            if station:
                request.session["selected_station_id"] = station.id
                return station
        except (TypeError, ValueError):
            pass

    station = stations.first()
    if station:
        request.session["selected_station_id"] = station.id
    return station


def enforce_station_access(user: User, station: Station | None):
    """Raise PermissionDenied if user tries to access/edit a record outside their station scope."""
    if station is None:
        if not user.has_global_scope:
            raise PermissionDenied("Global access is required for unscoped records.")
        return
    if not user.can_access_station(station.id):
        AuditEvent.objects.create(
            actor=user,
            actor_username=user.username,
            station=user.station_scope,
            action="CROSS_STATION_DENIED",
            object_type="Station",
            object_id=str(station.id),
            summary=f"Blocked cross-station access attempt to {station.name}",
        )
        raise PermissionDenied("You are not authorized to access records for this station.")
