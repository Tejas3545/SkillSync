"""Notifications are stored first, then pushed over WebSockets after the transaction commits."""

import logging

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from .models import Notification

log = logging.getLogger(__name__)


def user_group(user_id: int) -> str:
    return f"user.{user_id}"


def push_event(user_id: int, event: dict) -> None:
    """Send an event to every open socket of a user. Never raises: live push is best effort."""
    layer = get_channel_layer()
    if layer is None:
        return
    try:
        async_to_sync(layer.group_send)(user_group(user_id), {"type": "push.event", "event": event})
    except Exception:  # pragma: no cover - depends on Redis availability
        log.warning("live push failed for user %s", user_id, exc_info=True)


def notify(recipient, kind: str, title: str, body: str = "", url: str = "", data: dict | None = None) -> Notification:
    notification = Notification.objects.create(
        recipient=recipient, kind=kind, title=title, body=body, url=url, data=data or {}
    )

    def _send():
        unread = Notification.objects.filter(recipient_id=recipient.pk, read_at__isnull=True).count()
        push_event(recipient.pk, {"type": "notification", "notification": notification.as_payload(), "unread": unread})

    transaction.on_commit(_send)
    return notification
