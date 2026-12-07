from django.urls import path

from apps.incidents import views

app_name = "incidents"

urlpatterns = [
    path("", views.incident_list, name="incident_list"),
    path("create/", views.incident_create, name="incident_create"),
    path("alerts/", views.alert_history, name="alert_history"),
    path("<int:pk>/", views.incident_detail, name="incident_detail"),
    path("<int:pk>/update/", views.incident_append_update, name="incident_update"),
]
