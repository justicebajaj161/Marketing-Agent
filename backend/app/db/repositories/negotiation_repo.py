"""Negotiation state repository.

This is the agent's "memory of commitments." Mutations are deliberately narrow —
each business operation has its own method so we can audit/test them in isolation.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import flag_modified

from app.db.models import NegotiationState


class NegotiationStateRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        thread_id: UUID,
        rate_floor: int,
        rate_ceiling: int,
    ) -> NegotiationState:
        state = NegotiationState(
            thread_id=thread_id,
            rate_floor=rate_floor,
            rate_ceiling=rate_ceiling,
            slots_offered=[],
            booking_history=[],
            rounds_used=0,
            walked_away=False,
        )
        self.session.add(state)
        await self.session.flush()
        return state

    async def get(self, thread_id: UUID) -> NegotiationState | None:
        return await self.session.get(NegotiationState, thread_id)

    async def commit_rate(self, ns: NegotiationState, rate: int) -> None:
        ns.rate_offered = rate

    async def set_scope(self, ns: NegotiationState, scope: str | None) -> None:
        ns.scope_summary = scope

    async def set_slots_offered(self, ns: NegotiationState, slot_ids: list[str]) -> None:
        ns.slots_offered = list(slot_ids)
        flag_modified(ns, "slots_offered")

    async def book_slot(self, ns: NegotiationState, slot_id: str) -> None:
        ns.slot_booked = slot_id
        # Once booked, no need to keep them on the table.
        ns.slots_offered = []
        flag_modified(ns, "slots_offered")

    async def cancel_booking(self, ns: NegotiationState, *, reason: str | None) -> str | None:
        """Clear the active booking, append it to history. Returns the slot_id we cancelled."""
        old_slot = ns.slot_booked
        if old_slot is None:
            return None
        history = list(ns.booking_history or [])
        history.append(
            {
                "slot_id": old_slot,
                "cancelled_at": datetime.now(timezone.utc).isoformat(),
                "cancel_reason": reason,
            }
        )
        ns.booking_history = history
        flag_modified(ns, "booking_history")
        ns.slot_booked = None
        ns.slots_offered = []
        flag_modified(ns, "slots_offered")
        return old_slot

    async def increment_rounds(self, ns: NegotiationState) -> int:
        ns.rounds_used = (ns.rounds_used or 0) + 1
        return ns.rounds_used

    async def mark_walked_away(self, ns: NegotiationState) -> None:
        ns.walked_away = True

    async def update_prospect_rate(self, ns: NegotiationState, rate: int) -> None:
        ns.last_rate_from_prospect = rate

    @staticmethod
    def cancellation_count(ns: NegotiationState) -> int:
        return len(ns.booking_history or [])
