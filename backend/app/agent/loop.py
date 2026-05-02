"""AgentTurn orchestrator — perception → context → plan → act → persist.

One turn per inbound message. Also handles the initial outreach turn (no inbound).

Wiring:
    - `from_default()` returns a turn pre-wired with real adapters (Resend + Gemini +
      Cal.com or stub). Tests construct AgentTurn directly with fakes.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import actions
from app.agent.event_bus import publish_event_async
from app.agent.llm.base import LLMClient
from app.agent.prompt import build_system_prompt, build_user_prompt
from app.agent.schema import PlanOutput
from app.agent.state_machine import advance_state
from app.agent.summarizer import maybe_refresh_summary
from app.agent.tools import parse_args
from app.calendar.base import CalendarProvider
from app.db.base import session_scope
from app.db.models import Message, NegotiationState, Prospect, Thread
from app.db.repositories import (
    MessageRepository,
    NegotiationStateRepository,
    ProspectRepository,
    StateEventRepository,
    ThreadRepository,
)
from app.domain.enums import Intent, StateEventType, ThreadState, Tool
from app.domain.policies import (
    cancel_intent_should_be_trusted,
    should_walk_away_for_reschedules,
    should_walk_away_for_rounds,
)
from app.email.outbound.base import EmailSender
from app.logging import get_logger
from app.settings import AppConfig, get_app_config, get_settings

log = get_logger(__name__)


# ---------- assembly ----------


def _build_default_calendar() -> CalendarProvider:
    s = get_settings()
    if s.calendar_mode == "calcom":
        from app.calendar.calcom import CalcomCalendarProvider
        return CalcomCalendarProvider()
    from app.calendar.stub import StubCalendarProvider
    return StubCalendarProvider()


def _build_default_llm() -> LLMClient:
    from app.agent.llm.anthropic import AnthropicLLM
    return AnthropicLLM()


def _build_default_sender() -> EmailSender:
    from app.email.outbound.resend_sender import ResendSender
    return ResendSender()


@dataclass
class AgentTurn:
    """Holds the wired adapters for a single agent process. Stateless across turns."""

    llm: LLMClient
    sender: EmailSender
    calendar: CalendarProvider

    @classmethod
    def from_default(cls) -> AgentTurn:
        return cls(
            llm=_build_default_llm(),
            sender=_build_default_sender(),
            calendar=_build_default_calendar(),
        )

    # ---------- entrypoints ----------

    async def initiate_outreach(
        self,
        *,
        prospect_id: UUID,
        gig_subject: str | None = None,
    ) -> UUID:
        """Generate and send the first email to a brand-new prospect. Returns the new thread_id."""

        cfg = get_app_config()
        async with session_scope() as session:
            prospect = await ProspectRepository(session).get(prospect_id)
            if prospect is None:
                raise ValueError(f"Prospect not found: {prospect_id}")

            subject = gig_subject or f"Quick question — {cfg.gig.title}"
            thread = await ThreadRepository(session).create(
                prospect_id=prospect.id,
                subject=subject,
                state=ThreadState.OUTREACH_SENT,
            )
            ns = await NegotiationStateRepository(session).create(
                thread_id=thread.id,
                rate_floor=cfg.negotiation.min_rate,
                rate_ceiling=cfg.negotiation.budget_ceiling,
            )
            await session.flush()

            plan = await self._plan_for_outreach(thread=thread, ns=ns, prospect=prospect, cfg=cfg)
            await self._dispatch_action(
                session=session,
                thread=thread,
                ns=ns,
                prospect=prospect,
                plan=plan,
                cfg=cfg,
                triggered_by_message_id=None,
                is_outreach=True,
            )
            await NegotiationStateRepository(session).increment_rounds(ns)

        return thread.id

    async def run(self, *, thread_id: str, message_id: str) -> None:
        """Run an agent turn against an inbound message. Called by the RQ worker."""

        cfg = get_app_config()
        thread_uuid = UUID(thread_id)
        message_uuid = UUID(message_id)

        async with session_scope() as session:
            thread = await ThreadRepository(session).get(thread_uuid, with_relations=True)
            if thread is None:
                log.warning("agent.turn.thread_missing", thread_id=thread_id)
                return
            inbound = await session.get(Message, message_uuid)
            if inbound is None:
                log.warning("agent.turn.message_missing", message_id=message_id)
                return
            ns = await NegotiationStateRepository(session).get(thread.id)
            if ns is None:
                ns = await NegotiationStateRepository(session).create(
                    thread_id=thread.id,
                    rate_floor=cfg.negotiation.min_rate,
                    rate_ceiling=cfg.negotiation.budget_ceiling,
                )
            prospect = thread.prospect

            available_slots = await self.calendar.list_slots()
            recent_messages = await MessageRepository(session).recent(thread.id, cfg.llm.max_recent_messages)

            plan = await self._plan_for_inbound(
                thread=thread,
                ns=ns,
                inbound=inbound,
                recent_messages=recent_messages,
                available_slots=available_slots,
                cfg=cfg,
            )

            await MessageRepository(session).annotate_intent(
                inbound,
                intent=plan.intent,
                confidence=plan.intent_confidence,
                reasoning=plan.reasoning,
            )

            await StateEventRepository(session).log(
                thread_id=thread.id,
                event_type=StateEventType.INTENT_CLASSIFIED,
                payload={
                    "intent": plan.intent.value,
                    "confidence": plan.intent_confidence,
                    "tool": plan.action.tool.value,
                },
                triggered_by_message_id=inbound.id,
            )

            # Apply the LLM's data-only state updates BEFORE dispatching the action,
            # so the DB reflects the model's recorded commitments even if dispatch fails.
            await self._apply_state_updates(session=session, ns=ns, plan=plan)

            # Hard guard: if the model wants to cancel a booking that isn't there, downgrade
            # to a clarifying send_reply rather than acting destructively.
            plan = self._maybe_downgrade_unsafe_action(plan=plan, ns=ns, cfg=cfg)

            # Hard guard: if we've hit walk-away thresholds, force WALK_AWAY.
            plan = self._maybe_force_walkaway(plan=plan, ns=ns, cfg=cfg)

            await self._dispatch_action(
                session=session,
                thread=thread,
                ns=ns,
                prospect=prospect,
                plan=plan,
                cfg=cfg,
                available_slots=available_slots,
                triggered_by_message_id=inbound.id,
                is_outreach=False,
            )

            # Advance the state machine
            new_state = advance_state(
                current=ThreadState(thread.state),
                tool=plan.action.tool,
                cancellation_count=NegotiationStateRepository.cancellation_count(ns),
            )
            thread.state = new_state.value

            await NegotiationStateRepository(session).increment_rounds(ns)

            await maybe_refresh_summary(
                session=session,
                thread=thread,
                messages=recent_messages + [inbound],
                cfg=cfg,
                llm=self.llm,
            )

        # Publish the high-level event AFTER commit so SSE consumers don't see uncommitted state.
        await publish_event_async(
            event_type=StateEventType.INTENT_CLASSIFIED,
            thread_id=thread_id,
            payload={
                "intent": plan.intent.value,
                "tool": plan.action.tool.value,
                "confidence": plan.intent_confidence,
            },
        )

    # ---------- internal: planning ----------

    async def _plan_for_outreach(
        self,
        *,
        thread: Thread,
        ns: NegotiationState,
        prospect: Prospect,
        cfg: AppConfig,
    ) -> PlanOutput:
        sys_prompt = build_system_prompt(cfg)
        usr_prompt = build_user_prompt(
            cfg=cfg,
            thread=thread,
            prospect=prospect,
            ns=ns,
            recent_messages=[],
            available_slots=[],
            latest_inbound_text=None,
            is_first_outreach=True,
        )
        return await self.llm.plan(
            system_prompt=sys_prompt,
            user_prompt=usr_prompt,
            temperature=cfg.llm.temperature,
            max_output_tokens=cfg.llm.max_response_tokens,
        )

    async def _plan_for_inbound(
        self,
        *,
        thread: Thread,
        ns: NegotiationState,
        inbound: Message,
        recent_messages: list[Message],
        available_slots,
        cfg: AppConfig,
    ) -> PlanOutput:
        sys_prompt = build_system_prompt(cfg)
        usr_prompt = build_user_prompt(
            cfg=cfg,
            thread=thread,
            prospect=thread.prospect,
            ns=ns,
            recent_messages=recent_messages,
            available_slots=available_slots,
            latest_inbound_text=inbound.body_text,
            is_first_outreach=False,
        )
        return await self.llm.plan(
            system_prompt=sys_prompt,
            user_prompt=usr_prompt,
            temperature=cfg.llm.temperature,
            max_output_tokens=cfg.llm.max_response_tokens,
        )

    # ---------- internal: state-update application ----------

    async def _apply_state_updates(
        self, *, session: AsyncSession, ns: NegotiationState, plan: PlanOutput
    ) -> None:
        repo = NegotiationStateRepository(session)
        upd = plan.state_updates
        if upd.commit_rate is not None:
            await repo.commit_rate(ns, upd.commit_rate)
        if upd.scope_summary is not None:
            await repo.set_scope(ns, upd.scope_summary)
        if upd.last_rate_from_prospect is not None:
            await repo.update_prospect_rate(ns, upd.last_rate_from_prospect)
        # set_slots_offered / set_slot_booked are handled in the matching action handler.

    # ---------- internal: safety guards ----------

    def _maybe_downgrade_unsafe_action(
        self, *, plan: PlanOutput, ns: NegotiationState, cfg: AppConfig
    ) -> PlanOutput:
        """If the model picks CANCEL_BOOKING but we shouldn't trust it, downgrade to a clarifying send_reply.

        See domain/policies.cancel_intent_should_be_trusted for the full rule.
        """
        if plan.action.tool != Tool.CANCEL_BOOKING:
            return plan
        if cancel_intent_should_be_trusted(plan.intent, plan.intent_confidence, ns, cfg):
            return plan

        log.info(
            "agent.cancel.downgraded",
            confidence=plan.intent_confidence,
            slot_booked=ns.slot_booked,
        )
        # Replace with a clarifying reply
        clarifier = (
            "Just to make sure I read that right — did you want to keep our scheduled call, "
            "move it to a different time, or cancel it? Happy to adjust either way."
        )
        from app.agent.schema import Action

        return PlanOutput(
            intent=Intent.OBJECTING,
            intent_confidence=plan.intent_confidence,
            reasoning="Downgraded ambiguous cancel to clarifier.",
            action=Action(tool=Tool.SEND_REPLY, args={"body": clarifier}),
            state_updates=plan.state_updates,
        )

    def _maybe_force_walkaway(
        self, *, plan: PlanOutput, ns: NegotiationState, cfg: AppConfig
    ) -> PlanOutput:
        """Hard caps: round limit or reschedule limit triggers a forced walk-away."""
        if plan.action.tool == Tool.WALK_AWAY:
            return plan

        force_reason = None
        if should_walk_away_for_reschedules(ns, cfg):
            force_reason = (
                f"Reached the maximum of {cfg.negotiation.max_reschedules} cancellations "
                "— politely closing the loop."
            )
        elif should_walk_away_for_rounds(ns, cfg):
            force_reason = (
                f"Reached the round-limit ({cfg.negotiation.walk_away_threshold}) without progress."
            )
        if not force_reason:
            return plan

        from app.agent.schema import Action

        body = (
            "Totally understand — let's not keep bouncing this around. "
            "Happy to revisit if your schedule frees up later in the quarter; "
            "wishing you the best in the meantime."
        )
        log.info("agent.force_walk_away", reason=force_reason)
        return PlanOutput(
            intent=plan.intent,
            intent_confidence=plan.intent_confidence,
            reasoning=force_reason,
            action=Action(tool=Tool.WALK_AWAY, args={"body": body, "reason": force_reason}),
            state_updates=plan.state_updates,
        )

    # ---------- internal: action dispatch ----------

    async def _dispatch_action(
        self,
        *,
        session: AsyncSession,
        thread: Thread,
        ns: NegotiationState,
        prospect: Prospect,
        plan: PlanOutput,
        cfg: AppConfig,
        triggered_by_message_id: UUID | None,
        is_outreach: bool,
        available_slots=None,
    ) -> None:
        s = get_settings()
        sender_address = s.resend_from_email
        recipient = prospect.email

        tool = plan.action.tool
        args = parse_args(tool, plan.action.args)

        if tool == Tool.SEND_REPLY:
            await actions.handle_send_reply(
                session=session,
                thread=thread,
                ns=ns,
                args=args,  # type: ignore[arg-type]
                sender_address=sender_address,
                recipient_address=recipient,
                sender=self.sender,
                cfg=cfg,
                triggered_by_message_id=triggered_by_message_id,
            )
            if is_outreach:
                # Tag this initial event distinctly.
                await StateEventRepository(session).log(
                    thread_id=thread.id,
                    event_type=StateEventType.OUTREACH_SENT,
                    payload={"to": recipient},
                )

        elif tool == Tool.PROPOSE_SLOTS:
            slots = available_slots if available_slots is not None else await self.calendar.list_slots()
            await actions.handle_propose_slots(
                session=session,
                thread=thread,
                ns=ns,
                args=args,  # type: ignore[arg-type]
                available_slots=slots,
                sender_address=sender_address,
                recipient_address=recipient,
                sender=self.sender,
                cfg=cfg,
                triggered_by_message_id=triggered_by_message_id,
            )

        elif tool == Tool.BOOK_SLOT:
            slots = available_slots if available_slots is not None else await self.calendar.list_slots()
            await actions.handle_book_slot(
                session=session,
                thread=thread,
                ns=ns,
                args=args,  # type: ignore[arg-type]
                available_slots=slots,
                sender_address=sender_address,
                recipient_address=recipient,
                sender=self.sender,
                calendar=self.calendar,
                attendee_name=prospect.name,
                cfg=cfg,
                triggered_by_message_id=triggered_by_message_id,
            )

        elif tool == Tool.CANCEL_BOOKING:
            await actions.handle_cancel_booking(
                session=session,
                thread=thread,
                ns=ns,
                args=args,  # type: ignore[arg-type]
                sender_address=sender_address,
                recipient_address=recipient,
                sender=self.sender,
                calendar=self.calendar,
                cfg=cfg,
                triggered_by_message_id=triggered_by_message_id,
            )

        elif tool == Tool.WALK_AWAY:
            await actions.handle_walk_away(
                session=session,
                thread=thread,
                ns=ns,
                args=args,  # type: ignore[arg-type]
                sender_address=sender_address,
                recipient_address=recipient,
                sender=self.sender,
                cfg=cfg,
                triggered_by_message_id=triggered_by_message_id,
            )

        elif tool == Tool.NO_OP:
            await actions.handle_no_op(
                session=session,
                thread=thread,
                args=args,  # type: ignore[arg-type]
                triggered_by_message_id=triggered_by_message_id,
            )
