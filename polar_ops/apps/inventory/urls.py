from django.urls import path

from apps.inventory import views

app_name = "inventory"

urlpatterns = [
    path("", views.item_list, name="item_list"),
    path("create/", views.item_create, name="item_create"),
    path("movements/", views.movement_list, name="movement_list"),
    path("replenishments/", views.replenishment_list, name="replenishment_list"),
    path("replenishments/create/", views.replenishment_create, name="replenishment_create"),
    path(
        "replenishments/<int:pk>/status/",
        views.replenishment_update_status,
        name="replenishment_update_status",
    ),
    path("<int:pk>/", views.item_detail, name="item_detail"),
    path("<int:pk>/edit/", views.item_edit, name="item_edit"),
    path("<int:pk>/movement/", views.record_movement_view, name="record_movement"),
]
