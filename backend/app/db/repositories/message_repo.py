from __future__ import annotations

from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message
from app.domain.enums import Direction, Intent


class MessageRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create_inbound(
        self,
        *,
        thread_id: UUID,
        sender: str,
        recipient: str,
        body_text: str,
        body_raw: str,
        gmail_message_id: str,
        subject: str | None = None,
        rfc_message_id: str | None = None,
    ) -> Message:
        msg = Message(
            thread_id=thread_id,
            direction=Direction.INBOUND.value,
            sender=sender,
            recipient=recipient,
            subject=subject,
            body_text=body_text,
            body_raw=body_raw,
            gmail_message_id=gmail_message_id,
            rfc_message_id=rfc_message_id,
        )
        self.session.add(msg)
        await self.session.flush()
        return msg

    async def create_outbound(
        self,
        *,
        thread_id: UUID,
        sender: str,
        recipient: str,
        subject: str,
        body_text: str,
        resend_message_id: str | None = None,
        rfc_message_id: str | None = None,
    ) -> Message:
        msg = Message(
            thread_id=thread_id,
            direction=Direction.OUTBOUND.value,
            sender=sender,
            recipient=recipient,
            subject=subject,
            body_text=body_text,
            body_raw=body_text,
            resend_message_id=resend_message_id,
            rfc_message_id=rfc_message_id,
        )
        self.session.add(msg)
        await self.session.flush()
        return msg

    async def get_by_gmail_id(self, gmail_message_id: str) -> Message | None:
        stmt = select(Message).where(Message.gmail_message_id == gmail_message_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_rfc_message_id(self, rfc_message_id: str) -> Message | None:
        stmt = select(Message).where(Message.rfc_message_id == rfc_message_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def latest_inbound_rfc_message_id(self, thread_id: UUID) -> str | None:
        stmt = (
            select(Message.rfc_message_id)
            .where(
                Message.thread_id == thread_id,
                Message.direction == Direction.INBOUND.value,
                Message.rfc_message_id.is_not(None),
            )
            .order_by(desc(Message.created_at))
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def annotate_intent(self, msg: Message, *, intent: Intent, confidence: float,
                              reasoning: str | None = None) -> None:
        msg.intent = intent.value
        msg.intent_confidence = confidence
        msg.agent_reasoning = reasoning

    async def recent(self, thread_id: UUID, limit: int) -> list[Message]:
        """Return last `limit` messages in chronological order (oldest first)."""
        stmt = (
            select(Message)
            .where(Message.thread_id == thread_id)
            .order_by(desc(Message.created_at))
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        msgs = list(result.scalars().all())
        msgs.reverse()
        return msgs
