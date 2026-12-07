from django.urls import path

from apps.telemetry import views

app_name = "telemetry"

urlpatterns = [
    path("", views.telemetry_dashboard, name="telemetry_list"),
    path("create/", views.telemetry_create, name="telemetry_create"),
    path("weather-sync/", views.sync_weather_adapter, name="sync_weather"),
    path("iot-simulate/", views.simulate_iot_packet, name="simulate_iot"),
    path("sync-queue/", views.sync_queue_view, name="sync_queue"),
    path("sync-queue/stage-demo/", views.stage_offline_demo, name="stage_offline_demo"),
    path("sync-queue/<int:pk>/retry/", views.retry_sync_item, name="retry_sync_item"),
    path("api/ingest/", views.api_ingest_telemetry, name="api_ingest"),
    path("api/sync/", views.api_offline_sync, name="api_sync"),
]
