from django.urls import path

from apps.personnel import views

app_name = "personnel"

urlpatterns = [
    path("", views.roster_list, name="roster_list"),
    path("create/", views.personnel_create, name="personnel_create"),
    path("<int:pk>/edit/", views.personnel_edit, name="personnel_edit"),
    path("<int:pk>/toggle-active/", views.personnel_toggle_active, name="personnel_toggle_active"),
    path("duties/", views.duty_list, name="duty_list"),
    path("duties/create/", views.duty_create, name="duty_create"),
]
