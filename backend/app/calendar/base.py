"""CalendarProvider Protocol. Same interface for stub + Cal.com.

Picked at startup via CALENDAR_MODE env var. Tests use the stub via DI.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass
class Slot:
    id: str
    start: datetime          # timezone-aware
    label: str | None = None  # human-friendly e.g. "Mon May 4, 10:00 AM PT"


@dataclass
class CalendarBooking:
    slot_id: str
    slot_start_iso: str
    provider_id: str | None = None    # numeric Cal.com booking id
    provider_uid: str | None = None   # Cal.com booking uid (used for cancel)


class CalendarProvider(Protocol):
    async def list_slots(self, *, lookahead_days: int = 7) -> list[Slot]:
        ...

    async def book(
        self,
        *,
        slot_id: str,
        attendee_email: str,
        attendee_name: str | None = None,
        notes: str | None = None,
    ) -> CalendarBooking:
        ...

    async def cancel(
        self,
        *,
        provider_id: str | None,
        provider_uid: str | None,
        reason: str | None = None,
    ) -> None:
        ...
