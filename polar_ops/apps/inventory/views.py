from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit
from apps.accounts.permissions import (
    enforce_station_access,
    get_accessible_stations,
    require_capability,
    resolve_selected_station,
)
from apps.inventory.forms import (
    InventoryItemForm,
    ReplenishmentRequestForm,
    StockMovementForm,
)
from apps.inventory.models import (
    InventoryItem,
    InventoryTransaction,
    ReplenishmentRequest,
    record_stock_movement,
)


@login_required
def item_list(request):
    stations = get_accessible_stations(request.user)
    selected_station = resolve_selected_station(request)
    qs = InventoryItem.objects.filter(station__in=stations).select_related("station")

    if not request.user.has_global_scope and selected_station:
        qs = qs.filter(station=selected_station)
    elif request.GET.get("station") and selected_station:
        qs = qs.filter(station=selected_station)

    low_only = request.GET.get("low_stock", "") == "1"
    category = request.GET.get("category", "").strip()
    if low_only:
        qs = qs.filter(balance__lte=F("minimum_threshold"))
    if category:
        qs = qs.filter(category=category)

    return render(
        request,
        "inventory/item_list.html",
        {
            "items": qs,
            "low_only": low_only,
            "selected_category": category,
            "category_choices": InventoryItem.Category.choices,
        },
    )


@login_required
def item_detail(request, pk: int):
    item = get_object_or_404(InventoryItem.objects.select_related("station"), pk=pk)
    enforce_station_access(request.user, item.station)
    transactions = item.transactions.select_related("actor")[:50]
    movement_form = StockMovementForm(user=request.user)
    return render(
        request,
        "inventory/item_detail.html",
        {
            "item": item,
            "transactions": transactions,
            "movement_form": movement_form,
        },
    )


@require_capability("manage_inventory")
def item_create(request):
    selected_station = resolve_selected_station(request)
    initial = {"station": selected_station} if selected_station else {}
    form = InventoryItemForm(request.POST or None, initial=initial, user=request.user)
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        enforce_station_access(request.user, item.station)
        item.save()
        log_audit(
            actor=request.user,
            action="INVENTORY_ITEM_CREATED",
            object_type="InventoryItem",
            object_id=item.id,
            summary=f"Created stock item {item.item_code} ({item.name})",
            station=item.station,
            request=request,
        )
        messages.success(request, f"Inventory item '{item.item_code}' created.")
        return redirect("inventory:item_detail", pk=item.pk)
    return render(request, "inventory/item_form.html", {"form": form, "mode": "Add"})


@require_capability("manage_inventory")
def item_edit(request, pk: int):
    item = get_object_or_404(InventoryItem, pk=pk)
    enforce_station_access(request.user, item.station)
    form = InventoryItemForm(request.POST or None, instance=item, user=request.user, is_edit=True)
    if request.method == "POST" and form.is_valid():
        updated = form.save(commit=False)
        enforce_station_access(request.user, updated.station)
        updated.save()
        log_audit(
            actor=request.user,
            action="INVENTORY_ITEM_UPDATED",
            object_type="InventoryItem",
            object_id=updated.id,
            summary=f"Updated metadata/threshold for {updated.item_code}",
            station=updated.station,
            request=request,
        )
        messages.success(request, f"Inventory item '{updated.item_code}' updated.")
        return redirect("inventory:item_detail", pk=updated.pk)
    return render(request, "inventory/item_form.html", {"form": form, "mode": "Edit", "item": item})


@require_capability("manage_inventory")
def record_movement_view(request, pk: int):
    item = get_object_or_404(InventoryItem.objects.select_related("station"), pk=pk)
    enforce_station_access(request.user, item.station)
    form = StockMovementForm(request.POST or None, user=request.user)

    if request.method == "POST" and form.is_valid():
        try:
            txn = record_stock_movement(
                item_id=item.id,
                actor=request.user,
                movement_type=form.cleaned_data["movement_type"],
                quantity=form.cleaned_data["quantity"],
                reason=form.cleaned_data["reason"],
                reference_code=form.cleaned_data.get("reference_code", ""),
                adjustment_direction=form.cleaned_data.get("adjustment_direction") or "SUBTRACT",
                request=request,
            )
            messages.success(
                request,
                f"Stock movement recorded. New balance: {txn.balance_after} {item.unit}.",
            )
            return redirect("inventory:item_detail", pk=item.pk)
        except (ValidationError, PermissionDenied) as exc:
            form.add_error(None, str(exc))

    transactions = item.transactions.select_related("actor")[:50]
    return render(
        request,
        "inventory/item_detail.html",
        {"item": item, "transactions": transactions, "movement_form": form},
    )


@login_required
def movement_list(request):
    stations = get_accessible_stations(request.user)
    txns = InventoryTransaction.objects.filter(item__station__in=stations).select_related(
        "item", "item__station", "actor"
    )
    return render(request, "inventory/movement_list.html", {"transactions": txns[:100]})


@login_required
def replenishment_list(request):
    stations = get_accessible_stations(request.user)
    reqs = ReplenishmentRequest.objects.filter(station__in=stations).select_related(
        "station", "item", "requested_by", "reviewed_by"
    )
    return render(
        request,
        "inventory/replenishment_list.html",
        {"requests_list": reqs[:100], "status_choices": ReplenishmentRequest.Status.choices},
    )


@require_capability("request_replenishment", "manage_inventory")
def replenishment_create(request):
    selected_station = resolve_selected_station(request)
    initial = {"station": selected_station} if selected_station else {}
    form = ReplenishmentRequestForm(request.POST or None, initial=initial, user=request.user)
    if request.method == "POST" and form.is_valid():
        req = form.save(commit=False)
        enforce_station_access(request.user, req.station)
        req.requested_by = request.user
        req.save()
        log_audit(
            actor=request.user,
            action="REPLENISHMENT_REQUESTED",
            object_type="ReplenishmentRequest",
            object_id=req.id,
            summary=f"Requested {req.quantity_requested} {req.item.unit} of {req.item.item_code}",
            station=req.station,
            request=request,
        )
        messages.success(request, "Replenishment request submitted.")
        return redirect("inventory:replenishment_list")
    return render(request, "inventory/replenishment_form.html", {"form": form})


@require_POST
@require_capability("manage_inventory")
def replenishment_update_status(request, pk: int):
    req = get_object_or_404(ReplenishmentRequest, pk=pk)
    enforce_station_access(request.user, req.station)
    new_status = request.POST.get("status", "").strip()
    valid_statuses = {c[0] for c in ReplenishmentRequest.Status.choices}
    if new_status in valid_statuses:
        req.status = new_status
        req.reviewed_by = request.user
        req.save(update_fields=["status", "reviewed_by", "updated_at"])
        log_audit(
            actor=request.user,
            action="REPLENISHMENT_STATUS_UPDATED",
            object_type="ReplenishmentRequest",
            object_id=req.id,
            summary=f"Replenishment #{req.id} status set to {new_status}",
            station=req.station,
            request=request,
        )
        messages.success(request, f"Replenishment request status updated to {req.get_status_display()}.")
    return redirect("inventory:replenishment_list")
