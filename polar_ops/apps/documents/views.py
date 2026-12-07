from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.audit import log_audit
from apps.accounts.permissions import (
    enforce_station_access,
    get_accessible_stations,
    require_capability,
    resolve_selected_station,
)
from apps.documents.forms import DocumentForm
from apps.documents.models import Document


@login_required
@require_capability("view_documents")
def document_list(request):
    stations = get_accessible_stations(request.user)
    qs = Document.objects.filter(
        Q(station__in=stations) | Q(is_global=True)
    ).select_related("station", "uploaded_by")

    if not request.user.has_global_scope:
        qs = qs.filter(is_approved=True)

    category = request.GET.get("category", "").strip()
    if category:
        qs = qs.filter(category=category)

    return render(
        request,
        "documents/document_list.html",
        {
            "documents": qs,
            "category_choices": Document.Category.choices,
            "selected_category": category,
        },
    )


@require_capability("manage_documents")
def document_upload(request):
    selected_station = resolve_selected_station(request)
    initial = {"station": selected_station} if selected_station else {}
    form = DocumentForm(
        request.POST or None,
        request.FILES or None,
        initial=initial,
        user=request.user,
    )
    if request.method == "POST" and form.is_valid():
        doc = form.save(commit=False)
        if doc.is_global and not request.user.has_global_scope:
            doc.is_global = False
        if not doc.is_global:
            enforce_station_access(request.user, doc.station)
        doc.uploaded_by = request.user
        if doc.file:
            doc.file_size = doc.file.size
        doc.save()
        log_audit(
            actor=request.user,
            action="DOCUMENT_UPLOADED",
            object_type="Document",
            object_id=doc.id,
            summary=f"Uploaded document '{doc.title}' ({doc.category})",
            station=doc.station,
            request=request,
        )
        messages.success(request, f"Document '{doc.title}' uploaded.")
        return redirect("documents:document_list")
    return render(request, "documents/document_form.html", {"form": form})


@login_required
@require_capability("view_documents")
def document_download(request, pk: int):
    doc = get_object_or_404(Document.objects.select_related("station"), pk=pk)
    if not doc.is_global:
        enforce_station_access(request.user, doc.station)
    if not doc.is_approved and not request.user.has_global_scope:
        raise Http404("Document not available.")
    if not doc.file:
        raise Http404("Attached file missing.")

    log_audit(
        actor=request.user,
        action="DOCUMENT_DOWNLOADED",
        object_type="Document",
        object_id=doc.id,
        summary=f"Downloaded document '{doc.title}'",
        station=doc.station,
        request=request,
    )
    return FileResponse(doc.file.open("rb"), as_attachment=True, filename=doc.filename)
