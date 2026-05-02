"""Tool handlers — the *act* phase of the perception → plan → act → persist cycle.

Every handler is responsible for:
    1. Validating preconditions (the LLM may have asked for something illegal).
    2. Running side effects (email send, calendar book/cancel) idempotently.
    3. Mutating NegotiationState through the repository (no direct field-poking).
    4. Persisting an outbound Message.
    5. Logging a StateEvent (audit + SSE source).
    6. Publishing the event to Redis so the dashboard sees it live.

Handlers are explicitly sequenced — DB write first inside the same session, then
external side effects, then commit. The flush between steps lets us roll back if
the email or calendar call fails (avoiding "we marked it booked but never told them").
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.event_bus import publish_event_async
from app.agent.tools import (
    BookSlotArgs,
    CancelBookingArgs,
    NoOpArgs,
    ProposeSlotsArgs,
    SendReplyArgs,
    WalkAwayArgs,
)
from app.calendar.base import CalendarProvider, Slot
from app.db.models import Booking, Message, NegotiationState, Thread
from app.db.repositories import (
    BookingRepository,
    MessageRepository,
    NegotiationStateRepository,
    StateEventRepository,
    ThreadRepository,
)
from app.domain.enums import StateEventType, ThreadState
from app.email.outbound.base import EmailSender
from app.logging import get_logger
from app.settings import AppConfig

log = get_logger(__name__)


# ---------- shared helpers ----------


def _outbound_subject(thread: Thread, override: str | None) -> str:
    if override:
        return override
    if thread.subject and thread.subject.lower().startswith("re:"):
        return thread.subject
    return f"Re: {thread.subject}" if thread.subject else "Re: (our gig)"


async def _send_and_persist_email(
    *,
    session: AsyncSession,
    thread: Thread,
    sender_address: str,
    recipient_address: str,
    subject: str,
    body: str,
    sender: EmailSender,
    cfg: AppConfig,
    event_type: StateEventType,
    extra_payload: dict | None = None,
    triggered_by_message_id: UUID | None = None,
) -> Message:
    """Send via EmailSender, persist Message + StateEvent, publish SSE event.
    Caller commits the outer transaction.
    """

    msg_repo = MessageRepository(session)

    rfc_message_id = f"<{uuid4()}@autoemail.local>"
    in_reply_to = await msg_repo.latest_inbound_rfc_message_id(thread.id)
    references = in_reply_to  # v1: chain just the immediate parent

    sent = await sender.send(
        to=recipient_address,
        subject=subject,
        body_text=body,
        reply_to=cfg.email.reply_to,
        message_id=rfc_message_id,
        in_reply_to=in_reply_to,
        references=references,
    )

    msg = await msg_repo.create_outbound(
        thread_id=thread.id,
        sender=sender_address,
        recipient=recipient_address,
        subject=subject,
        body_text=body,
        resend_message_id=sent.provider_message_id,
        rfc_message_id=rfc_message_id,
    )

    await ThreadRepository(session).touch_outbound(thread, datetime.now(timezone.utc))

    payload = {"subject": subject, "preview": body[:140], "to": recipient_address}
    if extra_payload:
        payload.update(extra_payload)

    await StateEventRepository(session).log(
        thread_id=thread.id,
        event_type=event_type,
        payload=payload,
        triggered_by_message_id=triggered_by_message_id,
    )
    # Defer the Redis publish until after the surrounding session commits.
    return msg


async def _record_state_event(
    *,
    session: AsyncSession,
    thread_id: UUID | None,
    event_type: StateEventType,
    payload: dict,
    triggered_by_message_id: UUID | None = None,
) -> None:
    await StateEventRepository(session).log(
        thread_id=thread_id,
        event_type=event_type,
        payload=payload,
        triggered_by_message_id=triggered_by_message_id,
    )


async def _publish(event_type: StateEventType, thread_id: UUID | None, payload: dict) -> None:
    await publish_event_async(
        event_type=event_type,
        thread_id=str(thread_id) if thread_id else None,
        payload=payload,
    )


# ---------- handlers ----------


async def handle_send_reply(
    *,
    session: AsyncSession,
    thread: Thread,
    ns: NegotiationState,
    args: SendReplyArgs,
    sender_address: str,
    recipient_address: str,
    sender: EmailSender,
    cfg: AppConfig,
    triggered_by_message_id: UUID | None,
) -> None:
    subject = _outbound_subject(thread, args.subject)
    msg = await _send_and_persist_email(
        session=session,
        thread=thread,
        sender_address=sender_address,
        recipient_address=recipient_address,
        subject=subject,
        body=args.body,
        sender=sender,
        cfg=cfg,
        event_type=StateEventType.REPLY_SENT,
        triggered_by_message_id=triggered_by_message_id,
    )
    log.info("agent.send_reply", thread_id=str(thread.id), msg_id=str(msg.id))


async def handle_propose_slots(
    *,
    session: AsyncSession,
    thread: Thread,
    ns: NegotiationState,
    args: ProposeSlotsArgs,
    available_slots: list[Slot],
    sender_address: str,
    recipient_address: str,
    sender: EmailSender,
    cfg: AppConfig,
    triggered_by_message_id: UUID | None,
) -> None:
    valid_ids = {s.id for s in available_slots}
    chosen = [sid for sid in args.slot_ids if sid in valid_ids]
    if not chosen:
        # The model picked slot ids that aren't available — degrade to send_reply.
        log.warning(
            "agent.propose_slots.invalid_ids",
            thread_id=str(thread.id),
            requested=args.slot_ids,
            available=list(valid_ids),
        )
        chosen = [s.id for s in available_slots[:3]]

    await NegotiationStateRepository(session).set_slots_offered(ns, chosen)

    subject = _outbound_subject(thread, None)
    await _send_and_persist_email(
        session=session,
        thread=thread,
        sender_address=sender_address,
        recipient_address=recipient_address,
        subject=subject,
        body=args.body,
        sender=sender,
        cfg=cfg,
        event_type=StateEventType.SLOTS_PROPOSED,
        extra_payload={"slot_ids": chosen},
        triggered_by_message_id=triggered_by_message_id,
    )
    log.info("agent.propose_slots", thread_id=str(thread.id), slots=chosen)


async def handle_book_slot(
    *,
    session: AsyncSession,
    thread: Thread,
    ns: NegotiationState,
    args: BookSlotArgs,
    available_slots: list[Slot],
    sender_address: str,
    recipient_address: str,
    sender: EmailSender,
    calendar: CalendarProvider,
    attendee_name: str | None,
    cfg: AppConfig,
    triggered_by_message_id: UUID | None,
) -> Booking | None:
    target = next((s for s in available_slots if s.id == args.slot_id), None)
    if target is None:
        log.warning("agent.book_slot.unavailable", thread_id=str(thread.id), requested=args.slot_id)
        # Fallback: send a graceful reply with the real available slots so the
        # prospect is never ghosted when the LLM hallucinates a slot_id.
        first_name = (attendee_name or "").strip().split(" ")[0] if attendee_name else ""
        greeting = f"Hi {first_name}," if first_name else "Hey,"
        slot_lines = "\n".join(
            f"  • {s.label or s.start.isoformat(timespec='minutes')}"
            for s in available_slots[:4]
        ) or "  • (let me know what windows work for you and I'll grab one)"
        fallback_body = (
            f"{greeting} that exact time isn't on my calendar — sorry for the back-and-forth. "
            f"Here are some windows that do work:\n\n{slot_lines}\n\n"
            f"Which one suits you?\n\n{cfg.agent.signature}"
        )
        await _send_and_persist_email(
            session=session,
            thread=thread,
            sender_address=sender_address,
            recipient_address=recipient_address,
            subject=_outbound_subject(thread, None),
            body=fallback_body,
            sender=sender,
            cfg=cfg,
            event_type=StateEventType.REPLY_SENT,
            extra_payload={"book_fallback": True, "requested_slot_id": args.slot_id},
            triggered_by_message_id=triggered_by_message_id,
        )
        return None

    cal_booking = await calendar.book(
        slot_id=args.slot_id,
        attendee_email=recipient_address,
        attendee_name=attendee_name,
    )

    booking = await BookingRepository(session).create_active(
        thread_id=thread.id,
        slot_id=args.slot_id,
        slot_start_iso=cal_booking.slot_start_iso
        if isinstance(cal_booking.slot_start_iso, str)
        else cal_booking.slot_start_iso.isoformat(),
        calcom_booking_id=cal_booking.provider_id,
        calcom_booking_uid=cal_booking.provider_uid,
    )
    await NegotiationStateRepository(session).book_slot(ns, args.slot_id)

    subject = _outbound_subject(thread, None)
    await _send_and_persist_email(
        session=session,
        thread=thread,
        sender_address=sender_address,
        recipient_address=recipient_address,
        subject=subject,
        body=args.body,
        sender=sender,
        cfg=cfg,
        event_type=StateEventType.SLOT_BOOKED,
        extra_payload={"slot_id": args.slot_id, "booking_id": str(booking.id)},
        triggered_by_message_id=triggered_by_message_id,
    )
    log.info("agent.book_slot", thread_id=str(thread.id), slot_id=args.slot_id)
    return booking


async def handle_cancel_booking(
    *,
    session: AsyncSession,
    thread: Thread,
    ns: NegotiationState,
    args: CancelBookingArgs,
    sender_address: str,
    recipient_address: str,
    sender: EmailSender,
    calendar: CalendarProvider,
    cfg: AppConfig,
    triggered_by_message_id: UUID | None,
) -> None:
    """The reschedule loop pivot.

    Order of operations:
        1. Tell the calendar to cancel (best-effort — log on failure but don't abort
           since the in-DB intent is to cancel either way).
        2. Mark the Booking row cancelled.
        3. NegotiationState: append to booking_history, clear slot_booked + slots_offered.
        4. Send the acknowledgment email (often containing fresh slot proposals).
        5. Log + publish StateEvent("slot_cancelled") with full payload.

    We deliberately do NOT clear rate_offered or scope_summary — those persist so
    the next turn can pick up without re-pitching.
    """

    booking_repo = BookingRepository(session)
    active = await booking_repo.get_active(thread.id)
    if active is not None:
        try:
            await calendar.cancel(
                provider_id=active.calcom_booking_id,
                provider_uid=active.calcom_booking_uid,
                reason=args.reason,
            )
        except Exception as e:  # noqa: BLE001
            log.warning(
                "agent.cancel_booking.calendar_failed",
                thread_id=str(thread.id),
                booking_id=str(active.id),
                error=str(e),
            )
        await booking_repo.cancel(active, reason=args.reason)

    cancelled_slot = await NegotiationStateRepository(session).cancel_booking(ns, reason=args.reason)

    subject = _outbound_subject(thread, None)
    await _send_and_persist_email(
        session=session,
        thread=thread,
        sender_address=sender_address,
        recipient_address=recipient_address,
        subject=subject,
        body=args.body,
        sender=sender,
        cfg=cfg,
        event_type=StateEventType.SLOT_CANCELLED,
        extra_payload={
            "slot_id": cancelled_slot,
            "reason": args.reason,
            "cancellation_count": len(ns.booking_history or []),
        },
        triggered_by_message_id=triggered_by_message_id,
    )
    log.info(
        "agent.cancel_booking",
        thread_id=str(thread.id),
        slot_id=cancelled_slot,
        cancellation_count=len(ns.booking_history or []),
    )


async def handle_walk_away(
    *,
    session: AsyncSession,
    thread: Thread,
    ns: NegotiationState,
    args: WalkAwayArgs,
    sender_address: str,
    recipient_address: str,
    sender: EmailSender,
    cfg: AppConfig,
    triggered_by_message_id: UUID | None,
) -> None:
    await NegotiationStateRepository(session).mark_walked_away(ns)
    subject = _outbound_subject(thread, None)
    await _send_and_persist_email(
        session=session,
        thread=thread,
        sender_address=sender_address,
        recipient_address=recipient_address,
        subject=subject,
        body=args.body,
        sender=sender,
        cfg=cfg,
        event_type=StateEventType.WALKED_AWAY,
        extra_payload={"reason": args.reason},
        triggered_by_message_id=triggered_by_message_id,
    )
    log.info("agent.walk_away", thread_id=str(thread.id), reason=args.reason)


async def handle_no_op(
    *,
    session: AsyncSession,
    thread: Thread,
    args: NoOpArgs,
    triggered_by_message_id: UUID | None,
) -> None:
    await _record_state_event(
        session=session,
        thread_id=thread.id,
        event_type=StateEventType.AMBIGUOUS_HANDLED,
        payload={"reason": args.reason},
        triggered_by_message_id=triggered_by_message_id,
    )
    log.info("agent.no_op", thread_id=str(thread.id), reason=args.reason)


__all__ = [
    "handle_send_reply",
    "handle_propose_slots",
    "handle_book_slot",
    "handle_cancel_booking",
    "handle_walk_away",
    "handle_no_op",
]
