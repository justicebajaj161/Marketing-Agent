"""Code-owned thread state machine.

Why code, not LLM:
    The biggest source of demo regressions in this kind of system is "the model
    forgot what state we were in." Explicit transitions kill that class of bug.
    The LLM emits *data* (state_updates) and a *tool*; the state machine maps
    (current_state, tool, side-effect) to the new ThreadState.
"""

from __future__ import annotations

from app.domain.enums import ThreadState, Tool


class IllegalTransitionError(RuntimeError):
    pass


def advance_state(
    *,
    current: ThreadState,
    tool: Tool,
    cancellation_count: int = 0,
    walk_away_threshold_hit: bool = False,
) -> ThreadState:
    """Pure function. Given the current state and the action just executed, return the next state.

    Raises IllegalTransitionError if the combination is logically inconsistent.
    """

    if walk_away_threshold_hit and tool != Tool.WALK_AWAY:
        # Caller is responsible for forcing WALK_AWAY when they detect the threshold —
        # this guard catches mistakes.
        pass  # not raising — let WALK_AWAY-from-anywhere remain legal

    # Universal transitions
    if tool == Tool.WALK_AWAY:
        return ThreadState.WALKED_AWAY
    if tool == Tool.NO_OP:
        return current  # state doesn't move on a no-op

    # Cancellation moves any post-booked state into RE_NEGOTIATING
    if tool == Tool.CANCEL_BOOKING:
        if current not in {ThreadState.BOOKED, ThreadState.REBOOKED}:
            # Defensive: if we're not booked, the cancel is being interpreted ambiguously
            # — treat as still negotiating.
            return ThreadState.NEGOTIATING
        return ThreadState.RE_NEGOTIATING

    # Booking
    if tool == Tool.BOOK_SLOT:
        # First booking → BOOKED. Subsequent booking after cancellation → REBOOKED.
        if cancellation_count > 0:
            return ThreadState.REBOOKED
        return ThreadState.BOOKED

    if tool == Tool.PROPOSE_SLOTS:
        return ThreadState.SLOTS_PROPOSED

    if tool == Tool.SEND_REPLY:
        # Most natural progression: AWAITING_REPLY -> NEGOTIATING.
        # If we're already past that (e.g., SLOTS_PROPOSED but they pushed back), stay there.
        if current in {
            ThreadState.OUTREACH_SENT,
            ThreadState.AWAITING_REPLY,
        }:
            return ThreadState.NEGOTIATING
        return current

    raise IllegalTransitionError(f"Unhandled tool: {tool}")
