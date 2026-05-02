"""Pure-function tests for the rules engine."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.domain.policies import (
    counter_offer,
    is_rate_acceptable,
    should_walk_away_for_rate,
    should_walk_away_for_reschedules,
    should_walk_away_for_rounds,
)


def _cfg(min_rate=3000, ceiling=6000, opening=4000, walk_away=8, max_resched=3):
    return SimpleNamespace(
        negotiation=SimpleNamespace(
            budget_ceiling=ceiling,
            min_rate=min_rate,
            opening_offer=opening,
            walk_away_threshold=walk_away,
            max_reschedules=max_resched,
        )
    )


def _ns(rounds_used=0, booking_history=None):
    return SimpleNamespace(
        rounds_used=rounds_used,
        booking_history=booking_history or [],
    )


def test_is_rate_acceptable_inclusive_bounds():
    cfg = _cfg(min_rate=3000, ceiling=6000)
    assert is_rate_acceptable(3000, cfg)
    assert is_rate_acceptable(6000, cfg)
    assert is_rate_acceptable(4500, cfg)
    assert not is_rate_acceptable(2999, cfg)
    assert not is_rate_acceptable(6001, cfg)


def test_should_walk_away_for_rate_when_above_ceiling():
    cfg = _cfg(ceiling=6000)
    assert should_walk_away_for_rate(9000, cfg)
    assert not should_walk_away_for_rate(6000, cfg)
    assert not should_walk_away_for_rate(5500, cfg)


def test_walk_away_for_rounds_threshold():
    cfg = _cfg(walk_away=8)
    assert should_walk_away_for_rounds(_ns(rounds_used=8), cfg)
    assert should_walk_away_for_rounds(_ns(rounds_used=9), cfg)
    assert not should_walk_away_for_rounds(_ns(rounds_used=7), cfg)


def test_walk_away_for_reschedules_threshold():
    cfg = _cfg(max_resched=3)
    # 3 cancellations in history → next cancel triggers walk-away.
    assert should_walk_away_for_reschedules(_ns(booking_history=[{}, {}, {}]), cfg)
    assert not should_walk_away_for_reschedules(_ns(booking_history=[{}, {}]), cfg)


@pytest.mark.parametrize(
    "prospect_floor,current_offered,expected",
    [
        (None, None, 4000),         # No counter-anchor → use opening
        (5500, 4000, 4750),         # Meet in the middle, clamped
        (10000, 4000, 6000),        # Clamps to ceiling
        (1000, 4000, 3000),         # Clamps to floor
    ],
)
def test_counter_offer(prospect_floor, current_offered, expected):
    cfg = _cfg(min_rate=3000, ceiling=6000, opening=4000)
    assert counter_offer(prospect_floor, cfg, current_offered) == expected
