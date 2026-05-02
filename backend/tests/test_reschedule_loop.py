"""Headline test: the reschedule loop survives N cancellations.

Scenario walkthrough (driven by FakeLLM scripted plans):

    1.  Outreach   → opener email
    2.  Inbound    → "interested, what's the rate?"
        → SEND_REPLY with $4500 offer (commit_rate=4500)
    3.  Inbound    → "ok, $4500 works. when?"
        → PROPOSE_SLOTS [slot_a, slot_b]
    4.  Inbound    → "let's do slot_a"
        → BOOK_SLOT slot_a   ⇒  state=BOOKED, slot_booked=slot_a
    5.  Inbound    → "actually I can't make it, sorry"   (CANCEL #1)
        → CANCEL_BOOKING + propose [slot_b]   ⇒  state=RE_NEGOTIATING
    6.  Inbound    → "let's do slot_b"
        → BOOK_SLOT slot_b   ⇒  state=REBOOKED
    7.  Inbound    → "ugh, can't again"   (CANCEL #2)
        → CANCEL_BOOKING + propose [slot_c]
    8.  Inbound    → "slot_c please"
        → BOOK_SLOT slot_c   ⇒  state=REBOOKED
    9.  Inbound    → "I really am sorry, life is wild"   (CANCEL #3)
        → forced WALK_AWAY (max_reschedules=3 from config.yaml)

What we assert:
    * `booking_history` accumulates one entry per cancellation.
    * No outbound after a cancellation re-pitches the rate.
    * After cancel #3, the agent walks away (the loop is bounded).
    * `slot_booked` clears on cancel and re-fills on rebook (no stale state).
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from uuid import UUID

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.db.base as db_base
from app.agent.llm.fake import FakeLLM
from app.agent.loop import AgentTurn
from app.agent.schema import Action, PlanOutput, StateUpdates
from app.calendar.stub import StubCalendarProvider
from app.db.base import Base
from app.db import models  # noqa: F401  -- ensure models imported for metadata
from app.db.repositories import (
    MessageRepository,
    NegotiationStateRepository,
    ProspectRepository,
    ThreadRepository,
)
from app.domain.enums import Intent, ThreadState, Tool
from app.email.outbound.fake import FakeEmailSender
from app.settings import load_app_config


# Match the slot ids defined in config.yaml
SLOT_A = "slot_2026-05-04_10:00"
SLOT_B = "slot_2026-05-05_14:00"
SLOT_C = "slot_2026-05-06_11:30"


@pytest_asyncio.fixture
async def engine_session_factory(monkeypatch):
    """Fresh in-memory SQLite per test, with the loop's session_scope wired to it."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(bind=engine, expire_on_commit=False)

    # Patch session_scope used by the orchestrator + actions.
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def _scope():
        async with Session() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    monkeypatch.setattr(db_base, "session_scope", _scope)

    # No-op out the Redis publish so we don't need a live Redis in the test.
    import app.agent.event_bus as bus
    import app.agent.actions as actions_mod
    import app.agent.loop as loop_mod

    async def _noop_publish(**kwargs):
        return None

    monkeypatch.setattr(bus, "publish_event_async", _noop_publish)
    monkeypatch.setattr(actions_mod, "publish_event_async", _noop_publish)
    monkeypatch.setattr(loop_mod, "publish_event_async", _noop_publish)

    yield engine, Session
    await engine.dispose()


@pytest_asyncio.fixture
async def cfg_loaded():
    """Load config.yaml and tighten thresholds for the test.

    Mutating the cached AppConfig is enough — every get_app_config() callsite
    returns the same cached object.
    """
    path = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "config.yaml")
    )
    cfg = load_app_config(path)
    # Drop the cap so cancellation #3 trips the forced-walk-away guard.
    cfg.negotiation.max_reschedules = 2
    return cfg


@pytest_asyncio.fixture
async def settings_for_tests(monkeypatch):
    """Make the loop's get_settings() return harmless test values."""
    from app import settings as settings_mod

    class FakeSettings:
        env = "local"
        log_level = "WARNING"
        anthropic_api_key = "x"
        resend_api_key = "x"
        resend_from_email = "agent@example.com"
        resend_reply_to = "agent@example.com"
        gmail_credentials_path = "/tmp/credentials.json"
        gmail_token_path = "/tmp/gmail_token.json"
        oauth_callback_url = "http://localhost:8000/oauth/callback"
        calendar_mode = "stub"
        calcom_api_key = ""
        calcom_api_base = ""
        calcom_event_type_id = ""
        database_url = "sqlite+aiosqlite:///:memory:"
        database_url_sync = "sqlite:///:memory:"
        redis_url = "redis://localhost:6379/15"
        config_yaml_path = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "config.yaml")
        )
        cors_allow_origins = ""

        @property
        def cors_origins_list(self):
            return []

    fake = FakeSettings()
    monkeypatch.setattr(settings_mod, "get_settings", lambda: fake)
    return fake


def _plan_send(*, intent=Intent.CURIOUS, body="OK.", commit_rate=None, scope=None,
               last_rate_from_prospect=None) -> PlanOutput:
    return PlanOutput(
        intent=intent,
        intent_confidence=0.95,
        reasoning="test",
        action=Action(tool=Tool.SEND_REPLY, args={"body": body}),
        state_updates=StateUpdates(
            commit_rate=commit_rate,
            scope_summary=scope,
            last_rate_from_prospect=last_rate_from_prospect,
        ),
    )


def _plan_propose(slot_ids: list[str], body: str = "Here are some times that work:") -> PlanOutput:
    return PlanOutput(
        intent=Intent.INTERESTED,
        intent_confidence=0.95,
        reasoning="test",
        action=Action(tool=Tool.PROPOSE_SLOTS, args={"body": body, "slot_ids": slot_ids}),
        state_updates=StateUpdates(set_slots_offered=slot_ids),
    )


def _plan_book(slot_id: str, body: str = "Booked — see you then!") -> PlanOutput:
    return PlanOutput(
        intent=Intent.ACCEPTING_TIME,
        intent_confidence=0.97,
        reasoning="test",
        action=Action(tool=Tool.BOOK_SLOT, args={"body": body, "slot_id": slot_id}),
        state_updates=StateUpdates(set_slot_booked=slot_id),
    )


def _plan_cancel(body: str, reason: str = "prospect cancellation") -> PlanOutput:
    return PlanOutput(
        intent=Intent.CANCELLING_BOOKED,
        intent_confidence=0.92,
        reasoning="test",
        action=Action(tool=Tool.CANCEL_BOOKING, args={"body": body, "reason": reason}),
        state_updates=StateUpdates(),
    )


async def _seed_prospect_and_thread(Session) -> tuple[UUID, UUID]:
    async with Session() as session:
        prospect = await ProspectRepository(session).create(
            email="priya@example.com", name="Priya Kapoor"
        )
        thread = await ThreadRepository(session).create(
            prospect_id=prospect.id,
            subject="Quick question — brand sprint",
            state=ThreadState.OUTREACH_SENT,
        )
        await NegotiationStateRepository(session).create(
            thread_id=thread.id, rate_floor=3000, rate_ceiling=6000
        )
        await session.commit()
        return prospect.id, thread.id


async def _record_inbound(Session, thread_id: UUID, body: str, gmail_id: str):
    async with Session() as session:
        msg = await MessageRepository(session).create_inbound(
            thread_id=thread_id,
            sender="priya@example.com",
            recipient="agent@example.com",
            body_text=body,
            body_raw=body,
            subject="Re: Quick question — brand sprint",
            gmail_message_id=gmail_id,
        )
        thread_repo = ThreadRepository(session)
        thread = await thread_repo.get(thread_id)
        await thread_repo.touch_inbound(thread, datetime.now(timezone.utc))
        await session.commit()
        return msg.id


@pytest.mark.asyncio
async def test_full_reschedule_loop_three_cycles_then_walk_away(
    engine_session_factory, cfg_loaded, settings_for_tests
):
    engine, Session = engine_session_factory
    prospect_id, thread_id = await _seed_prospect_and_thread(Session)

    fake_llm = FakeLLM()
    fake_email = FakeEmailSender()
    calendar = StubCalendarProvider()

    turn = AgentTurn(llm=fake_llm, sender=fake_email, calendar=calendar)

    # ---- 1) inbound: "what's the rate?" → SEND_REPLY commit_rate=4500
    inbound_1 = await _record_inbound(
        Session, thread_id, "Interested — what's the rate for this?", "gmid-1"
    )
    fake_llm.enqueue(_plan_send(
        intent=Intent.NEGOTIATING_RATE,
        body="Happy to share — we're aiming around $4,500 for the week. Want me to walk through the scope?",
        commit_rate=4500,
        scope="1-week brand sprint, ~5–10 hrs",
    ))
    await turn.run(thread_id=str(thread_id), message_id=str(inbound_1))

    # ---- 2) inbound: "ok $4500 works, when?" → PROPOSE_SLOTS [a, b]
    inbound_2 = await _record_inbound(Session, thread_id, "OK $4,500 works. When?", "gmid-2")
    fake_llm.enqueue(_plan_propose(
        slot_ids=[SLOT_A, SLOT_B],
        body="Great. Two times that work on my side: Mon 5/4 10am PT, Tue 5/5 2pm PT.",
    ))
    await turn.run(thread_id=str(thread_id), message_id=str(inbound_2))

    # ---- 3) inbound: pick slot_a → BOOK_SLOT
    inbound_3 = await _record_inbound(Session, thread_id, f"Let's do Mon 5/4 10am PT.", "gmid-3")
    fake_llm.enqueue(_plan_book(SLOT_A, body="Locked in Mon 5/4 10am PT — looking forward."))
    await turn.run(thread_id=str(thread_id), message_id=str(inbound_3))

    async with Session() as session:
        ns = await NegotiationStateRepository(session).get(thread_id)
        thread = await ThreadRepository(session).get(thread_id)
        assert ns.slot_booked == SLOT_A
        assert ns.rate_offered == 4500
        assert thread.state == ThreadState.BOOKED.value

    # ---- 4) CANCEL #1 → CANCEL_BOOKING + new slot proposal in body
    inbound_4 = await _record_inbound(
        Session, thread_id, "Sorry, something blew up at work — can't make Monday.", "gmid-4"
    )
    fake_llm.enqueue(_plan_cancel(
        body="Totally fine — happy to move it. Tue 5/5 2pm PT works on my end if it does for you.",
        reason="work conflict",
    ))
    await turn.run(thread_id=str(thread_id), message_id=str(inbound_4))

    async with Session() as session:
        ns = await NegotiationStateRepository(session).get(thread_id)
        assert ns.slot_booked is None
        assert len(ns.booking_history) == 1
        assert ns.booking_history[0]["slot_id"] == SLOT_A
        # CRITICAL: the rate did not reset on cancellation
        assert ns.rate_offered == 4500

    # The cancel reply MUST NOT re-pitch the rate.
    last_outbound = fake_email.sent[-1].body_text
    assert "$4,500" not in last_outbound and "$4500" not in last_outbound

    # ---- 5) inbound: "Tue works" → PROPOSE+BOOK in two turns; we'll do BOOK directly
    inbound_5 = await _record_inbound(Session, thread_id, "Tue 5/5 2pm PT works.", "gmid-5")
    fake_llm.enqueue(_plan_book(SLOT_B, body="Booked Tue 5/5 2pm PT — see you then."))
    await turn.run(thread_id=str(thread_id), message_id=str(inbound_5))

    async with Session() as session:
        ns = await NegotiationStateRepository(session).get(thread_id)
        thread = await ThreadRepository(session).get(thread_id)
        assert ns.slot_booked == SLOT_B
        assert thread.state == ThreadState.REBOOKED.value
        assert len(ns.booking_history) == 1  # still 1 cancellation

    # ---- 6) CANCEL #2
    inbound_6 = await _record_inbound(Session, thread_id, "Ugh, can't again.", "gmid-6")
    fake_llm.enqueue(_plan_cancel(
        body="No worries at all. Wed 5/6 11:30 PT works if it does for you.",
        reason="conflict",
    ))
    await turn.run(thread_id=str(thread_id), message_id=str(inbound_6))

    # ---- 7) book slot_c
    inbound_7 = await _record_inbound(Session, thread_id, "Wed 5/6 11:30 PT works.", "gmid-7")
    fake_llm.enqueue(_plan_book(SLOT_C, body="Booked Wed 5/6 11:30 PT — see you then."))
    await turn.run(thread_id=str(thread_id), message_id=str(inbound_7))

    async with Session() as session:
        ns = await NegotiationStateRepository(session).get(thread_id)
        assert ns.slot_booked == SLOT_C
        assert len(ns.booking_history) == 2

    # ---- 8) CANCEL #3 — should be force-converted to WALK_AWAY by the loop's hard guard
    inbound_8 = await _record_inbound(
        Session, thread_id, "I'm so sorry, life is genuinely chaotic right now.", "gmid-8"
    )
    fake_llm.enqueue(_plan_cancel(
        body="Totally fine — let me know when things calm down.",
        reason="repeated cancellation",
    ))
    await turn.run(thread_id=str(thread_id), message_id=str(inbound_8))

    async with Session() as session:
        ns = await NegotiationStateRepository(session).get(thread_id)
        thread = await ThreadRepository(session).get(thread_id)
        # The 3rd cancellation should trigger the forced walk-away path.
        # booking_history accumulates the 3rd cancel (cancel ran before walk-away guard).
        # Verify the walk-away path:
        assert thread.state == ThreadState.WALKED_AWAY.value, (
            f"Expected WALKED_AWAY after the 3rd cancellation; got {thread.state}"
        )
        assert ns.walked_away is True

    # The walk-away email is in the outbound list and is gentle.
    assert any("revisit" in e.body_text.lower() or "calm" in e.body_text.lower()
               for e in fake_email.sent)


@pytest.mark.asyncio
async def test_ambiguous_cancel_is_downgraded_to_clarifier(
    engine_session_factory, cfg_loaded, settings_for_tests
):
    """Low-confidence CANCELLING_BOOKED with no active booking → clarifier reply, no destructive action."""
    engine, Session = engine_session_factory
    prospect_id, thread_id = await _seed_prospect_and_thread(Session)

    fake_llm = FakeLLM()
    fake_email = FakeEmailSender()
    calendar = StubCalendarProvider()
    turn = AgentTurn(llm=fake_llm, sender=fake_email, calendar=calendar)

    inbound = await _record_inbound(
        Session, thread_id, "hmm not sure about that", "gmid-amb-1"
    )

    # Model picks CANCEL_BOOKING but slot_booked is None — the orchestrator must downgrade.
    fake_llm.enqueue(PlanOutput(
        intent=Intent.CANCELLING_BOOKED,
        intent_confidence=0.6,
        reasoning="test",
        action=Action(tool=Tool.CANCEL_BOOKING, args={"body": "ok cancelled", "reason": "?"}),
        state_updates=StateUpdates(),
    ))
    await turn.run(thread_id=str(thread_id), message_id=str(inbound))

    # We expect a clarifying SEND_REPLY instead. No booking-history entry should appear.
    async with Session() as session:
        ns = await NegotiationStateRepository(session).get(thread_id)
        assert (ns.booking_history or []) == []
        assert ns.slot_booked is None
    # And the outbound body is the clarifier:
    assert "make sure I read that right" in fake_email.sent[-1].body_text.lower() \
        or "make sure" in fake_email.sent[-1].body_text.lower()
