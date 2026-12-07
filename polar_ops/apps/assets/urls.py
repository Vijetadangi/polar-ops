from django.urls import path

from apps.assets import views

app_name = "assets"

urlpatterns = [
    path("", views.asset_list, name="asset_list"),
    path("create/", views.asset_create, name="asset_create"),
    path("inspections/", views.inspection_history, name="inspection_history"),
    path("predictive/", views.predictive_list, name="predictive_list"),
    path("predictive/scan/", views.run_predictive_scan, name="run_predictive_scan"),
    path("predictive/<int:pk>/schedule/", views.create_task_from_alert, name="create_task_from_alert"),
    path("predictive/<int:pk>/dismiss/", views.dismiss_predictive_alert, name="dismiss_predictive_alert"),
    path("<int:pk>/", views.asset_detail, name="asset_detail"),
    path("<int:pk>/edit/", views.asset_edit, name="asset_edit"),
    path("<int:pk>/inspect/", views.inspection_create, name="inspection_create"),
]
