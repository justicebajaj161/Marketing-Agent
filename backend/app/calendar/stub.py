"""StubCalendarProvider — slots from config.yaml, mutable in-memory state.

Used in tests + offline demos. Selected via CALENDAR_MODE=stub.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from app.calendar.base import CalendarBooking, CalendarProvider, Slot
from app.settings import get_app_config


class StubCalendarProvider(CalendarProvider):
    def __init__(self) -> None:
        # provider_uid -> slot_id (active bookings)
        self._active: dict[str, str] = {}
        # slot_id -> True if currently booked
        self._booked_slots: set[str] = set()

    async def list_slots(self, *, lookahead_days: int = 7) -> list[Slot]:
        cfg = get_app_config()
        slots: list[Slot] = []
        for s in cfg.calendar.stub_slots:
            if s.id in self._booked_slots:
                continue
            slots.append(
                Slot(
                    id=s.id,
                    start=datetime.fromisoformat(s.start),
                    label=s.label,
                )
            )
        return slots

    async def book(
        self,
        *,
        slot_id: str,
        attendee_email: str,
        attendee_name: str | None = None,
        notes: str | None = None,
    ) -> CalendarBooking:
        cfg = get_app_config()
        match = next((s for s in cfg.calendar.stub_slots if s.id == slot_id), None)
        if match is None:
            raise ValueError(f"Unknown slot id: {slot_id}")
        if slot_id in self._booked_slots:
            raise ValueError(f"Slot already booked: {slot_id}")
        provider_uid = f"stub-{uuid.uuid4().hex[:12]}"
        self._active[provider_uid] = slot_id
        self._booked_slots.add(slot_id)
        return CalendarBooking(
            slot_id=slot_id,
            slot_start_iso=match.start,
            provider_id=provider_uid,
            provider_uid=provider_uid,
        )

    async def cancel(
        self,
        *,
        provider_id: str | None,
        provider_uid: str | None,
        reason: str | None = None,
    ) -> None:
        uid = provider_uid or provider_id
        if uid is None:
            return
        slot_id = self._active.pop(uid, None)
        if slot_id is not None:
            self._booked_slots.discard(slot_id)
