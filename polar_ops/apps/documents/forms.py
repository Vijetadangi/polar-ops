from django import forms

from apps.accounts.permissions import get_accessible_stations
from apps.documents.models import Document


class DocumentForm(forms.ModelForm):
    class Meta:
        model = Document
        fields = ["station", "is_global", "title", "category", "description", "file", "is_approved"]
        widgets = {
            "station": forms.Select(attrs={"class": "form-control"}),
            "title": forms.TextInput(attrs={"class": "form-control"}),
            "category": forms.Select(attrs={"class": "form-control"}),
            "description": forms.Textarea(attrs={"class": "form-control", "rows": 3}),
            "file": forms.ClearableFileInput(attrs={"class": "form-control"}),
        }

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        if user is not None:
            self.fields["station"].queryset = get_accessible_stations(user)
            if not user.has_global_scope:
                self.fields["is_global"].disabled = True
                self.fields["is_global"].help_text = "Only HQ Admin may publish global documents."
