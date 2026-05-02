"""Thread endpoints — list + detail with full state."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.base import get_session
from app.db.repositories import (
    BookingRepository,
    StateEventRepository,
    ThreadRepository,
)

router = APIRouter(prefix="/api/threads", tags=["threads"])


class ThreadListItem(BaseModel):
    id: UUID
    subject: str
    state: str
    prospect_id: UUID
    prospect_email: str
    prospect_name: str | None
    rate_offered: int | None
    slot_booked: str | None
    cancellations: int
    rounds_used: int
    last_inbound_at: datetime | None
    last_outbound_at: datetime | None


class MessageOut(BaseModel):
    id: UUID
    direction: str
    sender: str
    recipient: str
    subject: str | None
    body_text: str
    intent: str | None
    intent_confidence: float | None
    created_at: datetime


class NegotiationStateOut(BaseModel):
    rate_offered: int | None
    rate_floor: int
    rate_ceiling: int
    last_rate_from_prospect: int | None
    scope_summary: str | None
    slots_offered: list[str]
    slot_booked: str | None
    booking_history: list[dict]
    rounds_used: int
    walked_away: bool


class BookingOut(BaseModel):
    id: UUID
    slot_id: str
    slot_start_iso: str
    status: str
    cancelled_at: datetime | None
    cancel_reason: str | None
    created_at: datetime


class StateEventOut(BaseModel):
    id: int
    event_type: str
    payload: dict
    created_at: datetime


class ThreadDetail(BaseModel):
    id: UUID
    subject: str
    state: str
    summary: str
    prospect_id: UUID
    prospect_email: str
    prospect_name: str | None
    messages: list[MessageOut]
    negotiation_state: NegotiationStateOut | None
    bookings: list[BookingOut]
    state_events: list[StateEventOut]


@router.get("", response_model=list[ThreadListItem])
async def list_threads(session: AsyncSession = Depends(get_session)) -> list[ThreadListItem]:
    threads = await ThreadRepository(session).list_all()
    out: list[ThreadListItem] = []
    for t in threads:
        ns = t.negotiation_state
        out.append(
            ThreadListItem(
                id=t.id,
                subject=t.subject,
                state=t.state,
                prospect_id=t.prospect_id,
                prospect_email=t.prospect.email,
                prospect_name=t.prospect.name,
                rate_offered=ns.rate_offered if ns else None,
                slot_booked=ns.slot_booked if ns else None,
                cancellations=len(ns.booking_history or []) if ns else 0,
                rounds_used=ns.rounds_used if ns else 0,
                last_inbound_at=t.last_inbound_at,
                last_outbound_at=t.last_outbound_at,
            )
        )
    return out


@router.get("/{thread_id}", response_model=ThreadDetail)
async def get_thread(thread_id: UUID, session: AsyncSession = Depends(get_session)) -> ThreadDetail:
    thread = await ThreadRepository(session).get(thread_id, with_relations=True)
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")

    bookings = await BookingRepository(session).list_for_thread(thread_id)
    events = await StateEventRepository(session).for_thread(thread_id)
    ns = thread.negotiation_state

    return ThreadDetail(
        id=thread.id,
        subject=thread.subject,
        state=thread.state,
        summary=thread.summary,
        prospect_id=thread.prospect.id,
        prospect_email=thread.prospect.email,
        prospect_name=thread.prospect.name,
        messages=[
            MessageOut(
                id=m.id,
                direction=m.direction,
                sender=m.sender,
                recipient=m.recipient,
                subject=m.subject,
                body_text=m.body_text,
                intent=m.intent,
                intent_confidence=m.intent_confidence,
                created_at=m.created_at,
            )
            for m in thread.messages
        ],
        negotiation_state=NegotiationStateOut(
            rate_offered=ns.rate_offered,
            rate_floor=ns.rate_floor,
            rate_ceiling=ns.rate_ceiling,
            last_rate_from_prospect=ns.last_rate_from_prospect,
            scope_summary=ns.scope_summary,
            slots_offered=ns.slots_offered or [],
            slot_booked=ns.slot_booked,
            booking_history=ns.booking_history or [],
            rounds_used=ns.rounds_used,
            walked_away=ns.walked_away,
        )
        if ns
        else None,
        bookings=[
            BookingOut(
                id=b.id,
                slot_id=b.slot_id,
                slot_start_iso=b.slot_start_iso,
                status=b.status,
                cancelled_at=b.cancelled_at,
                cancel_reason=b.cancel_reason,
                created_at=b.created_at,
            )
            for b in bookings
        ],
        state_events=[
            StateEventOut(
                id=e.id,
                event_type=e.event_type,
                payload=e.payload,
                created_at=e.created_at,
            )
            for e in events
        ],
    )
