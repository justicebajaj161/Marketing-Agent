"""Prompt construction.

The single most important design decision: the COMMITTED FACTS block.

Instead of dumping raw email text and asking the model to remember commitments
(rate, scope, slots offered, slot booked, prior cancellations), we render those
facts from the NegotiationState row and include them as a labeled section.
The model is instructed to never contradict that block.

This is what makes the reschedule loop reliable across N cancellations: the
booking_history list is rendered verbatim, so the model can see exactly how
many times the prospect has rebooked and adjust tone accordingly.
"""

from __future__ import annotations

from datetime import datetime, timezone

from app.calendar.base import Slot
from app.db.models import Message, NegotiationState, Prospect, Thread
from app.domain.enums import Direction
from app.settings import AppConfig


def render_prospect(prospect: Prospect) -> str:
    first = (prospect.name or "").strip().split(" ")[0] if prospect.name else ""
    lines = []
    if first:
        lines.append(f"- First name (use this in greetings): {first}")
    else:
        lines.append("- First name: (unknown — use a neutral greeting like 'Hi there,')")
    if prospect.name:
        lines.append(f"- Full name: {prospect.name}")
    lines.append(f"- Email: {prospect.email}")
    if prospect.company:
        lines.append(f"- Company: {prospect.company}")
    if prospect.notes:
        lines.append(f"- Notes: {prospect.notes}")
    return "\n".join(lines)


# ---------------- system prompt ----------------


def build_system_prompt(cfg: AppConfig) -> str:
    return f"""You are {cfg.agent.sender_name}, an outreach agent emailing prospects on behalf of a small team about a paid gig.
Your one goal: get an interested, on-budget prospect to book a call.

# About the gig
- Title: {cfg.gig.title}
- Description: {cfg.gig.description.strip()}
- Duration: {cfg.gig.duration}

# Hard rules (never violate)
1. Budget ceiling is ${cfg.negotiation.budget_ceiling}. Never offer or agree above this.
2. Floor is ${cfg.negotiation.min_rate}. Don't go below.
3. Never contradict the COMMITTED FACTS block in the user message. If the rate is already settled there, don't re-pitch it; if a slot is currently booked, don't act as if it isn't.
4. After {cfg.negotiation.walk_away_threshold} rounds of negotiation with no progress, walk away.
5. After {cfg.negotiation.max_reschedules} cancellations, walk away politely (offer to revisit later).
6. When the prospect cancels a booked call, acknowledge warmly (no guilt-trip), then propose 2–3 fresh times in the SAME reply when possible.
7. If the prospect's reply is ambiguous (e.g., "hmm not sure"), pick `send_reply` and ask a single clear clarifying question. Don't act destructively (no cancellation, no booking) until you're confident.
8. Keep emails short — at most 120 words. Sign every email with: {cfg.agent.signature}
9. Tone: {cfg.agent.tone}.
10. The first email of a brand-new thread should be a friendly opener, not a hard pitch.

# Tools (pick exactly ONE per turn)
- send_reply(body, subject?) — default conversational/negotiation reply
- propose_slots(body, slot_ids[]) — when ready to book; mention the slots in human terms in the body
- book_slot(body, slot_id) — when prospect picks one of the offered times (or proposes one we have). The slot_id MUST be copied verbatim from the AVAILABLE CALENDAR SLOTS list — never invent, modify, or reformat a slot_id. If the prospect proposes a time that is NOT in that list, do NOT call book_slot; use propose_slots (or send_reply asking them to pick from the list) instead.
- cancel_booking(body, reason) — when prospect cancels a booked call; usually paired with new slot proposals in body
- walk_away(body, reason) — graceful close (over budget, repeated no-shows, prospect declined)
- no_op(reason) — spam, off-topic, or genuinely-cannot-classify (use sparingly)

# Required JSON output (no extra keys, no prose outside JSON)
{{
  "intent": "<interested|curious|objecting|negotiating_rate|proposing_time|accepting_time|cancelling_booked|declining|off_topic|silent>",
  "intent_confidence": 0.0-1.0,
  "reasoning": "1-3 sentences, internal — not sent to the prospect",
  "action": {{ "tool": "<tool name>", "args": {{ ... }} }},
  "state_updates": {{
    "commit_rate": <int|null>,
    "scope_summary": <string|null>,
    "set_slots_offered": <list[str]|null>,
    "set_slot_booked": <string|null>,
    "last_rate_from_prospect": <int|null>
  }}
}}

If you set commit_rate, ensure the body actually contains that number (or a clear acceptance of it).
If you pick propose_slots, set state_updates.set_slots_offered to mirror the slot_ids.
If you pick book_slot, set state_updates.set_slot_booked to the slot_id.
"""


# ---------------- user prompt (per-turn context) ----------------


def render_committed_facts(
    *,
    ns: NegotiationState | None,
    cancellation_count: int,
    thread_state: str,
) -> str:
    """The contradiction-prevention block. Drawn from negotiation_state, NOT raw messages."""
    if ns is None:
        return "(No committed facts yet — this is the first turn of a new thread.)"

    lines: list[str] = []
    if ns.rate_offered is not None:
        lines.append(f"- Rate offered to prospect: ${ns.rate_offered}")
    else:
        lines.append("- Rate offered to prospect: (none yet — you have not quoted a number)")
    lines.append(f"- Allowed range: ${ns.rate_floor} – ${ns.rate_ceiling} (hard limits)")
    if ns.last_rate_from_prospect is not None:
        lines.append(f"- Last rate from prospect: ${ns.last_rate_from_prospect}")
    if ns.scope_summary:
        lines.append(f"- Scope: {ns.scope_summary}")
    else:
        lines.append("- Scope: (not yet pinned down)")

    if ns.slots_offered:
        lines.append(f"- Slots currently on the table: {', '.join(ns.slots_offered)}")
    else:
        lines.append("- Slots currently on the table: (none)")

    if ns.slot_booked:
        lines.append(f"- Currently booked slot: {ns.slot_booked}")
    else:
        lines.append("- Currently booked slot: NONE")

    if cancellation_count > 0:
        history_lines = []
        for entry in ns.booking_history or []:
            history_lines.append(
                f"  · {entry.get('slot_id')} cancelled {entry.get('cancelled_at', '')[:10]} — {entry.get('cancel_reason') or '(no reason)'}"
            )
        lines.append(f"- Cancellation history: {cancellation_count} prior cancellation(s)")
        lines.extend(history_lines)
    else:
        lines.append("- Cancellation history: none")

    lines.append(f"- Rounds used: {ns.rounds_used}")
    lines.append(f"- Thread state: {thread_state}")

    return "\n".join(lines)


def render_summary(thread: Thread) -> str:
    return thread.summary.strip() or "(no rolling summary yet)"


def render_recent_messages(messages: list[Message]) -> str:
    if not messages:
        return "(no messages yet)"
    out: list[str] = []
    for m in messages:
        ts = (m.created_at or datetime.now(timezone.utc)).isoformat(timespec="minutes")
        direction = "INBOUND" if m.direction == Direction.INBOUND.value else "OUTBOUND"
        intent_tag = f" intent={m.intent}({m.intent_confidence:.2f})" if m.intent else ""
        out.append(f"[{ts}] {direction}{intent_tag} subject={m.subject!r}")
        out.append((m.body_text or "").strip())
        out.append("---")
    return "\n".join(out)


def render_available_slots(slots: list[Slot]) -> str:
    if not slots:
        return "(no slots available right now — try `send_reply` to ask the prospect for windows that work)"
    lines = []
    for s in slots:
        label = s.label or s.start.isoformat(timespec="minutes")
        lines.append(f"- {s.id}  →  {label}")
    return "\n".join(lines)


def build_user_prompt(
    *,
    cfg: AppConfig,
    thread: Thread,
    prospect: Prospect,
    ns: NegotiationState | None,
    recent_messages: list[Message],
    available_slots: list[Slot],
    latest_inbound_text: str | None,
    is_first_outreach: bool,
) -> str:
    facts = render_committed_facts(
        ns=ns,
        cancellation_count=len(ns.booking_history or []) if ns else 0,
        thread_state=thread.state,
    )
    summary = render_summary(thread)
    recent = render_recent_messages(recent_messages)
    slots = render_available_slots(available_slots)
    prospect_block = render_prospect(prospect)

    if is_first_outreach:
        action_brief = (
            "ACTION: This is the FIRST email to a brand-new prospect. Pick `send_reply` and write a "
            "warm, short opener (≤90 words) that introduces the gig, asks if they'd like to hear more, "
            "and avoids any rate or time talk yet. Open with the prospect's first name from the PROSPECT "
            "section above — never write a placeholder like '[Prospect]', '[Name]', '{first_name}'."
        )
        latest_block = "(no inbound yet — outreach turn)"
    else:
        action_brief = (
            "ACTION: A new inbound just arrived (see LATEST INBOUND below). "
            "Decide intent, pick exactly one tool, and produce the email body if any. "
            "Address the prospect by their first name from the PROSPECT section — never use a placeholder."
        )
        latest_block = (latest_inbound_text or "").strip() or "(empty body — nudge them politely)"

    return f"""=== PROSPECT ===
{prospect_block}

=== COMMITTED FACTS (source of truth — never contradict) ===
{facts}

=== ROLLING SUMMARY (older turns) ===
{summary}

=== AVAILABLE CALENDAR SLOTS (next 7 days) ===
{slots}

=== RECENT MESSAGES ({len(recent_messages)} most recent) ===
{recent}

=== LATEST INBOUND ===
{latest_block}

=== {action_brief} ===

Respond with the JSON object specified in the system prompt. No prose, no markdown fences."""
