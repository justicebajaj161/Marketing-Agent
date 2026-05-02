"""In-memory email sender — captures sends for assertions in tests."""

from __future__ import annotations

import uuid

from app.email.outbound.base import SentEmail


class FakeEmailSender:
    def __init__(self) -> None:
        self.sent: list[SentEmail] = []

    async def send(
        self,
        *,
        to: str,
        subject: str,
        body_text: str,
        reply_to: str | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
        message_id: str | None = None,
    ) -> SentEmail:
        msg = SentEmail(
            provider_message_id=f"fake-{uuid.uuid4().hex[:12]}",
            to=to,
            subject=subject,
            body_text=body_text,
        )
        self.sent.append(msg)
        return msg
