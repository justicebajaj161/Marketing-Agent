"""Thread-level escape hatches: send a custom outbound email manually.

This is the "Send custom reply" button on the dashboard. Useful for the demo
when the agent's choice should be overridden, and is itself a real-world
operator pattern (human-in-the-loop).
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.event_bus import publish_event_async
from app.db.base import get_session
from app.db.repositories import (
    MessageRepository,
    StateEventRepository,
    ThreadRepository,
)
from app.domain.enums import StateEventType
from app.email.outbound.resend_sender import ResendSender
from app.settings import get_app_config, get_settings

router = APIRouter(prefix="/api/threads", tags=["threads"])


class CustomReplyIn(BaseModel):
    body: str = Field(..., min_length=1, max_length=4000)
    subject: str | None = None


@router.post("/{thread_id}/custom-reply")
async def send_custom_reply(
    thread_id: UUID,
    payload: CustomReplyIn,
    session: AsyncSession = Depends(get_session),
) -> dict:
    thread = await ThreadRepository(session).get(thread_id, with_relations=True)
    if thread is None:
        raise HTTPException(status_code=404, detail="Thread not found")

    cfg = get_app_config()
    s = get_settings()

    subject = payload.subject or (thread.subject if thread.subject.lower().startswith("re:") else f"Re: {thread.subject}")

    msg_repo = MessageRepository(session)
    rfc_message_id = f"<{uuid4()}@autoemail.local>"
    in_reply_to = await msg_repo.latest_inbound_rfc_message_id(thread.id)

    sender = ResendSender()
    sent = await sender.send(
        to=thread.prospect.email,
        subject=subject,
        body_text=payload.body,
        reply_to=cfg.email.reply_to,
        message_id=rfc_message_id,
        in_reply_to=in_reply_to,
        references=in_reply_to,
    )

    msg = await msg_repo.create_outbound(
        thread_id=thread.id,
        sender=s.resend_from_email,
        recipient=thread.prospect.email,
        subject=subject,
        body_text=payload.body,
        resend_message_id=sent.provider_message_id,
        rfc_message_id=rfc_message_id,
    )
    await ThreadRepository(session).touch_outbound(thread, datetime.now(timezone.utc))
    await StateEventRepository(session).log(
        thread_id=thread.id,
        event_type=StateEventType.REPLY_SENT,
        payload={"manual": True, "subject": subject, "preview": payload.body[:140]},
    )
    await session.commit()

    await publish_event_async(
        event_type=StateEventType.REPLY_SENT,
        thread_id=str(thread_id),
        payload={"manual": True, "subject": subject},
    )

    return {"id": str(msg.id), "resend_message_id": sent.provider_message_id}
