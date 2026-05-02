"""Tool argument schemas. Validated when the LLM picks a tool — bad args fail fast."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import Tool


class SendReplyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(..., min_length=1, max_length=4000)
    subject: str | None = None


class ProposeSlotsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(..., min_length=1, max_length=4000)
    slot_ids: list[str] = Field(..., min_length=1, max_length=5)


class BookSlotArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(..., min_length=1, max_length=4000)
    slot_id: str


class CancelBookingArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(..., min_length=1, max_length=4000)
    reason: str = ""


class WalkAwayArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    body: str = Field(..., min_length=1, max_length=4000)
    reason: str = ""


class NoOpArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = ""


TOOL_ARG_SCHEMAS: dict[Tool, type[BaseModel]] = {
    Tool.SEND_REPLY: SendReplyArgs,
    Tool.PROPOSE_SLOTS: ProposeSlotsArgs,
    Tool.BOOK_SLOT: BookSlotArgs,
    Tool.CANCEL_BOOKING: CancelBookingArgs,
    Tool.WALK_AWAY: WalkAwayArgs,
    Tool.NO_OP: NoOpArgs,
}


def parse_args(tool: Tool, raw_args: dict) -> BaseModel:
    """Validate raw args against the schema for a tool. Raises ValidationError on mismatch."""
    return TOOL_ARG_SCHEMAS[tool].model_validate(raw_args)
