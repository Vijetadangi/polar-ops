from django import forms

from apps.accounts.permissions import get_accessible_stations
from apps.personnel.models import DutyAssignment, PersonnelProfile


class PersonnelProfileForm(forms.ModelForm):
    class Meta:
        model = PersonnelProfile
        fields = [
            "station",
            "user",
            "expedition_code",
            "full_name",
            "role_title",
            "email",
            "contact_info",
            "duty_period_start",
            "duty_period_end",
            "shift_status",
            "availability",
            "is_active",
            "notes",
        ]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "user": forms.Select(attrs={"class": "form-control"}),
            "expedition_code": forms.TextInput(attrs={"class": "form-control"}),
            "full_name": forms.TextInput(attrs={"class": "form-control"}),
            "role_title": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "contact_info": forms.TextInput(attrs={"class": "form-control"}),
            "duty_period_start": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "duty_period_end": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "shift_status": forms.Select(attrs={"class": "form-control"}),
            "availability": forms.Select(attrs={"class": "form-control"}),
            "notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["station"].queryset = get_accessible_stations(user)


class DutyAssignmentForm(forms.ModelForm):
    class Meta:
        model = DutyAssignment
        fields = ["station", "personnel", "shift_name", "shift_date", "start_time", "end_time", "notes"]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "personnel": forms.Select(attrs={"class": "form-control"}),
            "shift_name": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., Powerhouse Watch A"}),
            "shift_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "start_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "end_time": forms.TimeInput(attrs={"class": "form-control", "type": "time"}),
            "notes": forms.TextInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            stations = get_accessible_stations(user)
            self.fields["station"].queryset = stations
            self.fields["personnel"].queryset = PersonnelProfile.objects.filter(
                station__in=stations, is_active=True
            )

    def clean(self):
        cleaned = super().clean()
        station = cleaned.get("station")
        person = cleaned.get("personnel")
        if station and person and person.station_id != station.id:
            self.add_error("personnel", "Selected personnel does not belong to the chosen station.")
        return cleaned
