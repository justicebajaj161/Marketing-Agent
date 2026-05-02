"""SQLAlchemy 2.0 typed ORM models.

Schema rationale:
    - `messages`              — append-only transcript (immutable history)
    - `negotiation_state`     — committed facts (the agent's "memory of commitments")
    - `bookings` + history     — survives across N reschedules; only slot_booked clears
    - `state_events`          — append-only audit log + SSE source
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.domain.enums import (
    BookingStatus,
    Direction,
    Intent,
    StateEventType,
    ThreadState,
)

# JSONB on Postgres (better indexing/ops); plain JSON on SQLite — same Python semantics.
JsonType = JSON().with_variant(JSONB(), "postgresql")
# Native UUID on Postgres; CHAR(32) on SQLite. SQLAlchemy handles round-tripping.
UuidType = Uuid(as_uuid=True)


# ---------- Prospects ----------


class Prospect(Base):
    __tablename__ = "prospects"

    id: Mapped[UUID] = mapped_column(UuidType, primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(200))
    company: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    threads: Mapped[list["Thread"]] = relationship(
        back_populates="prospect", cascade="all, delete-orphan"
    )


# ---------- Threads ----------


class Thread(Base):
    __tablename__ = "threads"

    id: Mapped[UUID] = mapped_column(UuidType, primary_key=True, default=uuid4)
    prospect_id: Mapped[UUID] = mapped_column(
        UuidType, ForeignKey("prospects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    gmail_thread_id: Mapped[str | None] = mapped_column(String(120), unique=True, index=True)
    subject: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    state: Mapped[ThreadState] = mapped_column(
        String(40), nullable=False, default=ThreadState.OUTREACH_SENT.value
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_outbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    prospect: Mapped[Prospect] = relationship(back_populates="threads")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="thread", cascade="all, delete-orphan", order_by="Message.created_at"
    )
    negotiation_state: Mapped["NegotiationState"] = relationship(
        back_populates="thread", uselist=False, cascade="all, delete-orphan"
    )
    bookings: Mapped[list["Booking"]] = relationship(back_populates="thread", cascade="all, delete-orphan")
    state_events: Mapped[list["StateEvent"]] = relationship(
        back_populates="thread", cascade="all, delete-orphan", order_by="StateEvent.created_at"
    )


# ---------- Messages (immutable) ----------


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[UUID] = mapped_column(UuidType, primary_key=True, default=uuid4)
    thread_id: Mapped[UUID] = mapped_column(
        UuidType, ForeignKey("threads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    direction: Mapped[Direction] = mapped_column(String(10), nullable=False)
    sender: Mapped[str] = mapped_column(String(320), nullable=False)
    recipient: Mapped[str] = mapped_column(String(320), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(500))
    body_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    body_raw: Mapped[str] = mapped_column(Text, nullable=False, default="")

    # Idempotency / provider IDs
    gmail_message_id: Mapped[str | None] = mapped_column(String(120), unique=True, index=True)
    resend_message_id: Mapped[str | None] = mapped_column(String(120))
    # RFC 2822 Message-ID header (with angle brackets). Used for cross-provider
    # thread matching: outbound emits it, inbound replies echo it via In-Reply-To.
    rfc_message_id: Mapped[str | None] = mapped_column(String(320), unique=True, index=True)

    # Filled by the agent for inbound messages
    intent: Mapped[Intent | None] = mapped_column(String(40))
    intent_confidence: Mapped[float | None] = mapped_column(Float)
    agent_reasoning: Mapped[str | None] = mapped_column(Text)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    thread: Mapped[Thread] = relationship(back_populates="messages")


# ---------- NegotiationState (committed facts, 1:1 thread) ----------


class NegotiationState(Base):
    """The committed-facts memory. Distinct from raw messages on purpose.

    Only handlers in agent/actions.py mutate this. The reschedule loop relies on
    `booking_history` accumulating across N cancellations while `slot_booked` clears.
    """

    __tablename__ = "negotiation_state"

    thread_id: Mapped[UUID] = mapped_column(
        UuidType,
        ForeignKey("threads.id", ondelete="CASCADE"),
        primary_key=True,
    )

    # Money
    rate_offered: Mapped[int | None] = mapped_column(Integer)              # USD
    rate_floor: Mapped[int] = mapped_column(Integer, nullable=False)
    rate_ceiling: Mapped[int] = mapped_column(Integer, nullable=False)
    last_rate_from_prospect: Mapped[int | None] = mapped_column(Integer)

    # Scope
    scope_summary: Mapped[str | None] = mapped_column(Text)

    # Slots / bookings
    slots_offered: Mapped[list[str]] = mapped_column(JsonType, nullable=False, default=list)
    slot_booked: Mapped[str | None] = mapped_column(String(200))
    booking_history: Mapped[list[dict]] = mapped_column(JsonType, nullable=False, default=list)

    # Counters / flags
    rounds_used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    walked_away: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    last_updated: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    thread: Mapped[Thread] = relationship(back_populates="negotiation_state")


# ---------- Bookings (calendar) ----------


class Booking(Base):
    __tablename__ = "bookings"

    id: Mapped[UUID] = mapped_column(UuidType, primary_key=True, default=uuid4)
    thread_id: Mapped[UUID] = mapped_column(
        UuidType, ForeignKey("threads.id", ondelete="CASCADE"), nullable=False, index=True
    )
    slot_id: Mapped[str] = mapped_column(String(200), nullable=False)
    slot_start_iso: Mapped[str] = mapped_column(String(40), nullable=False)
    status: Mapped[BookingStatus] = mapped_column(
        String(20), nullable=False, default=BookingStatus.ACTIVE.value
    )
    calcom_booking_id: Mapped[str | None] = mapped_column(String(120))
    calcom_booking_uid: Mapped[str | None] = mapped_column(String(120))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)

    thread: Mapped[Thread] = relationship(back_populates="bookings")


# ---------- StateEvents (audit + SSE) ----------


class StateEvent(Base):
    __tablename__ = "state_events"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    thread_id: Mapped[UUID | None] = mapped_column(
        UuidType, ForeignKey("threads.id", ondelete="CASCADE"), index=True
    )
    event_type: Mapped[StateEventType] = mapped_column(String(40), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JsonType, nullable=False, default=dict)
    triggered_by_message_id: Mapped[UUID | None] = mapped_column(
        UuidType, ForeignKey("messages.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    thread: Mapped[Thread | None] = relationship(back_populates="state_events")


# ---------- AppState (singleton; OAuth token + Gmail history watermark) ----------


class AppState(Base):
    """Singleton table — at most one row, key=`singleton`."""

    __tablename__ = "app_state"

    key: Mapped[str] = mapped_column(String(40), primary_key=True, default="singleton")
    gmail_last_history_id: Mapped[str | None] = mapped_column(String(40))
    gmail_oauth_token: Mapped[dict | None] = mapped_column(JsonType)
    gmail_inbox_email: Mapped[str | None] = mapped_column(String(320))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    __table_args__ = (UniqueConstraint("key", name="uq_app_state_singleton"),)
