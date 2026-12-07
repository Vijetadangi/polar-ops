from django.contrib import admin

from apps.documents.models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "station", "is_global", "category", "is_approved", "uploaded_by", "created_at")
    list_filter = ("category", "is_global", "is_approved", "station")
