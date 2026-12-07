from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.audit import log_audit
from apps.accounts.context_processors import DEMO_USERNAMES
from apps.accounts.forms import (
    AdminUserCreateForm,
    AdminUserUpdateForm,
    PolarLoginForm,
    UserProfileForm,
)
from apps.accounts.models import ApiToken, Notification, SystemSetting, User
from apps.accounts.permissions import ROLE_CAPABILITIES, require_capability


def login_view(request):
    if request.user.is_authenticated:
        return redirect("stations:dashboard")

    form = PolarLoginForm(request, data=request.POST or None)
    if request.method == "POST":
        username_input = request.POST.get("username", "").strip()
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            log_audit(
                actor=user,
                action="LOGIN_SUCCESS",
                object_type="User",
                object_id=user.id,
                summary=f"User '{user.username}' signed in ({user.get_role_display()})",
                station=user.station_scope,
                request=request,
            )
            next_url = request.GET.get("next") or "stations:dashboard"
            return redirect(next_url)
        else:
            # Never log plaintext password; generic failure message only (FR-01, TC-02)
            log_audit(
                actor=None,
                actor_username=username_input[:150] or "anonymous",
                action="LOGIN_FAILED",
                object_type="User",
                summary=f"Failed login attempt for username '{username_input[:64]}'",
                request=request,
            )

    return render(request, "accounts/login.html", {"form": form})


@require_POST
def demo_switch_view(request):
    """DEBUG-only quick account switcher for academic demonstration of all roles."""
    if not settings.DEBUG:
        raise PermissionDenied("Demo role switching is disabled outside DEBUG mode.")

    username = request.POST.get("username", "").strip()
    if username not in DEMO_USERNAMES:
        messages.error(request, "Invalid demo account selected.")
        return redirect("accounts:login")

    target_user = User.objects.filter(username=username, is_active=True).first()
    if not target_user:
        messages.error(request, "Selected demo account is not seeded or inactive.")
        return redirect("accounts:login")

    request.session.pop("selected_station_id", None)
    login(request, target_user)
    log_audit(
        actor=target_user,
        action="DEMO_ROLE_SWITCH",
        object_type="User",
        object_id=target_user.id,
        summary=f"Demo quick-switched to '{target_user.username}' ({target_user.get_role_display()})",
        station=target_user.station_scope,
        request=request,
    )
    messages.info(
        request,
        f"Switched to demo account '{target_user.username}' ({target_user.get_role_display()}).",
    )
    return redirect("stations:dashboard")


@require_POST
@login_required
def logout_view(request):
    user = request.user
    log_audit(
        actor=user,
        action="LOGOUT",
        object_type="User",
        object_id=user.id,
        summary=f"User '{user.username}' signed out",
        station=user.station_scope,
        request=request,
    )
    logout(request)
    messages.info(request, "You have been signed out securely.")
    return redirect("accounts:login")


@login_required
def profile_view(request):
    form = UserProfileForm(request.POST or None, instance=request.user)
    if request.method == "POST" and form.is_valid():
        form.save()
        log_audit(
            actor=request.user,
            action="PROFILE_UPDATED",
            object_type="User",
            object_id=request.user.id,
            summary=f"Updated profile/timezone ({request.user.timezone_name})",
            station=request.user.station_scope,
            request=request,
        )
        messages.success(request, "Profile and display timezone updated.")
        return redirect("accounts:profile")
    new_token_raw = request.session.pop("newly_issued_api_token", None)
    tokens = ApiToken.objects.filter(user=request.user)
    return render(
        request,
        "accounts/profile.html",
        {"form": form, "api_tokens": tokens, "new_token_raw": new_token_raw},
    )


@require_POST
@login_required
def api_token_create(request):
    name = request.POST.get("token_name", "").strip() or "API Client Token"
    token, raw = ApiToken.issue_for_user(request.user, name)
    request.session["newly_issued_api_token"] = raw
    log_audit(
        actor=request.user,
        action="API_TOKEN_CREATED",
        object_type="ApiToken",
        object_id=token.id,
        summary=f"Issued personal API token '{token.name}' ({token.prefix}...)",
        station=request.user.station_scope,
        request=request,
    )
    messages.success(request, "Personal API token generated. Copy it now — it will not be shown again.")
    return redirect("accounts:profile")


@require_POST
@login_required
def api_token_revoke(request, pk: int):
    token = get_object_or_404(ApiToken, pk=pk, user=request.user)
    token.is_active = False
    token.save(update_fields=["is_active"])
    log_audit(
        actor=request.user,
        action="API_TOKEN_REVOKED",
        object_type="ApiToken",
        object_id=token.id,
        summary=f"Revoked personal API token '{token.name}'",
        station=request.user.station_scope,
        request=request,
    )
    messages.info(request, f"API token '{token.name}' revoked.")
    return redirect("accounts:profile")


@login_required
def notification_list(request):
    notifications = Notification.objects.filter(recipient=request.user).select_related("station")
    return render(
        request,
        "accounts/notifications.html",
        {"notifications": notifications[:100]},
    )


@require_POST
@login_required
def notification_mark_read(request, pk: int):
    notif = get_object_or_404(Notification, pk=pk, recipient=request.user)
    notif.is_read = True
    notif.save(update_fields=["is_read"])
    if notif.link_url:
        return redirect(notif.link_url)
    return redirect("accounts:notifications")


@require_POST
@login_required
def notification_mark_all_read(request):
    Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
    messages.success(request, "All notifications marked as read.")
    return redirect("accounts:notifications")


@require_capability("manage_users")
def user_list(request):
    users = User.objects.select_related("station_scope").order_by("username")
    role_filter = request.GET.get("role", "").strip()
    if role_filter:
        users = users.filter(role=role_filter)
    return render(
        request,
        "accounts/user_list.html",
        {
            "users": users,
            "role_choices": User.Role.choices,
            "role_filter": role_filter,
        },
    )


@require_capability("manage_users")
def user_create(request):
    form = AdminUserCreateForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        log_audit(
            actor=request.user,
            action="USER_CREATED",
            object_type="User",
            object_id=user.id,
            summary=f"Created user '{user.username}' with role {user.get_role_display()}",
            station=user.station_scope,
            request=request,
        )
        messages.success(request, f"User '{user.username}' created successfully.")
        return redirect("accounts:user_list")
    return render(request, "accounts/user_form.html", {"form": form, "mode": "Create"})


@require_capability("manage_users")
def user_edit(request, pk: int):
    target_user = get_object_or_404(User, pk=pk)
    form = AdminUserUpdateForm(request.POST or None, instance=target_user)
    if request.method == "POST" and form.is_valid():
        updated = form.save()
        log_audit(
            actor=request.user,
            action="USER_UPDATED",
            object_type="User",
            object_id=updated.id,
            summary=f"Updated user '{updated.username}' (role={updated.role}, active={updated.is_active})",
            station=updated.station_scope,
            request=request,
        )
        messages.success(request, f"User '{updated.username}' updated.")
        return redirect("accounts:user_list")
    return render(
        request,
        "accounts/user_form.html",
        {"form": form, "mode": "Edit", "target_user": target_user},
    )


@require_capability("manage_users")
def role_matrix(request):
    matrix = []
    all_caps = sorted({cap for caps in ROLE_CAPABILITIES.values() for cap in caps})
    for role_val, role_label in User.Role.choices:
        matrix.append(
            {
                "code": role_val,
                "label": role_label,
                "capabilities": sorted(ROLE_CAPABILITIES.get(role_val, set())),
                "user_count": User.objects.filter(role=role_val, is_active=True).count(),
            }
        )
    return render(
        request,
        "accounts/role_matrix.html",
        {"matrix": matrix, "all_caps": all_caps},
    )


@require_capability("manage_settings")
def system_settings_view(request):
    defaults = [
        (
            "WEATHER_API_SIMULATED_OUTAGE",
            "false",
            "Simulate external weather API outage for reliability testing (TC-13).",
        ),
        (
            "TELEMETRY_STALE_HOURS",
            "6",
            "Hours after observation timestamp when telemetry is marked STALE.",
        ),
        (
            "OFFLINE_SYNC_MAX_RETRIES",
            "5",
            "Maximum retry attempts for staged offline synchronization records.",
        ),
    ]
    for key, val, desc in defaults:
        SystemSetting.objects.get_or_create(
            key=key, defaults={"value": val, "description": desc}
        )

    if request.method == "POST":
        key = request.POST.get("key", "").strip()
        value = request.POST.get("value", "").strip()
        setting = get_object_or_404(SystemSetting, key=key)
        setting.value = value
        setting.save(update_fields=["value", "updated_at"])
        log_audit(
            actor=request.user,
            action="SETTING_UPDATED",
            object_type="SystemSetting",
            object_id=setting.key,
            summary=f"Updated setting {setting.key}={setting.value}",
            request=request,
        )
        messages.success(request, f"Setting '{setting.key}' updated to '{setting.value}'.")
        return redirect("accounts:system_settings")

    settings_qs = SystemSetting.objects.all()
    return render(request, "accounts/system_settings.html", {"settings_list": settings_qs})
