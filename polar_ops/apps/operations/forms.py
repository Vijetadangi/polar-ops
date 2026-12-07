from django import forms
from django.db.models import Q

from apps.accounts.models import User
from apps.accounts.permissions import get_accessible_stations
from apps.assets.models import Asset
from apps.operations.models import ShiftLog, Task


class TaskForm(forms.ModelForm):
    class Meta:
        model = Task
        fields = [
            "station",
            "title",
            "description",
            "task_type",
            "priority",
            "assigned_to",
            "asset",
            "due_date",
        ]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "title": forms.TextInput(attrs={"class": "form-control", "placeholder": "Short imperative task title"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "task_type": forms.Select(attrs={"class": "form-control"}),
            "priority": forms.Select(attrs={"class": "form-control"}),
            "assigned_to": forms.Select(attrs={"class": "form-control"}),
            "asset": forms.Select(attrs={"class": "form-control"}),
            "due_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
        }

    def __init__(self, *args, user=None, is_request_only: bool = False, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            stations = get_accessible_stations(user)
            self.fields["station"].queryset = stations
            self.fields["asset"].queryset = Asset.objects.filter(station__in=stations)
            self.fields["assigned_to"].queryset = User.objects.filter(is_active=True).filter(
                Q(station_scope__in=stations) | Q(role=User.Role.HQ_ADMIN)
            )
        if is_request_only:
            self.fields["task_type"].initial = Task.TaskType.RESEARCH_REQUEST
            self.fields["task_type"].choices = [
                (Task.TaskType.RESEARCH_REQUEST, "Research Support Request")
            ]
            self.fields.pop("assigned_to", None)


class TaskUpdateForm(forms.ModelForm):
    """Form for updating task status, completion notes, and optional evidence attachment."""

    class Meta:
        model = Task
        fields = ["status", "priority", "assigned_to", "due_date", "completion_notes", "evidence_file"]
        widgets = {
            "status": forms.Select(attrs={"class": "form-control"}),
            "priority": forms.Select(attrs={"class": "form-control"}),
            "assigned_to": forms.Select(attrs={"class": "form-control"}),
            "due_date": forms.DateInput(attrs={"class": "form-control", "type": "date"}),
            "completion_notes": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "evidence_file": forms.ClearableFileInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, can_reassign: bool = True, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.station_id:
            self.fields["assigned_to"].queryset = User.objects.filter(is_active=True).filter(
                Q(station_scope=self.instance.station) | Q(role=User.Role.HQ_ADMIN)
            )
        if not can_reassign:
            self.fields.pop("assigned_to", None)
            self.fields.pop("due_date", None)
            self.fields.pop("priority", None)

    def clean_status(self):
        new_status = self.cleaned_data["status"]
        if self.instance and self.instance.pk:
            self.instance.validate_transition(new_status)
        return new_status


class ShiftLogForm(forms.ModelForm):
    class Meta:
        model = ShiftLog
        fields = ["station", "shift_label", "summary", "handover_notes"]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "shift_label": forms.TextInput(attrs={"class": "form-control", "placeholder": "e.g., Night Watch 22:00-06:00"}),
            "summary": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "handover_notes": forms.Textarea(attrs={"class": "form-control", "rows": 2}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["station"].queryset = get_accessible_stations(user)
