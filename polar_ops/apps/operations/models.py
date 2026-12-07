from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from apps.accounts.validators import validate_safe_upload
from apps.assets.models import Asset
from apps.stations.models import Station


class Task(models.Model):
    """Operational task, maintenance work order, or research support request (FR-05)."""

    class TaskType(models.TextChoices):
        OPERATIONAL = "OPERATIONAL", "Operational Task"
        MAINTENANCE = "MAINTENANCE", "Asset Maintenance"
        RESEARCH_REQUEST = "RESEARCH_REQUEST", "Research Support Request"
        LOGISTICS = "LOGISTICS", "Logistics Task"

    class Priority(models.TextChoices):
        LOW = "LOW", "Low"
        NORMAL = "NORMAL", "Normal"
        HIGH = "HIGH", "High"
        CRITICAL = "CRITICAL", "Critical"

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        IN_PROGRESS = "IN_PROGRESS", "In Progress"
        BLOCKED = "BLOCKED", "Blocked"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    class SyncStatus(models.TextChoices):
        SYNCHRONIZED = "SYNCHRONIZED", "Synchronized"
        PENDING = "PENDING", "Pending Sync"
        FAILED = "FAILED", "Sync Failed"

    ALLOWED_TRANSITIONS = {
        Status.OPEN: {Status.OPEN, Status.IN_PROGRESS, Status.BLOCKED, Status.COMPLETED, Status.CANCELLED},
        Status.IN_PROGRESS: {Status.IN_PROGRESS, Status.OPEN, Status.BLOCKED, Status.COMPLETED, Status.CANCELLED},
        Status.BLOCKED: {Status.BLOCKED, Status.OPEN, Status.IN_PROGRESS, Status.CANCELLED},
        Status.COMPLETED: {Status.COMPLETED, Status.OPEN},
        Status.CANCELLED: {Status.CANCELLED, Status.OPEN},
    }

    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="tasks",
    )
    title = models.CharField(max_length=160)
    description = models.TextField(blank=True)
    task_type = models.CharField(
        max_length=24,
        choices=TaskType.choices,
        default=TaskType.OPERATIONAL,
    )
    priority = models.CharField(
        max_length=16,
        choices=Priority.choices,
        default=Priority.NORMAL,
    )
    status = models.CharField(
        max_length=24,
        choices=Status.choices,
        default=Status.OPEN,
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_tasks",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="created_tasks",
    )
    asset = models.ForeignKey(
        Asset,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="tasks",
    )
    due_date = models.DateField(null=True, blank=True)
    completion_notes = models.TextField(blank=True)
    evidence_file = models.FileField(
        upload_to="task_evidence/%Y/%m/",
        null=True,
        blank=True,
        validators=[validate_safe_upload],
    )
    client_sync_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    sync_status = models.CharField(
        max_length=16,
        choices=SyncStatus.choices,
        default=SyncStatus.SYNCHRONIZED,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "operations_task"
        ordering = ["status", "due_date", "-created_at"]

    @property
    def is_overdue(self) -> bool:
        if self.status in (self.Status.COMPLETED, self.Status.CANCELLED):
            return False
        if not self.due_date:
            return False
        return self.due_date < timezone.localdate()

    def validate_transition(self, new_status: str):
        allowed = self.ALLOWED_TRANSITIONS.get(self.status, set())
        if new_status not in allowed:
            raise ValidationError(
                f"Invalid status transition from '{self.get_status_display()}' to '{new_status}'."
            )

    def __str__(self) -> str:
        return f"[{self.station.code}] {self.title}"


class ShiftLog(models.Model):
    """Operational shift handover log."""

    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="shift_logs",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="shift_logs",
    )
    shift_label = models.CharField(max_length=80)
    summary = models.TextField()
    handover_notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.station.code} - {self.shift_label} ({self.created_at:%Y-%m-%d})"
