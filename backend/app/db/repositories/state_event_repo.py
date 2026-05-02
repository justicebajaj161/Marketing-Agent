from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import StateEvent
from app.domain.enums import StateEventType


class StateEventRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def log(
        self,
        *,
        thread_id: UUID | None,
        event_type: StateEventType,
        payload: dict[str, Any] | None = None,
        triggered_by_message_id: UUID | None = None,
    ) -> StateEvent:
        evt = StateEvent(
            thread_id=thread_id,
            event_type=event_type.value,
            payload=payload or {},
            triggered_by_message_id=triggered_by_message_id,
        )
        self.session.add(evt)
        await self.session.flush()
        return evt

    async def recent(self, limit: int = 50) -> list[StateEvent]:
        stmt = select(StateEvent).order_by(desc(StateEvent.created_at)).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def for_thread(self, thread_id: UUID) -> list[StateEvent]:
        stmt = (
            select(StateEvent)
            .where(StateEvent.thread_id == thread_id)
            .order_by(StateEvent.created_at)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
