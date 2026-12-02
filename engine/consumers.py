from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .realtime import group_name


class SessionConsumer(AsyncJsonWebsocketConsumer):
    """Read-only live feed for one session. Decisions go through the REST API."""

    async def connect(self):
        self.group = group_name(self.scope["url_route"]["kwargs"]["session_id"])
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()

    async def disconnect(self, code):
        await self.channel_layer.group_discard(self.group, self.channel_name)

    async def session_message(self, event):
        await self.send_json({"kind": event["kind"], "data": event["data"]})
