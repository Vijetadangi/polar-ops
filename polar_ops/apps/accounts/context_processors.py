from django.conf import settings

from apps.accounts.models import Notification, User
from apps.accounts.permissions import ROLE_CAPABILITIES, get_accessible_stations, resolve_selected_station

DEMO_USERNAMES = [
    "hq_admin",
    "maitri_manager",
    "bharati_manager",
    "maitri_engineer",
    "maitri_researcher",
    "maitri_logistics",
    "auditor",
]


def polar_ops_context(request):
    """Inject global navigation, capabilities, station switcher, and unread notifications."""
    demo_users = []
    if settings.DEBUG:
        demo_users = list(
            User.objects.filter(username__in=DEMO_USERNAMES, is_active=True)
            .select_related("station_scope")
            .order_by("id")
        )

    if not hasattr(request, "user") or not request.user.is_authenticated:
        return {
            "user_caps": set(),
            "unread_notifications_count": 0,
            "accessible_stations": [],
            "active_station": None,
            "debug_demo_users": demo_users,
        }

    if request.user.is_superuser:
        caps = ROLE_CAPABILITIES["HQ_ADMIN"]
    else:
        caps = ROLE_CAPABILITIES.get(request.user.role, set())

    unread_count = Notification.objects.filter(
        recipient=request.user, is_read=False
    ).count()
    stations = list(get_accessible_stations(request.user))
    active_station = resolve_selected_station(request)

    return {
        "user_caps": caps,
        "unread_notifications_count": unread_count,
        "accessible_stations": stations,
        "active_station": active_station,
        "active_timezone": getattr(request.user, "timezone_name", "UTC"),
        "debug_demo_users": demo_users,
    }
