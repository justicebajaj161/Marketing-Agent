"""EmailSender Protocol — outbound email abstraction."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass
class SentEmail:
    provider_message_id: str
    to: str
    subject: str
    body_text: str


class EmailSender(Protocol):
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
        ...
