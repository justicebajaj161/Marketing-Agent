"""Pub/sub channel names + envelope shape for live SSE event stream."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel

EVENTS_CHANNEL = "autoemail:events"


class EventEnvelope(BaseModel):
    event_type: str
    thread_id: str | None = None
    payload: dict[str, Any] = {}
    created_at: str  # ISO8601
