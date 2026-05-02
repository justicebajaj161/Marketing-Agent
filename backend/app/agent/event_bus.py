"""Redis pub/sub fanout for SSE.

Producers (action handlers) call publish_event(); SSE consumers in api/events.py
subscribe to EVENTS_CHANNEL and stream messages to connected browsers.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from redis import Redis
from redis import asyncio as aioredis

from app.domain.enums import StateEventType
from app.domain.events import EVENTS_CHANNEL, EventEnvelope
from app.logging import get_logger
from app.settings import get_settings

log = get_logger(__name__)


def _redis_sync() -> Redis:
    return Redis.from_url(get_settings().redis_url)


def publish_event_sync(
    *,
    event_type: StateEventType,
    thread_id: str | None,
    payload: dict[str, Any] | None = None,
) -> None:
    """For use inside sync code paths (RQ workers etc.)."""
    envelope = EventEnvelope(
        event_type=event_type.value,
        thread_id=thread_id,
        payload=payload or {},
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    try:
        _redis_sync().publish(EVENTS_CHANNEL, envelope.model_dump_json())
    except Exception as e:  # noqa: BLE001
        log.warning("events.publish.failed", error=str(e), event_type=event_type.value)


async def publish_event_async(
    *,
    event_type: StateEventType,
    thread_id: str | None,
    payload: dict[str, Any] | None = None,
) -> None:
    envelope = EventEnvelope(
        event_type=event_type.value,
        thread_id=thread_id,
        payload=payload or {},
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    try:
        client = aioredis.from_url(get_settings().redis_url, decode_responses=True)
        await client.publish(EVENTS_CHANNEL, envelope.model_dump_json())
        await client.aclose()
    except Exception as e:  # noqa: BLE001
        log.warning("events.publish.failed", error=str(e), event_type=event_type.value)


def parse_envelope(raw: str | bytes) -> EventEnvelope | None:
    try:
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        data = json.loads(raw)
        return EventEnvelope.model_validate(data)
    except Exception:
        return None
