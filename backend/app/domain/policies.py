"""Pure rules engine. No DB, no I/O. Easy to unit test."""

from __future__ import annotations

from app.db.models import NegotiationState
from app.domain.enums import Intent
from app.settings import AppConfig


def is_rate_acceptable(rate: int, cfg: AppConfig) -> bool:
    """Within [min_rate, budget_ceiling] inclusive."""
    return cfg.negotiation.min_rate <= rate <= cfg.negotiation.budget_ceiling


def should_walk_away_for_rate(prospect_floor: int, cfg: AppConfig) -> bool:
    """Walk away when their floor is above our ceiling — no overlap, no fit."""
    return prospect_floor > cfg.negotiation.budget_ceiling


def should_walk_away_for_rounds(ns: NegotiationState, cfg: AppConfig) -> bool:
    return (ns.rounds_used or 0) >= cfg.negotiation.walk_away_threshold


def should_walk_away_for_reschedules(ns: NegotiationState, cfg: AppConfig) -> bool:
    """One more cancellation than the configured cap forces a walk-away."""
    return len(ns.booking_history or []) >= cfg.negotiation.max_reschedules


def cancel_intent_should_be_trusted(
    intent: Intent,
    intent_confidence: float,
    ns: NegotiationState,
    cfg: AppConfig,
) -> bool:
    """Defensive guard: only trust a 'cancelling_booked' classification when:
       1) confidence is high, AND
       2) there's actually an active booking to cancel.
    Below the threshold (or with no booking), the orchestrator treats the reply as ambiguous
    and asks for clarification rather than acting destructively.
    """
    if intent != Intent.CANCELLING_BOOKED:
        return False
    if intent_confidence < cfg.confidence.cancel_intent_threshold:
        return False
    if ns.slot_booked is None:
        return False
    return True


def counter_offer(
    last_from_prospect: int | None,
    cfg: AppConfig,
    current_offered: int | None = None,
) -> int:
    """Compute a sane counter-offer.

    Strategy: meet in the middle of (last_from_prospect, current_offered or opening_offer),
    clamped to [min_rate, budget_ceiling]. The model can override with its own number,
    but this is the default if it asks for one.
    """
    floor = cfg.negotiation.min_rate
    ceiling = cfg.negotiation.budget_ceiling
    anchor = current_offered or cfg.negotiation.opening_offer
    if last_from_prospect is None:
        return min(max(anchor, floor), ceiling)
    midpoint = (last_from_prospect + anchor) // 2
    return min(max(midpoint, floor), ceiling)
