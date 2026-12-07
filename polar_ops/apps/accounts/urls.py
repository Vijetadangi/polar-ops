from django.urls import path

from apps.accounts import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("demo-switch/", views.demo_switch_view, name="demo_switch"),
    path("logout/", views.logout_view, name="logout"),
    path("profile/", views.profile_view, name="profile"),
    path("profile/tokens/create/", views.api_token_create, name="api_token_create"),
    path("profile/tokens/<int:pk>/revoke/", views.api_token_revoke, name="api_token_revoke"),
    path("notifications/", views.notification_list, name="notifications"),
    path("notifications/<int:pk>/read/", views.notification_mark_read, name="notification_read"),
    path("notifications/read-all/", views.notification_mark_all_read, name="notifications_read_all"),
    path("admin/users/", views.user_list, name="user_list"),
    path("admin/users/create/", views.user_create, name="user_create"),
    path("admin/users/<int:pk>/edit/", views.user_edit, name="user_edit"),
    path("admin/roles/", views.role_matrix, name="role_matrix"),
    path("admin/settings/", views.system_settings_view, name="system_settings"),
]
