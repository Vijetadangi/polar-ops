from django import forms

from apps.accounts.permissions import get_accessible_stations
from apps.telemetry.models import TelemetryReading


class TelemetryReadingForm(forms.ModelForm):
    class Meta:
        model = TelemetryReading
        fields = [
            "station",
            "metric",
            "value",
            "unit",
            "source",
            "data_quality",
            "observed_at",
            "notes",
        ]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "metric": forms.Select(attrs={"class": "form-control"}),
            "value": forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}),
            "unit": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., °C, km/h, hPa"}),
            "source": forms.Select(attrs={"class": "form-control"}),
            "data_quality": forms.Select(attrs={"class": "form-control"}),
            "observed_at": forms.DateTimeInput(
                attrs={"class": "form-control", "type": "datetime-local"}
            ),
            "notes": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["station"].queryset = get_accessible_stations(user)
        # Restrict manual form sources to Manual or Sample
        self.fields["source"].choices = [
            (TelemetryReading.Source.MANUAL, "Manual Station Entry"),
            (TelemetryReading.Source.SAMPLE, "Sample / Fictional Demo Data"),
        ]
