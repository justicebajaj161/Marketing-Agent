"""Server-Sent Events endpoint streaming live state events from Redis pub/sub."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from fastapi import APIRouter
from redis import asyncio as aioredis
from sse_starlette.sse import EventSourceResponse

from app.domain.events import EVENTS_CHANNEL
from app.logging import get_logger
from app.settings import get_settings

router = APIRouter(prefix="/api", tags=["events"])
log = get_logger(__name__)


async def _redis_subscribe() -> AsyncIterator[str]:
    settings = get_settings()
    client = aioredis.from_url(settings.redis_url, decode_responses=True)
    pubsub = client.pubsub()
    await pubsub.subscribe(EVENTS_CHANNEL)
    try:
        async for message in pubsub.listen():
            if message is None:
                continue
            if message.get("type") != "message":
                continue
            data = message.get("data")
            if isinstance(data, bytes):
                data = data.decode("utf-8")
            if data:
                yield data
    finally:
        await pubsub.unsubscribe(EVENTS_CHANNEL)
        await pubsub.aclose()
        await client.aclose()


@router.get("/events")
async def events_stream():
    """Stream live `StateEvent` envelopes as SSE messages.

    Each SSE `data:` line is the JSON-serialized EventEnvelope (see domain/events.py).
    Browsers can connect with `new EventSource("/api/events")` and switch on event_type.
    """

    async def gen():
        # Heartbeat every 15s so reverse proxies don't time out idle connections.
        async def heartbeat():
            while True:
                await asyncio.sleep(15)
                yield {"event": "heartbeat", "data": "{}"}

        sub = _redis_subscribe()
        hb = heartbeat()

        async def merged():
            sub_task = asyncio.create_task(sub.__anext__())
            hb_task = asyncio.create_task(hb.__anext__())
            while True:
                done, _ = await asyncio.wait(
                    {sub_task, hb_task}, return_when=asyncio.FIRST_COMPLETED
                )
                if sub_task in done:
                    try:
                        payload = sub_task.result()
                        yield {"event": "state_event", "data": payload}
                    except StopAsyncIteration:
                        sub_task = asyncio.create_task(_never())
                    else:
                        sub_task = asyncio.create_task(sub.__anext__())
                if hb_task in done:
                    try:
                        ping = hb_task.result()
                        yield ping
                    except StopAsyncIteration:
                        pass
                    hb_task = asyncio.create_task(hb.__anext__())

        async for msg in merged():
            yield msg

    return EventSourceResponse(gen())


async def _never():
    await asyncio.Event().wait()
