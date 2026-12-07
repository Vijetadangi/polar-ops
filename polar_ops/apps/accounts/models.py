import hashlib
import secrets

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user with Polar Ops RBAC role, station scope, and timezone."""

    class Role(models.TextChoices):
        HQ_ADMIN = "HQ_ADMIN", "HQ Administrator"
        STATION_MANAGER = "STATION_MANAGER", "Station Manager"
        ENGINEER = "ENGINEER", "Engineer / Technician"
        RESEARCHER = "RESEARCHER", "Researcher"
        LOGISTICS = "LOGISTICS", "Logistics Officer"
        AUDITOR = "AUDITOR", "Auditor / Viewer"

    TIMEZONE_CHOICES = [
        ("UTC", "UTC (Coordinated Universal Time)"),
        ("Asia/Kolkata", "IST (Asia/Kolkata, +05:30)"),
        ("Antarctica/Mawson", "Mawson / Bharati Time (Antarctica/Mawson, +05:00)"),
        ("Antarctica/Troll", "Troll / Maitri Time (Antarctica/Troll, +00:00/+02:00)"),
        ("Antarctica/Syowa", "Syowa Time (Antarctica/Syowa, +03:00)"),
    ]

    role = models.CharField(
        max_length=24,
        choices=Role.choices,
        default=Role.RESEARCHER,
    )
    station_scope = models.ForeignKey(
        "stations.Station",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="scoped_users",
        help_text="Assigned station scope. Leave blank only for HQ Admin or global Auditor.",
    )
    timezone_name = models.CharField(
        max_length=64,
        choices=TIMEZONE_CHOICES,
        default="UTC",
    )
    designation = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=40, blank=True)

    @property
    def has_global_scope(self) -> bool:
        return self.is_superuser or self.role == self.Role.HQ_ADMIN or (
            self.role == self.Role.AUDITOR and self.station_scope_id is None
        )

    @property
    def is_read_only(self) -> bool:
        return self.role == self.Role.AUDITOR and not self.is_superuser

    def can_access_station(self, station_id: int | None) -> bool:
        if self.has_global_scope:
            return True
        if station_id is None:
            return False
        return self.station_scope_id == int(station_id)

    def __str__(self) -> str:
        full = self.get_full_name().strip() or self.username
        return f"{full} ({self.get_role_display()})"


class AuditEvent(models.Model):
    """Immutable audit trail for key actions across POLAR OPS (FR-13)."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    actor_username = models.CharField(max_length=150, blank=True)
    station = models.ForeignKey(
        "stations.Station",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    action = models.CharField(max_length=80)
    object_type = models.CharField(max_length=80)
    object_id = models.CharField(max_length=64, blank=True)
    summary = models.CharField(max_length=255)
    metadata = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = "audit_event"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"[{self.created_at:%Y-%m-%d %H:%M}] {self.actor_username or 'system'} {self.action} {self.object_type}"


class Notification(models.Model):
    """In-app notifications for assigned tasks, overdue work, stock alerts, and critical incidents (FR-09)."""

    class Level(models.TextChoices):
        INFO = "INFO", "Info"
        WARNING = "WARNING", "Warning"
        CRITICAL = "CRITICAL", "Critical"

    class DeliveryStatus(models.TextChoices):
        SENT = "SENT", "Delivered (In-App)"
        FAILED = "FAILED", "Delivery Failed"

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    station = models.ForeignKey(
        "stations.Station",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="notifications",
    )
    title = models.CharField(max_length=160)
    message = models.TextField()
    level = models.CharField(max_length=16, choices=Level.choices, default=Level.INFO)
    link_url = models.CharField(max_length=255, blank=True)
    delivery_status = models.CharField(
        max_length=16,
        choices=DeliveryStatus.choices,
        default=DeliveryStatus.SENT,
    )
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} -> {self.recipient.username}"


class SystemSetting(models.Model):
    """Configurable system settings managed by HQ Administrator."""

    key = models.CharField(max_length=64, unique=True)
    value = models.CharField(max_length=255)
    description = models.CharField(max_length=255, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["key"]

    @classmethod
    def get_bool(cls, key: str, default: bool = False) -> bool:
        setting = cls.objects.filter(key=key).first()
        if not setting:
            return default
        return setting.value.strip().lower() in ("1", "true", "yes", "on")

    def __str__(self) -> str:
        return f"{self.key}={self.value}"


class ApiToken(models.Model):
    """Hashed personal Bearer API token for external REST API integrations."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="api_tokens",
    )
    name = models.CharField(max_length=80)
    prefix = models.CharField(max_length=12, db_index=True)
    token_hash = models.CharField(max_length=64, unique=True)
    is_active = models.BooleanField(default=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @classmethod
    def hash_raw_token(cls, raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    @classmethod
    def issue_for_user(cls, user: User, name: str) -> tuple["ApiToken", str]:
        raw = f"pops_{secrets.token_urlsafe(24)}"
        token = cls.objects.create(
            user=user,
            name=name.strip() or "CLI / Integration Token",
            prefix=raw[:12],
            token_hash=cls.hash_raw_token(raw),
        )
        return token, raw

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix}...)"
