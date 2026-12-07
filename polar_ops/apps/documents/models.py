from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.accounts.validators import validate_safe_upload
from apps.stations.models import Station


class Document(models.Model):
    """Approved station reports, checklists, maintenance logs, and SOPs (FR-11)."""

    class Category(models.TextChoices):
        REPORT = "REPORT", "Operational Report"
        CHECKLIST = "CHECKLIST", "Safety / Inspection Checklist"
        MAINTENANCE_LOG = "MAINTENANCE_LOG", "Maintenance Log"
        SOP = "SOP", "Station Standard Operating Procedure"
        ENVIRONMENTAL = "ENVIRONMENTAL", "Environmental Compliance Record"

    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="documents",
    )
    is_global = models.BooleanField(
        default=False,
        help_text="Global reference procedure accessible across all stations.",
    )
    title = models.CharField(max_length=160)
    category = models.CharField(
        max_length=24,
        choices=Category.choices,
        default=Category.SOP,
    )
    description = models.TextField(blank=True)
    file = models.FileField(
        upload_to="station_documents/%Y/%m/",
        validators=[validate_safe_upload],
    )
    file_size = models.PositiveIntegerField(default=0)
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="uploaded_documents",
    )
    is_approved = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "documents_document"
        ordering = ["-created_at"]

    def clean(self):
        if not self.is_global and not self.station_id:
            raise ValidationError(
                "Document must be associated with a station unless marked as global reference data."
            )

    @property
    def filename(self) -> str:
        return Path(self.file.name).name if self.file else ""

    def __str__(self) -> str:
        scope = "GLOBAL" if self.is_global else (self.station.code if self.station_id else "UNSCOPED")
        return f"[{scope}] {self.title}"
