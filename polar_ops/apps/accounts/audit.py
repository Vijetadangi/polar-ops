from django.http import HttpRequest

from apps.accounts.models import AuditEvent, Notification, User


def get_client_ip(request: HttpRequest | None) -> str | None:
    if request is None:
        return None
    xff = request.META.get("HTTP_X_FORWARDED_FOR")
    if xff:
        return xff.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def log_audit(
    *,
    actor: User | None,
    action: str,
    object_type: str,
    object_id: str | int = "",
    summary: str,
    station=None,
    metadata: dict | None = None,
    request: HttpRequest | None = None,
    actor_username: str = "",
) -> AuditEvent:
    """Create a persistent AuditEvent entry."""
    username = actor_username or (actor.username if actor else "system")
    return AuditEvent.objects.create(
        actor=actor if (actor and getattr(actor, "is_authenticated", False)) else None,
        actor_username=username,
        station=station,
        action=action,
        object_type=object_type,
        object_id=str(object_id) if object_id != "" else "",
        summary=summary[:255],
        metadata=metadata or {},
        ip_address=get_client_ip(request),
    )


def notify_users(
    *,
    recipients,
    title: str,
    message: str,
    level: str = Notification.Level.INFO,
    station=None,
    link_url: str = "",
) -> list[Notification]:
    """Create in-app notifications safely for a collection of users."""
    created = []
    seen_ids = set()
    for user in recipients:
        if not user or not user.is_active or user.id in seen_ids:
            continue
        seen_ids.add(user.id)
        created.append(
            Notification.objects.create(
                recipient=user,
                station=station,
                title=title[:160],
                message=message,
                level=level,
                link_url=link_url[:255],
                delivery_status=Notification.DeliveryStatus.SENT,
            )
        )
    return created
