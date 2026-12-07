from django.urls import path

from apps.operations import views

app_name = "operations"

urlpatterns = [
    path("tasks/", views.task_list, name="task_list"),
    path("tasks/create/", views.task_create, name="task_create"),
    path("tasks/<int:pk>/", views.task_detail, name="task_detail"),
    path("tasks/<int:pk>/update/", views.task_update, name="task_update"),
    path("shifts/", views.shift_log_list, name="shift_log_list"),
    path("shifts/create/", views.shift_log_create, name="shift_log_create"),
]
