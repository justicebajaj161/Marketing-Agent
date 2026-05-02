"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-05-01 00:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | None = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # ---- prospects ----
    op.create_table(
        "prospects",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("name", sa.String(200)),
        sa.Column("company", sa.String(200)),
        sa.Column("notes", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_prospects_email", "prospects", ["email"])

    # ---- threads ----
    op.create_table(
        "threads",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True),
        sa.Column(
            "prospect_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("prospects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("gmail_thread_id", sa.String(120), unique=True),
        sa.Column("subject", sa.String(500), nullable=False, server_default=""),
        sa.Column("state", sa.String(40), nullable=False, server_default="outreach_sent"),
        sa.Column("summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("last_inbound_at", sa.DateTime(timezone=True)),
        sa.Column("last_outbound_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_threads_prospect_id", "threads", ["prospect_id"])
    op.create_index("ix_threads_gmail_thread_id", "threads", ["gmail_thread_id"])

    # ---- messages ----
    op.create_table(
        "messages",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True),
        sa.Column(
            "thread_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("threads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("direction", sa.String(10), nullable=False),
        sa.Column("sender", sa.String(320), nullable=False),
        sa.Column("recipient", sa.String(320), nullable=False),
        sa.Column("subject", sa.String(500)),
        sa.Column("body_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("body_raw", sa.Text(), nullable=False, server_default=""),
        sa.Column("gmail_message_id", sa.String(120), unique=True),
        sa.Column("resend_message_id", sa.String(120)),
        sa.Column("intent", sa.String(40)),
        sa.Column("intent_confidence", sa.Float()),
        sa.Column("agent_reasoning", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_messages_thread_id", "messages", ["thread_id"])
    op.create_index("ix_messages_gmail_message_id", "messages", ["gmail_message_id"])
    op.create_index("ix_messages_created_at", "messages", ["created_at"])

    # ---- negotiation_state (1:1 with thread) ----
    op.create_table(
        "negotiation_state",
        sa.Column(
            "thread_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("threads.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("rate_offered", sa.Integer()),
        sa.Column("rate_floor", sa.Integer(), nullable=False),
        sa.Column("rate_ceiling", sa.Integer(), nullable=False),
        sa.Column("last_rate_from_prospect", sa.Integer()),
        sa.Column("scope_summary", sa.Text()),
        sa.Column("slots_offered", JSONB(), nullable=False, server_default="[]"),
        sa.Column("slot_booked", sa.String(200)),
        sa.Column("booking_history", JSONB(), nullable=False, server_default="[]"),
        sa.Column("rounds_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("walked_away", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "last_updated",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
    )

    # ---- bookings ----
    op.create_table(
        "bookings",
        sa.Column("id", PGUUID(as_uuid=True), primary_key=True),
        sa.Column(
            "thread_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("threads.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slot_id", sa.String(200), nullable=False),
        sa.Column("slot_start_iso", sa.String(40), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="active"),
        sa.Column("calcom_booking_id", sa.String(120)),
        sa.Column("calcom_booking_uid", sa.String(120)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancel_reason", sa.Text()),
    )
    op.create_index("ix_bookings_thread_id", "bookings", ["thread_id"])

    # ---- state_events ----
    op.create_table(
        "state_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "thread_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("threads.id", ondelete="CASCADE"),
        ),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("payload", JSONB(), nullable=False, server_default="{}"),
        sa.Column(
            "triggered_by_message_id",
            PGUUID(as_uuid=True),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_state_events_thread_id", "state_events", ["thread_id"])
    op.create_index("ix_state_events_event_type", "state_events", ["event_type"])
    op.create_index("ix_state_events_created_at", "state_events", ["created_at"])

    # ---- app_state (singleton) ----
    op.create_table(
        "app_state",
        sa.Column("key", sa.String(40), primary_key=True, server_default="singleton"),
        sa.Column("gmail_last_history_id", sa.String(40)),
        sa.Column("gmail_oauth_token", JSONB()),
        sa.Column("gmail_inbox_email", sa.String(320)),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            onupdate=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("key", name="uq_app_state_singleton"),
    )


def downgrade() -> None:
    op.drop_table("app_state")
    op.drop_index("ix_state_events_created_at", table_name="state_events")
    op.drop_index("ix_state_events_event_type", table_name="state_events")
    op.drop_index("ix_state_events_thread_id", table_name="state_events")
    op.drop_table("state_events")
    op.drop_index("ix_bookings_thread_id", table_name="bookings")
    op.drop_table("bookings")
    op.drop_table("negotiation_state")
    op.drop_index("ix_messages_created_at", table_name="messages")
    op.drop_index("ix_messages_gmail_message_id", table_name="messages")
    op.drop_index("ix_messages_thread_id", table_name="messages")
    op.drop_table("messages")
    op.drop_index("ix_threads_gmail_thread_id", table_name="threads")
    op.drop_index("ix_threads_prospect_id", table_name="threads")
    op.drop_table("threads")
    op.drop_index("ix_prospects_email", table_name="prospects")
    op.drop_table("prospects")
