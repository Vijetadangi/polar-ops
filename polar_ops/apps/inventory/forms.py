from decimal import Decimal

from django import forms

from apps.accounts.permissions import get_accessible_stations, user_has_capability
from apps.inventory.models import InventoryItem, InventoryTransaction, ReplenishmentRequest


class InventoryItemForm(forms.ModelForm):
    class Meta:
        model = InventoryItem
        fields = [
            "station",
            "item_code",
            "name",
            "description",
            "category",
            "unit",
            "balance",
            "minimum_threshold",
            "daily_consumption_rate",
            "expiry_date",
            "location",
        ]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "item_code": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., MAI-FUEL-ATF"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "category": forms.Select(attrs={"class": "form-control"}),
            "unit": forms.TextInput(attrs={"class": "form-control"}),
            "balance": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "minimum_threshold": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "daily_consumption_rate": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0"}),
            "expiry_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "location": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, user=None, is_edit: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["station"].queryset = get_accessible_stations(user)
        if is_edit:
            self.fields["balance"].disabled = True
            self.fields["balance"].help_text = "Use Stock Movement to change inventory balance."


class StockMovementForm(forms.Form):
    movement_type = forms.ChoiceField(
        choices=InventoryTransaction.MovementType.choices,
        widget=forms.Select(attrs={"class": "form-control"}),
    )
    adjustment_direction = forms.ChoiceField(
        choices=[("SUBTRACT", "Subtract (-)"), ("ADD", "Add (+)")],
        required=False,
        initial="SUBTRACT",
        widget=forms.Select(attrs={"class": "form-control"}),
        help_text="Used only for Authorized Adjustments.",
    )
    quantity = forms.DecimalField(
        min_value=Decimal("0.01"),
        max_digits=12,
        decimal_places=2,
        widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
    )
    reason = forms.CharField(
        max_length=255,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Reason / work order / dispatch note"}),
    )
    reference_code = forms.CharField(
        max_length=64,
        required=False,
        widget=forms.TextInput(attrs={"class": "form-control", "placeholder": "Optional voucher or task ref"}),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None and not user_has_capability(user, "adjust_inventory"):
            self.fields["movement_type"].choices = [
                (InventoryTransaction.MovementType.RECEIPT, "Receipt (+)"),
                (InventoryTransaction.MovementType.ISSUE, "Issue (-)"),
            ]


class ReplenishmentRequestForm(forms.ModelForm):
    class Meta:
        model = ReplenishmentRequest
        fields = ["station", "item", "quantity_requested", "urgency", "notes"]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "item": forms.Select(attrs={"class": "form-control"}),
            "quantity_requested": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
            "urgency": forms.Select(attrs={"class": "form-control"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            stations = get_accessible_stations(user)
            self.fields["station"].queryset = stations
            self.fields["item"].queryset = InventoryItem.objects.filter(station__in=stations)

    def clean(self):
        cleaned = super().clean()
        station = cleaned.get("station")
        item = cleaned.get("item")
        if station and item and item.station_id != station.id:
            self.add_error("item", "Selected item does not belong to the chosen station.")
        return cleaned
