"""Prospect + outreach endpoints.

POST /api/prospects        — create a prospect
GET  /api/prospects        — list all
POST /api/prospects/{id}/outreach  — fire the first email (synchronous)
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.loop import AgentTurn
from app.db.base import get_session
from app.db.repositories import ProspectRepository, ThreadRepository

router = APIRouter(prefix="/api/prospects", tags=["prospects"])


# ---------- Schemas ----------


class ProspectIn(BaseModel):
    email: EmailStr
    name: str | None = None
    company: str | None = None
    notes: str | None = None


class ProspectOut(BaseModel):
    id: UUID
    email: str
    name: str | None
    company: str | None
    notes: str | None

    class Config:
        from_attributes = True


class ProspectListItem(BaseModel):
    id: UUID
    email: str
    name: str | None
    company: str | None
    thread_count: int
    last_state: str | None
    rate_offered: int | None
    slot_booked: str | None
    cancellations: int

    class Config:
        from_attributes = True


# ---------- Endpoints ----------


@router.post("", response_model=ProspectOut, status_code=status.HTTP_201_CREATED)
async def create_prospect(payload: ProspectIn, session: AsyncSession = Depends(get_session)) -> ProspectOut:
    repo = ProspectRepository(session)
    if await repo.get_by_email(payload.email):
        raise HTTPException(status_code=409, detail="Prospect already exists")
    prospect = await repo.create(
        email=payload.email, name=payload.name, company=payload.company, notes=payload.notes
    )
    await session.commit()
    return ProspectOut.model_validate(prospect)


@router.get("", response_model=list[ProspectListItem])
async def list_prospects(session: AsyncSession = Depends(get_session)) -> list[ProspectListItem]:
    prospects = await ProspectRepository(session).list_all()
    items: list[ProspectListItem] = []
    for p in prospects:
        # Pull each thread + ns lazily; small result sets here
        threads = []
        for t in await ThreadRepository(session).list_all():
            if t.prospect_id == p.id:
                threads.append(t)
        threads.sort(key=lambda t: t.created_at, reverse=True)
        last = threads[0] if threads else None
        ns = last.negotiation_state if last and last.negotiation_state else None
        items.append(
            ProspectListItem(
                id=p.id,
                email=p.email,
                name=p.name,
                company=p.company,
                thread_count=len(threads),
                last_state=last.state if last else None,
                rate_offered=ns.rate_offered if ns else None,
                slot_booked=ns.slot_booked if ns else None,
                cancellations=len(ns.booking_history or []) if ns else 0,
            )
        )
    return items


class OutreachOut(BaseModel):
    thread_id: UUID


@router.post("/{prospect_id}/outreach", response_model=OutreachOut)
async def fire_outreach(prospect_id: UUID) -> OutreachOut:
    """Fire the first email — runs the agent loop synchronously for a snappy demo."""

    turn = AgentTurn.from_default()
    thread_id = await turn.initiate_outreach(prospect_id=prospect_id)
    return OutreachOut(thread_id=thread_id)
