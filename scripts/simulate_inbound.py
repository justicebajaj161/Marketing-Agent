"""Inject a fake inbound email into a thread so the agent loop fires offline.

Useful for the demo when you don't want to fire up a real Gmail inbox. The script:
    1. Picks a thread by id (or finds the most recent one if --thread is omitted).
    2. Persists a Message row as if it had been ingested by the poller.
    3. Enqueues an agent-turn job onto Redis.

Usage (inside the api container):
    python -m scripts.simulate_inbound --body "Sounds great, $4500 works. when?"
    python -m scripts.simulate_inbound --thread <UUID> --body "actually I can't make Tuesday"
"""

from __future__ import annotations

import argparse
import asyncio
import uuid
from datetime import datetime, timezone

from app.db.base import session_scope
from app.db.repositories import (
    MessageRepository,
    ProspectRepository,
    ThreadRepository,
)
from app.logging import configure_logging, get_logger
from app.settings import get_settings
from app.workers.queue import enqueue_agent_turn

log = get_logger(__name__)


async def main(thread_id: str | None, body: str, sender_email: str | None) -> None:
    s = get_settings()
    configure_logging(env=s.env, log_level=s.log_level)

    async with session_scope() as session:
        thread_repo = ThreadRepository(session)
        if thread_id:
            from uuid import UUID
            thread = await thread_repo.get(UUID(thread_id), with_relations=True)
            if thread is None:
                raise SystemExit(f"Thread not found: {thread_id}")
        else:
            threads = await thread_repo.list_all()
            if not threads:
                raise SystemExit("No threads in DB. Create one with /api/prospects + outreach first.")
            thread = threads[0]

        prospect = thread.prospect
        sender = sender_email or prospect.email

        gmail_id = f"sim-{uuid.uuid4().hex[:16]}"
        msg = await MessageRepository(session).create_inbound(
            thread_id=thread.id,
            sender=sender,
            recipient=s.resend_from_email,
            body_text=body,
            body_raw=body,
            subject=thread.subject,
            gmail_message_id=gmail_id,
        )
        await thread_repo.touch_inbound(thread, datetime.now(timezone.utc))
        await session.commit()
        log.info("simulate.inbound.persisted", thread_id=str(thread.id), message_id=str(msg.id))

    enqueue_agent_turn(thread_id=str(thread.id), message_id=str(msg.id))
    log.info("simulate.inbound.enqueued", thread_id=str(thread.id))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--thread", help="Thread UUID. Defaults to the most recent.")
    parser.add_argument("--body", required=True, help="Message body.")
    parser.add_argument("--from", dest="sender", help="Sender email (defaults to the thread's prospect).")
    args = parser.parse_args()
    asyncio.run(main(args.thread, args.body, args.sender))
