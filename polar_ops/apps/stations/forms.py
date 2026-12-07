from django import forms

from apps.accounts.permissions import get_accessible_stations
from apps.stations.models import CommunicationLog, Station


class StationForm(forms.ModelForm):
    class Meta:
        model = Station
        fields = [
            "name",
            "code",
            "region",
            "coordinates",
            "latitude",
            "longitude",
            "status",
            "comms_status",
            "power_status",
            "summary_notes",
            "is_active",
        ]
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-control"}),
            "code": forms.TextInput(attrs={"class": "form-control"}),
            "region": forms.TextInput(attrs={"class": "form-control"}),
            "coordinates": forms.TextInput(attrs={"class": "form-control"}),
            "latitude": forms.NumberInput(attrs={"class": "form-control", "step": "0.0001"}),
            "longitude": forms.NumberInput(attrs={"class": "form-control", "step": "0.0001"}),
            "status": forms.Select(attrs={"class": "form-control"}),
            "comms_status": forms.TextInput(attrs={"class": "form-control"}),
            "power_status": forms.TextInput(attrs={"class": "form-control"}),
            "summary_notes": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }


class StationStatusForm(forms.ModelForm):
    """Form for Station Managers updating local operational status without modifying global station identity."""

    class Meta:
        model = Station
        fields = ["status", "comms_status", "power_status", "summary_notes"]
        widgets = {
            "status": forms.Select(attrs={"class": "form-control"}),
            "comms_status": forms.TextInput(attrs={"class": "form-control"}),
            "power_status": forms.TextInput(attrs={"class": "form-control"}),
            "summary_notes": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }


class CommunicationLogForm(forms.ModelForm):
    class Meta:
        model = CommunicationLog
        fields = ["station", "channel", "direction", "correspondent", "signal_quality", "summary"]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "channel": forms.Select(attrs={"class": "form-control"}),
            "direction": forms.Select(attrs={"class": "form-control"}),
            "correspondent": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., NCPOR Goa Operations / Field Team Alpha"}),
            "signal_quality": forms.TextInput(attrs={"class": "form-control"}),
            "summary": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["station"].queryset = get_accessible_stations(user)
