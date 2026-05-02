"""Pure-function tests for the thread state machine."""

from __future__ import annotations

import pytest

from app.agent.state_machine import advance_state
from app.domain.enums import ThreadState, Tool


def test_send_reply_from_outreach_advances_to_negotiating():
    assert (
        advance_state(current=ThreadState.OUTREACH_SENT, tool=Tool.SEND_REPLY)
        == ThreadState.NEGOTIATING
    )


def test_propose_slots_moves_to_slots_proposed():
    assert (
        advance_state(current=ThreadState.NEGOTIATING, tool=Tool.PROPOSE_SLOTS)
        == ThreadState.SLOTS_PROPOSED
    )


def test_book_slot_first_time_goes_to_booked():
    assert (
        advance_state(current=ThreadState.SLOTS_PROPOSED, tool=Tool.BOOK_SLOT, cancellation_count=0)
        == ThreadState.BOOKED
    )


def test_book_slot_after_cancellation_goes_to_rebooked():
    assert (
        advance_state(current=ThreadState.RE_NEGOTIATING, tool=Tool.BOOK_SLOT, cancellation_count=1)
        == ThreadState.REBOOKED
    )


def test_cancel_booking_from_booked_goes_to_re_negotiating():
    assert (
        advance_state(current=ThreadState.BOOKED, tool=Tool.CANCEL_BOOKING)
        == ThreadState.RE_NEGOTIATING
    )


def test_cancel_booking_from_rebooked_goes_to_re_negotiating():
    assert (
        advance_state(current=ThreadState.REBOOKED, tool=Tool.CANCEL_BOOKING)
        == ThreadState.RE_NEGOTIATING
    )


def test_walk_away_is_terminal_from_anywhere():
    for current in ThreadState:
        assert advance_state(current=current, tool=Tool.WALK_AWAY) == ThreadState.WALKED_AWAY


def test_no_op_keeps_state():
    for current in ThreadState:
        assert advance_state(current=current, tool=Tool.NO_OP) == current


def test_unknown_tool_raises():
    # Stub: pass an invalid tool by going outside the enum-safe call sites.
    with pytest.raises(Exception):
        # advance_state explicitly handles all enum values; a bad string is impossible here,
        # so this test mostly documents that we cover the enum exhaustively.
        advance_state(current=ThreadState.NEGOTIATING, tool="not_a_tool")  # type: ignore[arg-type]
