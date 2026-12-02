from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer

from .services import user_group


class LiveConsumer(AsyncJsonWebsocketConsumer):
    """One socket per signed-in tab. Group membership comes only from the session user."""

    async def connect(self):
        user = self.scope.get("user")
        if not user or not user.is_authenticated:
            await self.close(code=4401)
            return
        self.group = user_group(user.pk)
        await self.channel_layer.group_add(self.group, self.channel_name)
        await self.accept()
        await self.send_json({"type": "hello", "unread": await self._unread(user.pk)})

    async def disconnect(self, code):
        if hasattr(self, "group"):
            await self.channel_layer.group_discard(self.group, self.channel_name)

    async def receive_json(self, content, **kwargs):
        if content.get("type") == "ping":
            await self.send_json({"type": "pong"})

    async def push_event(self, message):
        await self.send_json(message["event"])

    @database_sync_to_async
    def _unread(self, user_id):
        from .models import Notification

        return Notification.objects.filter(recipient_id=user_id, read_at__isnull=True).count()
