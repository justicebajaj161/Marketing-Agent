"""add rfc_message_id to messages

Revision ID: 0002
Revises: 0001
Create Date: 2026-05-02 01:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "messages",
        sa.Column("rfc_message_id", sa.String(320), nullable=True),
    )
    op.create_index(
        "ix_messages_rfc_message_id",
        "messages",
        ["rfc_message_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_messages_rfc_message_id", table_name="messages")
    op.drop_column("messages", "rfc_message_id")
