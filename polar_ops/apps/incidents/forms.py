from django import forms
from django.db.models import Q

from apps.accounts.models import User
from apps.accounts.permissions import get_accessible_stations
from apps.incidents.models import Incident, IncidentUpdate


class IncidentCreateForm(forms.ModelForm):
    class Meta:
        model = Incident
        fields = ["station", "category", "severity", "location", "description", "attachment"]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "category": forms.Select(attrs={"class": "form-control"}),
            "severity": forms.Select(attrs={"class": "form-control"}),
            "location": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., Powerhouse Module B"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 4}),
            "attachment": forms.ClearableFileInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["station"].queryset = get_accessible_stations(user)


class IncidentUpdateForm(forms.ModelForm):
    assigned_owner = forms.ModelChoiceField(
        queryset=User.objects.none(),
        required=False,
        widget=forms.Select(attrs={"class": "form-control"}),
    )

    class Meta:
        model = IncidentUpdate
        fields = ["status_after", "note", "is_correction"]
        widgets = {
            "status_after": forms.Select(attrs={"class": "form-control"}),
            "note": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
        }

    def __init__(self, *args, incident=None, **kwargs):
        super().__init__(*args, **kwargs)
        if incident is not None:
            self.fields["status_after"].initial = incident.status
            self.fields["assigned_owner"].queryset = User.objects.filter(is_active=True).filter(
                Q(station_scope=incident.station) | Q(role=User.Role.HQ_ADMIN)
            )
            self.fields["assigned_owner"].initial = incident.assigned_owner_id
