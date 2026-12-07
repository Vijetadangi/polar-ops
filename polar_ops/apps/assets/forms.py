from django import forms

from apps.accounts.permissions import get_accessible_stations
from apps.assets.models import Asset, AssetInspection


class AssetForm(forms.ModelForm):
    class Meta:
        model = Asset
        fields = [
            "station",
            "asset_tag",
            "name",
            "category",
            "condition",
            "location",
            "serial_number",
            "next_inspection_due",
            "notes",
        ]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "asset_tag": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., MAI-GEN-01"}),
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "category": forms.Select(attrs={"class": "form-control"}),
            "condition": forms.Select(attrs={"class": "form-control"}),
            "location": forms.TextInput(attrs={"class": "form-control"}),
            "serial_number": forms.TextInput(attrs={"class": "form-control"}),
            "next_inspection_due": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["station"].queryset = get_accessible_stations(user)


class AssetInspectionForm(forms.ModelForm):
    class Meta:
        model = AssetInspection
        fields = ["inspected_at", "condition_observed", "findings", "action_taken", "next_due_date"]
        widgets = {
            "inspected_at": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"}
            ),
            "condition_observed": forms.Select(attrs={"class": "form-control"}),
            "findings": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "action_taken": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
            "next_due_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }
