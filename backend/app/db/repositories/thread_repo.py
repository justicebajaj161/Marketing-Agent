from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.db.models import Prospect, Thread
from app.domain.enums import ThreadState


class ThreadRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self,
        *,
        prospect_id: UUID,
        subject: str,
        gmail_thread_id: str | None = None,
        state: ThreadState = ThreadState.OUTREACH_SENT,
    ) -> Thread:
        thread = Thread(
            prospect_id=prospect_id,
            subject=subject,
            gmail_thread_id=gmail_thread_id,
            state=state.value,
        )
        self.session.add(thread)
        await self.session.flush()
        return thread

    async def get(self, thread_id: UUID, *, with_relations: bool = False) -> Thread | None:
        if with_relations:
            stmt = (
                select(Thread)
                .where(Thread.id == thread_id)
                .options(
                    selectinload(Thread.messages),
                    selectinload(Thread.negotiation_state),
                    selectinload(Thread.bookings),
                    selectinload(Thread.prospect),
                )
            )
            result = await self.session.execute(stmt)
            return result.scalar_one_or_none()
        return await self.session.get(Thread, thread_id)

    async def get_by_gmail_thread_id(self, gmail_thread_id: str) -> Thread | None:
        result = await self.session.execute(
            select(Thread).where(Thread.gmail_thread_id == gmail_thread_id)
        )
        return result.scalar_one_or_none()

    async def list_all(self) -> list[Thread]:
        stmt = (
            select(Thread)
            .options(selectinload(Thread.prospect), selectinload(Thread.negotiation_state))
            .order_by(Thread.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def set_state(self, thread: Thread, new_state: ThreadState) -> None:
        thread.state = new_state.value

    async def touch_inbound(self, thread: Thread, when: datetime) -> None:
        thread.last_inbound_at = when

    async def touch_outbound(self, thread: Thread, when: datetime) -> None:
        thread.last_outbound_at = when

    async def set_gmail_thread_id(self, thread: Thread, gmail_thread_id: str) -> None:
        thread.gmail_thread_id = gmail_thread_id

    async def latest_thread_for_prospect_email(self, email: str) -> Thread | None:
        stmt = (
            select(Thread)
            .join(Prospect, Prospect.id == Thread.prospect_id)
            .where(Prospect.email == email)
            .order_by(desc(Thread.created_at))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()
