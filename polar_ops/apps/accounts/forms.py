from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from apps.accounts.models import SystemSetting, User


class PolarLoginForm(AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(
            attrs={"class": "form-control", "placeholder": "Username", "autofocus": True}
        )
    )
    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={"class": "form-control", "placeholder": "Password"}
        )
    )

    error_messages = {
        "invalid_login": "Invalid credentials. Please verify your username and password.",
        "inactive": "Invalid credentials. Please contact an administrator.",
    }


class UserProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "designation", "phone", "timezone_name"]
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "designation": forms.TextInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "timezone_name": forms.Select(attrs={"class": "form-control"}),
        }


class AdminUserCreateForm(UserCreationForm):
    class Meta:
        model = User
        fields = [
            "username",
            "first_name",
            "last_name",
            "email",
            "role",
            "station_scope",
            "designation",
            "timezone_name",
            "is_active",
        ]
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "role": forms.Select(attrs={"class": "form-control"}),
            "station_scope": forms.Select(attrs={"class": "form-control"}),
            "designation": forms.TextInput(attrs={"class": "form-control"}),
            "timezone_name": forms.Select(attrs={"class": "form-control"}),
        }

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        station = cleaned.get("station_scope")
        if role not in (User.Role.HQ_ADMIN, User.Role.AUDITOR) and not station:
            self.add_error(
                "station_scope",
                "Station-level roles must be assigned to a specific station.",
            )
        return cleaned


class AdminUserUpdateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = [
            "first_name",
            "last_name",
            "email",
            "role",
            "station_scope",
            "designation",
            "phone",
            "timezone_name",
            "is_active",
        ]
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-control"}),
            "last_name": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "role": forms.Select(attrs={"class": "form-control"}),
            "station_scope": forms.Select(attrs={"class": "form-control"}),
            "designation": forms.TextInput(attrs={"class": "form-control"}),
            "phone": forms.TextInput(attrs={"class": "form-control"}),
            "timezone_name": forms.Select(attrs={"class": "form-control"}),
        }

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        station = cleaned.get("station_scope")
        if role not in (User.Role.HQ_ADMIN, User.Role.AUDITOR) and not station:
            self.add_error(
                "station_scope",
                "Station-level roles must be assigned to a specific station.",
            )
        return cleaned


class SystemSettingForm(forms.ModelForm):
    class Meta:
        model = SystemSetting
        fields = ["value", "description"]
        widgets = {
            "value": forms.TextInput(attrs={"class": "form-control"}),
            "description": forms.TextInput(attrs={"class": "form-control"}),
        }
