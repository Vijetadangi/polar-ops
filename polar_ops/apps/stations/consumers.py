import json

from asgiref.sync import async_to_sync
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.layers import get_channel_layer


def broadcast_station_event(station_code: str, event_type: str, title: str, detail: str, level: str = "INFO"):
    """Safely broadcast a live operational event to connected WebSocket clients."""
    try:
        channel_layer = get_channel_layer()
        if channel_layer is None:
            return
        group_name = f"station_{station_code.upper()}"
        async_to_sync(channel_layer.group_send)(
            group_name,
            {
                "type": "station_event",
                "payload": {
                    "event_type": event_type,
                    "station_code": station_code.upper(),
                    "title": title,
                    "detail": detail,
                    "level": level,
                },
            },
        )
    except Exception:
        # Never break core HTTP workflows if channel layer is unavailable
        pass


class StationLiveConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer streaming live telemetry, incident, and AI predictive alerts."""

    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return

        station_code = self.scope["url_route"]["kwargs"]["station_code"].upper()
        # Enforce station scope on WebSocket handshake
        if not user.has_global_scope:
            scoped_code = getattr(getattr(user, "station_scope", None), "code", "")
            if scoped_code != station_code:
                await self.close(code=4403)
                return

        self.group_name = f"station_{station_code}"
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()
        await self.send(
            text_data=json.dumps(
                {
                    "event_type": "CONNECTED",
                    "station_code": station_code,
                    "title": f"Live Stream Connected ({station_code})",
                    "detail": "Receiving real-time IoT, incident, and AI maintenance updates.",
                    "level": "INFO",
                }
            )
        )

    async def disconnect(self, close_code):
        if hasattr(self, "group_name"):
            await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def station_event(self, event):
        await self.send(text_data=json.dumps(event["payload"]))
