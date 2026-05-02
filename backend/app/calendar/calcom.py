"""Cal.com v2 calendar provider.

API surface used:
    GET  /v2/slots                  — query free slots for an event type, in a date range.
                                       Headers: cal-api-version: 2024-09-04
                                       Query:   eventTypeId, start (ISO+Z), end (ISO+Z)
                                       Response shape: {"data": {"YYYY-MM-DD": [{"start": "<ISO>"}, ...]}}
    POST /v2/bookings               — create a booking.
                                       Headers: cal-api-version: 2024-08-13
    POST /v2/bookings/{uid}/cancel  — cancel an existing booking.

Auth:  Authorization: Bearer cal_live_...

Slots from the API are returned as `{"YYYY-MM-DD": [{"start": "<ISO>"}, ...]}`. We
flatten them to our internal `Slot` shape and synthesize stable slot ids of the
form `slot_<ISO_no_colons>` so the LLM can echo them back consistently.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.calendar.base import CalendarBooking, CalendarProvider, Slot
from app.logging import get_logger
from app.settings import get_app_config, get_settings

log = get_logger(__name__)

# Cal.com versions endpoints individually. /slots responds to 2024-09-04;
# /bookings responds to 2024-08-13.
CALCOM_SLOTS_VERSION = "2024-09-04"
CALCOM_BOOKINGS_VERSION = "2024-08-13"


class CalcomCalendarProvider(CalendarProvider):
    def __init__(
        self,
        *,
        api_key: str | None = None,
        api_base: str | None = None,
        event_type_id: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        s = get_settings()
        self._api_key = api_key or s.calcom_api_key
        self._api_base = (api_base or s.calcom_api_base or "https://api.cal.com/v2").rstrip("/")
        self._event_type_id = event_type_id or s.calcom_event_type_id
        self._timeout = timeout
        if not self._api_key:
            log.warning("calcom.no_api_key")
        if not self._event_type_id:
            log.warning("calcom.no_event_type_id")

    # ---------- helpers ----------

    def _headers(self, version: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "cal-api-version": version,
            "Content-Type": "application/json",
        }

    async def _client(self, *, version: str) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self._api_base, headers=self._headers(version), timeout=self._timeout
        )

    @staticmethod
    def _slot_id_from_iso(start_iso: str) -> str:
        # Stable, sortable, prompt-friendly. Round-trippable via _start_from_slot_id.
        compact = start_iso.replace(":", "").replace("-", "").replace("+", "p")
        return f"slot_{compact}"

    @staticmethod
    def _human_label(dt: datetime, tz_name: str) -> str:
        local = dt.astimezone(ZoneInfo(tz_name))
        return local.strftime("%a %b %-d, %-I:%M %p %Z")

    # ---------- list ----------

    async def list_slots(self, *, lookahead_days: int = 7) -> list[Slot]:
        cfg = get_app_config()
        now = datetime.now(timezone.utc)
        end = now + timedelta(days=lookahead_days)

        # The 2024-09-04 /slots endpoint expects `start` / `end` (not `startTime` / `endTime`)
        # as ISO8601 with explicit Z, e.g. 2026-05-01T08:00:00.000Z
        def _z(dt: datetime) -> str:
            return dt.strftime("%Y-%m-%dT%H:%M:%S.000Z")

        params: dict[str, Any] = {
            "eventTypeId": self._event_type_id,
            "start": _z(now),
            "end": _z(end),
            "timeZone": cfg.calendar.timezone,
        }

        async with await self._client(version=CALCOM_SLOTS_VERSION) as client:
            resp = await client.get("/slots", params=params)
            if resp.status_code >= 400:
                log.error("calcom.list_slots.failed", status=resp.status_code, body=resp.text[:300])
                resp.raise_for_status()
            data = resp.json()

        # 2024-09-04 returns: {"data": {"YYYY-MM-DD": [{"start": "<ISO>"}, ...]}}
        # Some older shapes nest under data.slots. Handle both.
        payload = data.get("data") if isinstance(data, dict) else data
        slot_map = payload.get("slots") if isinstance(payload, dict) and "slots" in payload else payload

        slots: list[Slot] = []
        if isinstance(slot_map, dict):
            for _date, items in slot_map.items():
                for item in items or []:
                    start_iso = item.get("start") or item.get("startTime")
                    if not start_iso:
                        continue
                    try:
                        start_dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
                    except ValueError:
                        continue
                    sid = self._slot_id_from_iso(start_iso)
                    slots.append(
                        Slot(
                            id=sid,
                            start=start_dt,
                            label=self._human_label(start_dt, cfg.calendar.timezone),
                        )
                    )

        # Stable order
        slots.sort(key=lambda s: s.start)
        return slots[: max(5, lookahead_days)]  # keep prompt small

    # ---------- book ----------

    async def book(
        self,
        *,
        slot_id: str,
        attendee_email: str,
        attendee_name: str | None = None,
        notes: str | None = None,
    ) -> CalendarBooking:
        cfg = get_app_config()
        # Reverse the slot id back to a start time. Easier: re-list and look it up.
        candidates = await self.list_slots(lookahead_days=7)
        chosen = next((s for s in candidates if s.id == slot_id), None)
        if chosen is None:
            raise ValueError(f"Slot id no longer available: {slot_id}")

        start_iso = chosen.start.isoformat()
        body: dict[str, Any] = {
            "start": start_iso,
            "eventTypeId": int(self._event_type_id) if self._event_type_id.isdigit() else self._event_type_id,
            "attendee": {
                "name": attendee_name or attendee_email.split("@")[0],
                "email": attendee_email,
                "timeZone": cfg.calendar.timezone,
                "language": "en",
            },
        }
        if notes:
            body["metadata"] = {"notes": notes}

        async with await self._client(version=CALCOM_BOOKINGS_VERSION) as client:
            resp = await client.post("/bookings", json=body)
            if resp.status_code >= 400:
                log.error("calcom.book.failed", status=resp.status_code, body=resp.text[:300])
                resp.raise_for_status()
            data = resp.json()

        booking = data.get("data") if isinstance(data, dict) and "data" in data else data
        provider_id = str(booking.get("id") or "")
        provider_uid = str(booking.get("uid") or "")
        log.info("calcom.book.ok", slot_id=slot_id, booking_uid=provider_uid)
        return CalendarBooking(
            slot_id=slot_id,
            slot_start_iso=start_iso,
            provider_id=provider_id or None,
            provider_uid=provider_uid or None,
        )

    # ---------- cancel ----------

    async def cancel(
        self,
        *,
        provider_id: str | None,
        provider_uid: str | None,
        reason: str | None = None,
    ) -> None:
        target = provider_uid or provider_id
        if not target:
            log.warning("calcom.cancel.no_target")
            return
        body = {"cancellationReason": reason or "rescheduling"}
        async with await self._client(version=CALCOM_BOOKINGS_VERSION) as client:
            resp = await client.post(f"/bookings/{target}/cancel", json=body)
            if resp.status_code >= 400:
                log.warning(
                    "calcom.cancel.failed",
                    status=resp.status_code,
                    body=resp.text[:300],
                    target=target,
                )
                # Don't raise — the in-DB intent is to cancel either way.
                return
        log.info("calcom.cancel.ok", target=target)
