from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError


def validate_safe_upload(uploaded_file):
    """Validate uploaded file extension and size against policy (Section 7.2)."""
    if not uploaded_file:
        return
    ext = Path(uploaded_file.name).suffix.lower()
    allowed = getattr(settings, "ALLOWED_UPLOAD_EXTENSIONS", {".pdf", ".csv", ".txt", ".png", ".jpg"})
    if ext not in allowed:
        raise ValidationError(
            f"Unsupported file type '{ext}'. Allowed types: {', '.join(sorted(allowed))}."
        )
    max_bytes = getattr(settings, "MAX_UPLOAD_SIZE_BYTES", 10 * 1024 * 1024)
    if uploaded_file.size > max_bytes:
        max_mb = max_bytes // (1024 * 1024)
        raise ValidationError(f"File exceeds maximum allowed size of {max_mb} MB.")
