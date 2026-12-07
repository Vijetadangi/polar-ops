from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.utils import timezone


class UserTimezoneMiddleware:
    """Activate authenticated user's configured local time zone (stored UTC -> local display)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        tz_name = "UTC"
        if hasattr(request, "user") and request.user.is_authenticated:
            tz_name = getattr(request.user, "timezone_name", "UTC") or "UTC"
        try:
            timezone.activate(ZoneInfo(tz_name))
        except ZoneInfoNotFoundError:
            timezone.activate(ZoneInfo("UTC"))

        response = self.get_response(request)
        timezone.deactivate()
        return response
