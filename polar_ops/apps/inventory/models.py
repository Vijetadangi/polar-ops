from decimal import Decimal

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.urls import reverse

from apps.accounts.audit import log_audit, notify_users
from apps.accounts.models import Notification, User
from apps.accounts.permissions import user_has_capability
from apps.stations.models import Station


class InventoryItem(models.Model):
    """Station inventory item with balance and minimum threshold (FR-07)."""

    class Category(models.TextChoices):
        CONSUMABLE = "CONSUMABLE", "Consumable"
        SPARE_PART = "SPARE_PART", "Spare Part"
        FUEL = "FUEL", "Fuel & Lubricants"
        FOOD = "FOOD", "Food & Rations"
        MEDICAL = "MEDICAL", "Medical Supplies"
        EMERGENCY_SUPPLY = "EMERGENCY_SUPPLY", "Emergency Supply"
        LAB_SUPPLY = "LAB_SUPPLY", "Laboratory Supply"

    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="inventory_items",
    )
    item_code = models.CharField(max_length=40)
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    category = models.CharField(
        max_length=24,
        choices=Category.choices,
        default=Category.CONSUMABLE,
    )
    unit = models.CharField(max_length=30, default="Units")
    balance = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    minimum_threshold = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0.00")
    )
    daily_consumption_rate = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Estimated average daily consumption (e.g., fuel liters/day) for autonomy calculation.",
    )
    expiry_date = models.DateField(
        null=True,
        blank=True,
        help_text="Optional expiry date for food rations and medical supplies.",
    )
    location = models.CharField(max_length=120, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "inventory_item"
        ordering = ["station", "item_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["station", "item_code"],
                name="uniq_station_item_code",
            )
        ]

    @property
    def is_low_stock(self) -> bool:
        return self.balance <= self.minimum_threshold

    @property
    def days_remaining(self):
        if self.daily_consumption_rate and self.daily_consumption_rate > Decimal("0"):
            return round(float(self.balance / self.daily_consumption_rate), 1)
        return None

    @property
    def is_expiring_soon(self) -> bool:
        if not self.expiry_date:
            return False
        from datetime import timedelta
        from django.utils import timezone
        return self.expiry_date <= timezone.localdate() + timedelta(days=30)

    def __str__(self) -> str:
        return f"[{self.station.code}] {self.item_code} — {self.name} ({self.balance} {self.unit})"


class InventoryTransaction(models.Model):
    """Immutable stock movement log preserving actor, reason, and balance history."""

    class MovementType(models.TextChoices):
        RECEIPT = "RECEIPT", "Receipt (+)"
        ISSUE = "ISSUE", "Issue (-)"
        ADJUSTMENT = "ADJUSTMENT", "Authorized Adjustment"

    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="transactions",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inventory_transactions",
    )
    movement_type = models.CharField(max_length=16, choices=MovementType.choices)
    quantity = models.DecimalField(max_digits=12, decimal_places=2)
    balance_after = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.CharField(max_length=255)
    reference_code = models.CharField(max_length=64, blank=True)
    client_sync_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "inventory_transaction"
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.movement_type} {self.quantity} {self.item.unit} of {self.item.item_code}"


def record_stock_movement(
    *,
    item_id: int,
    actor: User,
    movement_type: str,
    quantity: Decimal,
    reason: str,
    reference_code: str = "",
    client_sync_id: str | None = None,
    adjustment_direction: str = "SUBTRACT",
    request=None,
) -> InventoryTransaction:
    """
    Transactionally apply a stock receipt, issue, or authorized adjustment (FR-07, TC-06, TC-07).
    Blocks negative balances for standard issues and prevents duplicate sync retries.
    """
    if quantity is None or quantity <= Decimal("0"):
        raise ValidationError("Quantity must be greater than zero.")
    if not reason or not reason.strip():
        raise ValidationError("A reason is required for every stock movement.")

    if movement_type == InventoryTransaction.MovementType.ADJUSTMENT:
        if not user_has_capability(actor, "adjust_inventory"):
            raise PermissionDenied("Only HQ Admin or Station Manager may perform stock adjustments.")

    with transaction.atomic():
        if client_sync_id:
            existing = InventoryTransaction.objects.filter(client_sync_id=client_sync_id).first()
            if existing:
                return existing

        locked_item = InventoryItem.objects.select_for_update().select_related("station").get(
            pk=item_id
        )

        if movement_type == InventoryTransaction.MovementType.RECEIPT:
            new_balance = locked_item.balance + quantity
        elif movement_type == InventoryTransaction.MovementType.ISSUE:
            new_balance = locked_item.balance - quantity
            if new_balance < Decimal("0"):
                raise ValidationError(
                    f"Insufficient stock for '{locked_item.name}': available {locked_item.balance} {locked_item.unit}, "
                    f"requested {quantity} {locked_item.unit}. Negative balance is blocked unless an authorized adjustment is used."
                )
        elif movement_type == InventoryTransaction.MovementType.ADJUSTMENT:
            if adjustment_direction == "ADD":
                new_balance = locked_item.balance + quantity
            else:
                new_balance = locked_item.balance - quantity
        else:
            raise ValidationError("Invalid stock movement type.")

        locked_item.balance = new_balance
        locked_item.save(update_fields=["balance", "updated_at"])

        txn = InventoryTransaction.objects.create(
            item=locked_item,
            actor=actor,
            movement_type=movement_type,
            quantity=quantity,
            balance_after=new_balance,
            reason=reason.strip(),
            reference_code=reference_code.strip(),
            client_sync_id=client_sync_id or None,
        )

        log_audit(
            actor=actor,
            action=f"INVENTORY_{movement_type}",
            object_type="InventoryItem",
            object_id=locked_item.id,
            summary=f"{movement_type} {quantity} {locked_item.unit} of {locked_item.item_code} -> balance {new_balance}",
            station=locked_item.station,
            metadata={"reason": reason.strip(), "balance_after": str(new_balance)},
            request=request,
        )

        if locked_item.is_low_stock:
            managers_and_logistics = User.objects.filter(
                is_active=True,
                station_scope=locked_item.station,
                role__in=[User.Role.STATION_MANAGER, User.Role.LOGISTICS],
            )
            hq_admins = User.objects.filter(is_active=True, role=User.Role.HQ_ADMIN)
            notify_users(
                recipients=list(managers_and_logistics) + list(hq_admins),
                title=f"Low Stock Alert: {locked_item.name}",
                message=(
                    f"{locked_item.item_code} at {locked_item.station.name} is at "
                    f"{new_balance} {locked_item.unit} (threshold: {locked_item.minimum_threshold})."
                ),
                level=Notification.Level.WARNING,
                station=locked_item.station,
                link_url=reverse("inventory:item_detail", args=[locked_item.pk]),
            )

        return txn


class ReplenishmentRequest(models.Model):
    """Replenishment / resupply request for station inventory."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending Review"
        APPROVED = "APPROVED", "Approved"
        ORDERED = "ORDERED", "Scheduled for Resupply"
        FULFILLED = "FULFILLED", "Fulfilled"
        REJECTED = "REJECTED", "Rejected"

    class Urgency(models.TextChoices):
        ROUTINE = "ROUTINE", "Routine Expedition Resupply"
        PRIORITY = "PRIORITY", "Priority"
        CRITICAL = "CRITICAL", "Critical"

    station = models.ForeignKey(
        Station,
        on_delete=models.PROTECT,
        related_name="replenishment_requests",
    )
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="replenishment_requests",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="replenishment_requests",
    )
    quantity_requested = models.DecimalField(max_digits=12, decimal_places=2)
    urgency = models.CharField(
        max_length=16, choices=Urgency.choices, default=Urgency.ROUTINE
    )
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING
    )
    notes = models.TextField(blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_replenishments",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"Req {self.item.item_code} x{self.quantity_requested} ({self.status})"
