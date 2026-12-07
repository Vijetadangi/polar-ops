from django.urls import path

from apps.stations import api_views, views

app_name = "stations"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("healthz/", api_views.healthz, name="healthz"),
    path("manifest.json", views.manifest_json, name="manifest_json"),
    path("sw.js", views.service_worker_js, name="service_worker_js"),
    path("stations/", views.station_list, name="station_list"),
    path("stations/map/", views.station_map, name="station_map"),
    path("stations/simulator/", views.station_simulator, name="simulator"),
    path("stations/comms/", views.comms_log_list, name="comms_log"),
    path("stations/weather/", views.weather_forecast, name="weather_forecast"),
    path("stations/create/", views.station_create, name="station_create"),
    path("stations/<int:pk>/", views.station_detail, name="station_detail"),
    path("stations/<int:station_id>/dashboard/", views.dashboard, name="station_dashboard"),
    path("stations/<int:pk>/edit/", views.station_edit, name="station_edit"),
    path("assistant/", views.assistant_view, name="assistant"),
    path("assistant/ask/", views.assistant_ask_api, name="assistant_ask"),
    # REST API v1 & Interactive Explorer
    path("api/docs/", api_views.api_docs_view, name="api_docs"),
    path("api/v1/stations/", api_views.api_stations_list, name="api_stations"),
    path("api/v1/stations/<str:code>/summary/", api_views.api_station_summary, name="api_station_summary"),
    path("api/v1/tasks/", api_views.api_tasks_list, name="api_tasks"),
    path("api/v1/inventory/", api_views.api_inventory_list, name="api_inventory"),
    path("api/v1/incidents/", api_views.api_incidents_list, name="api_incidents"),
    path("api/v1/telemetry/", api_views.api_telemetry_list, name="api_telemetry"),
]
