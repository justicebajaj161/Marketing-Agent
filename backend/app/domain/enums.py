"""Domain enums shared across persistence, agent, and API layers."""

from __future__ import annotations

from enum import StrEnum


class Direction(StrEnum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class ThreadState(StrEnum):
    """Lifecycle of a single email conversation. Code-owned transitions."""

    OUTREACH_SENT = "outreach_sent"
    AWAITING_REPLY = "awaiting_reply"
    NEGOTIATING = "negotiating"
    SLOTS_PROPOSED = "slots_proposed"
    BOOKED = "booked"
    RE_NEGOTIATING = "re_negotiating"
    REBOOKED = "rebooked"
    WALKED_AWAY = "walked_away"
    DEAD = "dead"


class Intent(StrEnum):
    """What the prospect's latest reply means. Emitted by the LLM, validated by code."""

    INTERESTED = "interested"
    CURIOUS = "curious"
    OBJECTING = "objecting"
    NEGOTIATING_RATE = "negotiating_rate"
    PROPOSING_TIME = "proposing_time"
    ACCEPTING_TIME = "accepting_time"
    CANCELLING_BOOKED = "cancelling_booked"
    DECLINING = "declining"
    OFF_TOPIC = "off_topic"
    SILENT = "silent"


class Tool(StrEnum):
    """Action the agent picks. Strict enum — anything else fails JSON-schema validation."""

    SEND_REPLY = "send_reply"
    PROPOSE_SLOTS = "propose_slots"
    BOOK_SLOT = "book_slot"
    CANCEL_BOOKING = "cancel_booking"
    WALK_AWAY = "walk_away"
    NO_OP = "no_op"


class BookingStatus(StrEnum):
    ACTIVE = "active"
    CANCELLED = "cancelled"
    SUPERSEDED = "superseded"


class StateEventType(StrEnum):
    """Audit log event types. Drives the live event SSE stream."""

    OUTREACH_SENT = "outreach_sent"
    INBOUND_RECEIVED = "inbound_received"
    INTENT_CLASSIFIED = "intent_classified"
    REPLY_SENT = "reply_sent"
    RATE_OFFERED = "rate_offered"
    SLOTS_PROPOSED = "slots_proposed"
    SLOT_BOOKED = "slot_booked"
    SLOT_CANCELLED = "slot_cancelled"
    WALKED_AWAY = "walked_away"
    AMBIGUOUS_HANDLED = "ambiguous_handled"
    ERROR = "error"
