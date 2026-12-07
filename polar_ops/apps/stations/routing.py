from django.urls import re_path

from apps.stations.consumers import StationLiveConsumer

websocket_urlpatterns = [
    re_path(r"^ws/stations/(?P<station_code>[A-Za-z0-9_-]+)/$", StationLiveConsumer.as_asgi()),
]
