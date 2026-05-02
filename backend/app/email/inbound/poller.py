"""Gmail poller — long-running asyncio task started in FastAPI lifespan.

Loop:
    1. Read AppState.gmail_oauth_token + gmail_last_history_id.
    2. Call history.list(startHistoryId=...).
       - If 404 (history expired), bootstrap by listing recent messages and storing max history_id.
    3. For each new messageAdded, dedupe by gmail_message_id, parse, attach to a Thread,
       persist a Message row, enqueue an agent-turn job.
    4. Update gmail_last_history_id to the response's `historyId`.

We deliberately serialize same-thread inbound processing — the agent worker enforces
that, but ordering during persistence here matters too. We just process one message at
a time; throughput is not a concern.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

from googleapiclient.errors import HttpError
from sqlalchemy.exc import IntegrityError

from app.db.base import session_scope
from app.db.repositories import (
    AppStateRepository,
    MessageRepository,
    ProspectRepository,
    StateEventRepository,
    ThreadRepository,
)
from app.domain.enums import StateEventType, ThreadState
from app.email.inbound.gmail_client import GmailClient
from app.email.inbound.parser import extract_first_msgid, parse_gmail_message
from app.logging import get_logger
from app.settings import get_app_config, get_settings
from app.workers.queue import enqueue_agent_turn

log = get_logger(__name__)


class GmailPoller:
    def __init__(self) -> None:
        self._stop = asyncio.Event()
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        if self._task is not None:
            return
        self._task = asyncio.create_task(self._run(), name="gmail-poller")
        log.info("gmail.poller.started")

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                self._task.cancel()
        log.info("gmail.poller.stopped")

    async def _run(self) -> None:
        cfg = get_app_config()
        interval = cfg.polling.gmail_interval_seconds
        while not self._stop.is_set():
            try:
                await self._poll_once()
            except Exception as e:  # noqa: BLE001
                log.error("gmail.poller.iteration_failed", error=str(e), error_type=e.__class__.__name__)
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass  # normal — keep looping

    async def _poll_once(self) -> None:
        async with session_scope() as session:
            app_repo = AppStateRepository(session)
            token = await app_repo.get_oauth_token()
            if not token:
                # Nobody has connected an inbox yet. Quietly idle.
                return
            history_id = await app_repo.get_history_id()

        client = GmailClient(token=token)

        if not history_id:
            await self._bootstrap_history(client)
            return

        # Run blocking google-api-python-client call in a thread.
        history = await asyncio.to_thread(client.history_list, start_history_id=history_id)

        if history.get("_expired"):
            log.info("gmail.history.bootstrap")
            await self._bootstrap_history(client)
            return

        new_message_ids = _extract_added_message_ids(history)
        if new_message_ids:
            log.info("gmail.poller.new_messages", count=len(new_message_ids))
            for mid in new_message_ids:
                try:
                    await self._ingest_message(client, mid)
                except HttpError as e:
                    if getattr(e, "status_code", None) == 404 or "404" in str(e):
                        log.warning("gmail.poller.message_gone", gmail_message_id=mid)
                    else:
                        log.error(
                            "gmail.poller.ingest_failed",
                            gmail_message_id=mid,
                            error=str(e),
                            error_type=e.__class__.__name__,
                        )
                except Exception as e:  # noqa: BLE001
                    log.error(
                        "gmail.poller.ingest_failed",
                        gmail_message_id=mid,
                        error=str(e),
                        error_type=e.__class__.__name__,
                    )

        next_history_id = history.get("historyId")
        if next_history_id:
            async with session_scope() as session:
                await AppStateRepository(session).set_history_id(str(next_history_id))

        # Persist the (possibly refreshed) credentials.
        async with session_scope() as session:
            inbox = await AppStateRepository(session).get_inbox_email()
            await AppStateRepository(session).set_oauth_token(client.credentials_dict, inbox_email=inbox)

    async def _bootstrap_history(self, client: GmailClient) -> None:
        """Establish a watermark by reading the inbox profile's current historyId."""
        profile = await asyncio.to_thread(client.profile)
        hid = profile.get("historyId")
        if hid:
            async with session_scope() as session:
                await AppStateRepository(session).set_history_id(str(hid))
            log.info("gmail.history.set", history_id=hid)

    async def _ingest_message(self, client: GmailClient, gmail_message_id: str) -> None:
        msg = await asyncio.to_thread(client.get_message, gmail_message_id)
        parsed = parse_gmail_message(msg)
        s = get_settings()

        # Skip messages we sent (when reply_to lands replies in the same Gmail account).
        if parsed.sender == s.resend_from_email:
            log.debug("gmail.poller.skip_self", id=gmail_message_id)
            return

        async with session_scope() as session:
            msg_repo = MessageRepository(session)
            existing = await msg_repo.get_by_gmail_id(parsed.gmail_message_id)
            if existing is not None:
                return  # already ingested

            thread_repo = ThreadRepository(session)
            thread = await thread_repo.get_by_gmail_thread_id(parsed.gmail_thread_id)

            if thread is None:
                # Try matching via RFC In-Reply-To / References chain. Works on senders that
                # preserve our custom Message-ID header (Brevo, custom SMTP). Resend → Amazon SES
                # rewrites the Message-ID, so this branch is currently inert on Resend.
                parent_msgid = extract_first_msgid(parsed.in_reply_to) or extract_first_msgid(parsed.references)
                if parent_msgid:
                    parent_msg = await msg_repo.get_by_rfc_message_id(parent_msgid)
                    if parent_msg is not None:
                        thread = await thread_repo.get(parent_msg.thread_id)
                        if thread is not None and thread.gmail_thread_id is None:
                            await thread_repo.set_gmail_thread_id(thread, parsed.gmail_thread_id)
                            log.info(
                                "gmail.poller.thread_matched_by_header",
                                thread_id=str(thread.id),
                                gmail_thread_id=parsed.gmail_thread_id,
                                parent_msgid=parent_msgid,
                            )

            if thread is None:
                # Plan B fallback: match by sender email to the prospect's most recent thread.
                # Catches Resend → SES path where Message-ID gets rewritten and chain match fails.
                candidate = await thread_repo.latest_thread_for_prospect_email(parsed.sender)
                if candidate is not None:
                    thread = candidate
                    if thread.gmail_thread_id is None:
                        await thread_repo.set_gmail_thread_id(thread, parsed.gmail_thread_id)
                        log.info(
                            "gmail.poller.thread_matched_by_email",
                            thread_id=str(thread.id),
                            gmail_thread_id=parsed.gmail_thread_id,
                            sender=parsed.sender,
                        )

            if thread is None:
                # Genuinely unmatched — capture as a new prospect/thread.
                prospect_repo = ProspectRepository(session)
                prospect = await prospect_repo.get_or_create(
                    email=parsed.sender, name=parsed.sender_name
                )
                thread = await thread_repo.create(
                    prospect_id=prospect.id,
                    subject=parsed.subject or "(no subject)",
                    gmail_thread_id=parsed.gmail_thread_id,
                    state=ThreadState.AWAITING_REPLY,
                )

            try:
                inbound = await msg_repo.create_inbound(
                    thread_id=thread.id,
                    sender=parsed.sender,
                    recipient=parsed.recipient,
                    subject=parsed.subject,
                    body_text=parsed.body_text,
                    body_raw=parsed.body_raw,
                    gmail_message_id=parsed.gmail_message_id,
                    rfc_message_id=parsed.rfc_message_id,
                )
            except IntegrityError:
                # Race — another iteration ingested first.
                return

            await thread_repo.touch_inbound(thread, datetime.now(timezone.utc))

            await StateEventRepository(session).log(
                thread_id=thread.id,
                event_type=StateEventType.INBOUND_RECEIVED,
                payload={"gmail_message_id": parsed.gmail_message_id, "preview": parsed.body_text[:120]},
                triggered_by_message_id=inbound.id,
            )

        # Hand off to the worker. The agent loop runs there, not in the poller.
        enqueue_agent_turn(thread_id=str(thread.id), message_id=str(inbound.id))


def _extract_added_message_ids(history: dict[str, Any]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for entry in history.get("history", []) or []:
        for added in entry.get("messagesAdded", []) or []:
            mid = added.get("message", {}).get("id")
            if mid and mid not in seen:
                seen.add(mid)
                out.append(mid)
    return out


# Optional convenience — caller can use a sentinel "lookback" to find first historyId
# from the most recent inbox message. We don't currently use it; bootstrap reads profile.
def _recent_lookback_query(days: int) -> str:
    return f"newer_than:{days}d"


__all__ = ["GmailPoller"]


# Module-level helper for tests
def _now_minus(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)
