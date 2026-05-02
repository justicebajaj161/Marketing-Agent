"""Resend HTTP client. Sends plain-text emails."""

from __future__ import annotations

import httpx

from app.email.outbound.base import EmailSender, SentEmail
from app.logging import get_logger
from app.settings import get_settings

log = get_logger(__name__)

RESEND_API = "https://api.resend.com/emails"


class ResendSender(EmailSender):
    def __init__(
        self,
        *,
        api_key: str | None = None,
        from_email: str | None = None,
        timeout: float = 15.0,
    ) -> None:
        s = get_settings()
        self._api_key = api_key or s.resend_api_key
        self._from = from_email or s.resend_from_email
        self._timeout = timeout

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
        payload: dict = {
            "from": self._from,
            "to": [to],
            "subject": subject,
            "text": body_text,
        }
        if reply_to:
            payload["reply_to"] = reply_to
        headers_block: dict = {}
        if message_id:
            headers_block["Message-ID"] = message_id
        if in_reply_to:
            headers_block["In-Reply-To"] = in_reply_to
        if references:
            headers_block["References"] = references
        if headers_block:
            payload["headers"] = headers_block

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(
                RESEND_API,
                json=payload,
                headers={
                    "Authorization": f"Bearer {self._api_key}",
                    "Content-Type": "application/json",
                },
            )
            if resp.status_code >= 400:
                log.error("resend.send.failed", status=resp.status_code, body=resp.text)
                resp.raise_for_status()
            data = resp.json()
        msg_id = data.get("id", "")
        log.info("resend.send.ok", id=msg_id, to=to, subject=subject)
        return SentEmail(provider_message_id=msg_id, to=to, subject=subject, body_text=body_text)
