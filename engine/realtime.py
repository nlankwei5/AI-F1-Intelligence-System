"""Push messages to browsers watching a session (Channels groups)."""

import json

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.core.serializers.json import DjangoJSONEncoder


def group_name(session_id) -> str:
    return f"session.{session_id}"


def _envelope(kind, data):
    # JSON round-trip: UUIDs, datetimes and numpy scalars become plain values.
    return {"type": "session.message", "kind": kind, "data": json.loads(json.dumps(data, cls=DjangoJSONEncoder))}


async def apush(session_id, kind, data):
    layer = get_channel_layer()
    if layer is not None:
        await layer.group_send(group_name(session_id), _envelope(kind, data))


def push(session_id, kind, data):
    async_to_sync(apush)(session_id, kind, data)
