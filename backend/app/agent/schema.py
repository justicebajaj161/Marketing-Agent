"""Structured-output schema the LLM must conform to.

Single Gemini call returns one of these. JSON-schema-validated at the SDK boundary,
re-validated as a Pydantic model. Any deviation fails fast.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import Intent, Tool


class StateUpdates(BaseModel):
    """Data-only state mutations the LLM is suggesting. NOT state transitions —
    those are owned by state_machine.advance_state()."""

    model_config = ConfigDict(extra="forbid")

    commit_rate: int | None = Field(
        default=None,
        description="If you offered or accepted a specific dollar number in this reply, set it here.",
    )
    scope_summary: str | None = Field(
        default=None,
        description="If scope was clarified or refined, write the new short summary.",
    )
    set_slots_offered: list[str] | None = Field(
        default=None,
        description="When propose_slots is the chosen tool, mirror the slot ids here.",
    )
    set_slot_booked: str | None = Field(
        default=None,
        description="When book_slot is the chosen tool, mirror the slot id here.",
    )
    last_rate_from_prospect: int | None = Field(
        default=None,
        description="If the prospect quoted a specific dollar number in their reply, capture it here.",
    )


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tool: Tool
    args: dict[str, Any] = Field(default_factory=dict)


class PlanOutput(BaseModel):
    """The agent's full turn output."""

    model_config = ConfigDict(extra="forbid")

    intent: Intent
    intent_confidence: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description=(
            "0.0-1.0 confidence in the chosen intent. "
            "If omitted by the LLM, treated as 0.0 (low) — cancel-intent gates stay conservative."
        ),
    )
    reasoning: str = Field(
        default="",
        description="1-3 sentences of internal reasoning. Not sent to the prospect.",
    )
    action: Action
    state_updates: StateUpdates = Field(default_factory=StateUpdates)
