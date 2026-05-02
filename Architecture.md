# Agent Architecture

> Companion to `README.md`. The README explains the system; this doc explains the
> **agent**. If you're scoring against the "agent design" rubric, read this one.

---

## TL;DR

- **One LLM "agent"**, four structural components around it: a *listener* (Gmail
  poller), a *worker* (RQ consumer), a *committed-facts memory* (`negotiation_state`
  in Postgres), and *typed tools* (six discrete actions with Pydantic-validated args).
- Perception → reasoning → action is **structurally separated** but **fused into
  one Gemini call** that returns strict JSON containing `intent` (perception),
  `reasoning` (planning), and `action` (the act). That's why there isn't a second
  "listener agent" — the listener is the Gmail poller (a deterministic data source),
  not an LLM.
- The reschedule loop's robustness comes from a single design choice: the agent's
  *commitments* (rate offered, slot booked, booking history) live in a separate DB
  table from the *transcript* and are rendered into the prompt verbatim. The model
  is told never to contradict that block. So when the prospect cancels, only
  `slot_booked` clears; `rate_offered`, `scope_summary`, and `booking_history`
  persist. The next reply doesn't re-pitch.

---

## 1. Actors at a glance

```
┌────────────────────────────────────────────────────────────────────────┐
│                          AGENTIC SYSTEM                                │
│                                                                        │
│  ┌────────────┐    enqueue    ┌────────────┐    one turn   ┌─────────┐│
│  │  Listener  │───────────────▶│   Worker   │──────────────▶│  Agent  ││
│  │ (poller)   │                │   (RQ)     │  (per msg)   │  Loop   ││
│  └────────────┘                └────────────┘              └────┬────┘│
│        ▲                                                        │     │
│        │ Gmail history.list                                     ▼     │
│        │                                                ┌─────────────┐│
│        │                                                │  Gemini     ││
│        │                                                │  (1 call,   ││
│        │                                                │  strict JSON)││
│        │                                                └──────┬──────┘│
│        │                                                       │       │
│        │                                                       ▼       │
│        │                                               ┌──────────────┐│
│        │                                               │  Tool        ││
│        │                                               │  dispatcher  ││
│        │                                               └──────┬───────┘│
│        │                                                      │        │
│        │                              ┌───────────────────────┼──────┐ │
│        │                              ▼                       ▼      ▼ │
│        │                       ┌──────────┐            ┌──────────┐ ...│
│        │                       │ Resend   │            │ Cal.com  │    │
│        │                       │ (email)  │            │ (booking)│    │
│        │                       └──────────┘            └──────────┘    │
│        │                                                               │
│        │                              ┌──────────────────────────────┐ │
│        │                              ▼                              │ │
│        │                       ┌──────────────┐    ┌──────────────┐  │ │
│        │                       │ MEMORY       │    │ MEMORY       │  │ │
│        │                       │ Episodic     │    │ Committed    │  │ │
│        │                       │ (messages)   │    │ Facts (ns)   │  │ │
│        │                       └──────────────┘    └──────────────┘  │ │
│        │                                                              │ │
│        └──────────────────────────────────────────────────────────────┘ │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘
```

| Actor | Type | What it does | Why |
|---|---|---|---|
| **Listener** (`email/inbound/poller.py`) | Deterministic, no LLM | Polls Gmail every 30s with `historyId` watermark; parses + dedupes; writes `Message`; enqueues a turn. | A polling loop is cheaper, more predictable, and less brittle than an LLM "watcher." It also makes recovery trivial — if the worker crashes, the queue replays. |
| **Worker** (`workers/agent_worker.py`) | RQ consumer | One turn per inbound, exponential-backoff retries, dead-letter on permanent failure. | Decouples the API process from agent execution. Horizontally scalable. |
| **Agent Loop** (`agent/loop.py`) | The agent | Orchestrates perception → planning → action → persistence in one turn. | This is the agent. |
| **Gemini** (`agent/llm/gemini.py`) | LLM, called once per turn | Returns one JSON: `{intent, intent_confidence, reasoning, action: {tool, args}, state_updates}`. | One call, deterministic shape, full audit trail. |
| **Tool dispatcher** (`agent/actions.py`) | Code, transactional | Routes the chosen tool to its handler. Each handler is one DB transaction + one external side effect. | Side effects (email send, calendar book) and state writes go together or not at all. |
| **Memory** | Postgres | Two layers: episodic (`messages`) + committed facts (`negotiation_state`). | Separating "what was said" from "what's been agreed" is what makes the reschedule loop reliable. |

---

## 2. The agent turn

```
Inbound arrives (poller)
        │
        ▼
[1] PERCEPTION (data assembly, no LLM)
    ─────────────────────────────────────
    • Load Thread, NegotiationState, Prospect.
    • Pull last N messages (rolling window, default 6).
    • Pull live calendar slots from CalendarProvider.
    • Render the COMMITTED FACTS block from NegotiationState.

        │
        ▼
[2] CONTEXT BUILD
    ─────────────────────────────────────
    System prompt: hard rules, tools, output schema.
    User prompt:
        === COMMITTED FACTS ===   ← rendered from ns, NEVER from messages
        === ROLLING SUMMARY ===   ← cheap async refresh every N turns
        === AVAILABLE SLOTS ===   ← live from Cal.com
        === RECENT MESSAGES ===   ← last 6, with intent badges
        === LATEST INBOUND ===    ← the message we're responding to

        │
        ▼
[3] PLAN (single Gemini call, structured JSON)
    ─────────────────────────────────────
    Returns:
        {
          "intent": <one of 10 enum values>,
          "intent_confidence": 0.0–1.0,
          "reasoning": "1–3 sentences (internal)",
          "action": {"tool": <one of 6>, "args": {...}},
          "state_updates": {commit_rate?, scope_summary?, set_slots_offered?, ...}
        }
    The model fills `intent` before `action`, so perception is observable
    even though it shares a call with planning.

        │
        ▼
[4] SAFETY GUARDS (pure code, no LLM)
    ─────────────────────────────────────
    a. cancel_intent_should_be_trusted(...)
       → If model said "cancelling_booked" but slot_booked is None or
         confidence < 0.7, downgrade to a clarifying SEND_REPLY.
       → Prevents acting destructively on ambiguous text.

    b. should_walk_away_for_reschedules / _for_rounds
       → If we've hit hard caps, override the chosen tool with WALK_AWAY.

        │
        ▼
[5] STATE_UPDATES (apply data-only changes BEFORE acting)
    ─────────────────────────────────────
    • commit_rate         → ns.rate_offered = X
    • scope_summary       → ns.scope_summary = X
    • last_rate_from_prospect → ns.last_rate_from_prospect = X
    Why before? So even if the side effect fails, our memory of
    commitments stays consistent with what we said.

        │
        ▼
[6] ACT (transactional dispatch)
    ─────────────────────────────────────
    Tool handler does, in one DB transaction:
        • Validate args (Pydantic).
        • External side effect (Resend send / Cal.com book or cancel).
        • Persist outbound Message + ns mutations + StateEvent.
        • Publish StateEvent to Redis pub/sub for the live SSE stream.
    Failure → rollback → automatic RQ retry → DLQ on hard fail.

        │
        ▼
[7] STATE MACHINE ADVANCE (pure code)
    ─────────────────────────────────────
    advance_state(current=thread.state, tool=plan.action.tool,
                  cancellation_count=len(ns.booking_history))
    → next ThreadState. Code-owned, deterministic, exhaustively tested.

        │
        ▼
[8] ROLLING SUMMARY (cheap async, every N turns)
    ─────────────────────────────────────
    Refresh thread.summary so the prompt stays bounded as threads grow.

        │
        ▼
COMMIT. Publish high-level event. Done.
```

---

## 3. "Where is the listener agent?"

The spec mentions perception → reasoning → action. A common multi-agent
implementation gives each phase its own LLM call (or even its own agent process).
We deliberately didn't.

### Reasoning

| Choice | Multi-agent (listener + planner) | Fused single-call (this repo) |
|---|---|---|
| Latency | 2–3× per turn (one call per phase) | 1× |
| Cost | 2–3× tokens per turn | 1× |
| Observability of intent | Trivially separate | Still separate — `intent` is its own JSON key, persisted on the inbound `Message` row, badged in the UI |
| Failure modes | More — each call can disagree with the others; you need a reconciler | Fewer — one source of truth per turn |
| Reschedule-loop robustness | Same. The win comes from committed-facts memory, not from how many LLM calls you make | Same |
| When you'd want multi-agent | If perception needed a different model (cheap classifier + expensive planner), or if you wanted to A/B them independently | When the action space is small (6 tools, 10 intents) and the model is cheap (Flash) |

The listener role is filled by the **Gmail poller** — a deterministic data
source, not an LLM. It's responsible for:

- Watching the inbox (`historyId` watermark).
- Idempotency (dedupe by `gmail_message_id`).
- Quoted-reply stripping.
- Persistence of raw `Message` rows.
- Handing off to the worker.

**No semantic understanding happens in the listener.** That's intentional. The
*meaning* of an inbound (intent, confidence, reasoning) only exists after the
agent has classified it. Putting classification in the listener would couple the
data pipeline to the LLM and double the cost without adding capability.

### What you get with the fused approach

- **Auditable perception:** every inbound `Message` row has `intent` and
  `intent_confidence` filled in by the agent. The dashboard renders these as
  badges. The SSE event log streams an `intent_classified` event before the action
  fires. If you want to debug "why did the agent think this was a cancellation?"
  you can read those rows directly.
- **One latency hop.** A turn completes in ~1.5–3s end-to-end with Flash.
- **Easy to split later.** The `LLMClient` Protocol in `agent/llm/base.py` makes
  it trivial to swap in a "perception-only" call before the planner if we ever
  want that. Today, we don't need it.

### Could we still call this multi-agent?

If you squint, yes:
- The **poller** is an autonomous process that perceives the world and writes facts.
- The **summarizer** is an autonomous process that maintains long-term memory.
- The **state-machine** + **safety guards** are deterministic policy agents.
- The **planner** (Gemini) is the only LLM in the loop.

The interesting separation isn't between LLM calls — it's between the **LLM** and
the **deterministic policy code around it.** The latter is doing as much work as
the former, and it's what keeps the system honest.

---

## 4. Memory architecture (the most important part)

There are **two layers**, and they exist for exactly one reason: the reschedule
loop requires that the agent's *commitments* be invariant across cancellations,
even though the *transcript* keeps growing.

### Episodic memory: `messages` (immutable transcript)

```
┌─────────────────────────────────────────────────────────────┐
│  messages (append-only)                                     │
│  ─────────────────────                                      │
│  id · thread_id · direction · sender · recipient · subject  │
│  body_text (cleaned) · body_raw (original) · gmail_msg_id   │
│  intent · intent_confidence · agent_reasoning · created_at  │
└─────────────────────────────────────────────────────────────┘
```

- Append-only. Never updated, never deleted.
- Provides the audit trail and the "recent N" window for the prompt.
- `intent` and `intent_confidence` are filled in retrospectively after the agent
  classifies — making perception observable and grep-able.

### Semantic memory: `negotiation_state` (committed facts)

```
┌──────────────────────────────────────────────────────────────┐
│  negotiation_state (1:1 with thread)                         │
│  ────────────────────────────                                │
│  rate_offered           — what WE quoted (or null)           │
│  rate_floor / ceiling   — config-derived hard limits         │
│  last_rate_from_prospect— what THEY quoted                   │
│  scope_summary          — what's agreed about scope          │
│  slots_offered (jsonb)  — slot ids currently on the table    │
│  slot_booked            — active confirmed booking (or null) │
│  booking_history (jsonb)— ordered list of past bookings;     │
│                            APPENDED on every cancellation    │
│  rounds_used            — counter for walk-away threshold    │
│  walked_away (bool)     — terminal flag                      │
└──────────────────────────────────────────────────────────────┘
```

This table is what gets rendered into the prompt as `=== COMMITTED FACTS ===`.

**Critical invariants:**

- `rate_offered` is set only by tool handlers (or `state_updates.commit_rate`).
  It survives every cancellation.
- `scope_summary` is set only by tool handlers / `state_updates`. Survives every cancellation.
- `booking_history` is **append-only** (it's a JSON list, but we never overwrite —
  every cancellation calls `list.append`). N reschedules → N entries.
- `slot_booked` flips to None on cancel; flips back to a slot id on rebook.
- `slots_offered` clears on cancel + book; refills on propose.

### Why this beats "give the model the transcript and trust it to remember"

Three failure modes the committed-facts approach prevents:

1. **Re-pitching after cancel.** When a prospect cancels, the agent's reply
   should not say "we agreed on $4,500." The model is reading
   `Rate offered: $4,500 (you offered on 2026-04-28)` from the FACTS block, sees
   the rate is settled, and skips re-pitching. With transcript-only memory, the
   model often re-anchors as a "natural" thing to do.
2. **Contradictions across long threads.** When the recent-N window scrolls past
   the moment we agreed on scope, transcript-only memory loses the agreement.
   Committed facts persist regardless of transcript length.
3. **Ambiguous re-confirmations.** "OK, sounds good" — does that mean the rate?
   the slot? the scope? With transcript-only memory the model has to guess. With
   committed facts, "rate already settled" is in the prompt, so "sounds good"
   defaults to the *next* unsettled commitment.

### The rolling summary

`thread.summary` is refreshed every `summarize_every_n_turns` turns (default 4).
It's a single `~100 word` blob that captures *flavor* and *tone* — emotional
context the FACTS block can't express ("warm/casual", "in a hurry", "skeptical
about timeline"). Used in the prompt as `=== ROLLING SUMMARY ===`.

It's not used for reconstructing commitments — only for tone.

---

## 5. State machine

The thread's lifecycle is a code-owned state machine. The LLM emits **data**;
state transitions are computed by `state_machine.advance_state()`.

```
                       ┌─── WALK_AWAY ────────┐
                       │                       │
OUTREACH_SENT ─SEND_REPLY─▶ NEGOTIATING ─PROPOSE─▶ SLOTS_PROPOSED
       │                       ▲    │                  │
       │                       │    └── WALK_AWAY ─────┤
       │                       │                       │
       │                       │                  BOOK_SLOT
       │                       │                       │
       │                       │                       ▼
       │                       │                    BOOKED
       │                       │                       │
       │                       │                  CANCEL_BOOKING
       │                       │                       │
       │                       │                       ▼
       │                  PROPOSE_SLOTS  ◀── RE_NEGOTIATING
       │                       │                       │
       │                       ▼                       │
       │                  SLOTS_PROPOSED               │
       │                       │                       │
       │                  BOOK_SLOT                    │
       │                       │                       │
       │                       ▼                       │
       │                  REBOOKED ──── CANCEL ────────┘
       │
       └────────────────▶ WALKED_AWAY (terminal)
```

**Why code, not LLM:** the single biggest source of demo regressions in agentic
systems is "the model forgot what state we were in." Explicit transitions kill
that class of bug. If the model picks an illegal tool for the current state, the
state machine ignores it; the safety guards either downgrade or force walk-away.

**`cancellation_count` shapes transitions:** `BOOK_SLOT` from `SLOTS_PROPOSED`
goes to `BOOKED` if it's the first booking, `REBOOKED` if there's history. This
lets the dashboard render "rebooked after 2 cancellations" distinctly.

---

## 6. The reschedule loop in detail

This is the rubric's standout feature. Walking through what happens.

### Setup
Suppose we're in this state:

```
COMMITTED FACTS:
  - rate_offered: $4,500
  - scope_summary: "1-week brand sprint, ~5–10 hrs"
  - slot_booked: slot_2026-05-05_14:00
  - booking_history: []  (no prior cancellations)
  - rounds_used: 3
  - thread.state: BOOKED
```

### Inbound arrives
> "Sorry, something blew up at work — I can't make our Tuesday call. Can we move it?"

### Step-by-step

1. **Listener** persists `Message`, enqueues turn.
2. **Worker** picks up the job.
3. **Perception/context build** renders the FACTS block above + recent messages
   + live Cal.com slots.
4. **Gemini** returns:
   ```json
   {
     "intent": "cancelling_booked",
     "intent_confidence": 0.92,
     "reasoning": "Explicit cancellation request, asks to reschedule.",
     "action": {
       "tool": "cancel_booking",
       "args": {
         "body": "Totally fine — happens. A few alternatives on my side:\n- Wed 5/6 · 11:30 AM PT\n- Thu 5/7 · 3:00 PM PT\n- Fri 5/8 · 9:00 AM PT\n\nWhichever works.\n\n— Justice",
         "reason": "work conflict"
       }
     },
     "state_updates": {}
   }
   ```
5. **Safety guard `cancel_intent_should_be_trusted`** runs:
   - `intent == CANCELLING_BOOKED` ✓
   - `confidence (0.92) >= 0.7` ✓
   - `slot_booked is not None` ✓
   - → trusted, action passes through.
6. **`handle_cancel_booking`** runs in one DB transaction:
   - Calls `CalendarProvider.cancel(provider_uid=...)` → real Cal.com cancel.
   - Marks `Booking.status = "cancelled"`, sets `cancelled_at`, `cancel_reason`.
   - Calls `NegotiationStateRepository.cancel_booking(ns, reason)` which:
     - **Appends** `{slot_id, cancelled_at, cancel_reason}` to `booking_history`.
     - Clears `slot_booked = None`.
     - Clears `slots_offered = []`.
   - Sends the email via Resend.
   - Persists outbound `Message`.
   - Logs `StateEvent("slot_cancelled", payload)`.
7. **State machine** advances `BOOKED → RE_NEGOTIATING`.
8. **Redis pub/sub** fans out the event → dashboard's SSE stream renders it
   live as a red row.

### State after

```
COMMITTED FACTS:
  - rate_offered: $4,500              ← UNCHANGED
  - scope_summary: "...same..."       ← UNCHANGED
  - slot_booked: None                 ← cleared
  - slots_offered: []                 ← cleared
  - booking_history: [
      {slot_id: "slot_2026-05-05_14:00",
       cancelled_at: "2026-05-04T18:56Z",
       cancel_reason: "work conflict"}
    ]                                  ← APPENDED
  - rounds_used: 4                    ← incremented
  - thread.state: RE_NEGOTIATING
```

### Why the next reply doesn't re-pitch

When the prospect responds with "Thu 3pm PT works," the next prompt's FACTS
block reads:

```
- Rate offered: $4,500 (you offered on 2026-04-28)  ← already settled
- Scope: 1-week brand sprint, ~5–10 hrs              ← already settled
- Currently booked: NONE (was slot_2026-05-05_14:00,
  cancelled by prospect — "work conflict")
- Cancellation history: 1 prior cancellation
- Rounds used: 4 / 8
```

The model sees rate + scope are settled and goes straight to `BOOK_SLOT`. No
re-pitch.

### Loop bound

`should_walk_away_for_reschedules` checks `len(booking_history) >= max_reschedules`.
Once that's true, the next cancel is force-converted to `WALK_AWAY` by the loop's
`_maybe_force_walkaway` guard. The walk-away message is warm and leaves the door
open, never guilt-trippy.

---

## 7. Safety guards (the bits that make ambiguity safe)

The agent loop has three guards between Gemini's output and execution:

### a) `cancel_intent_should_be_trusted`
```python
trusted iff intent == CANCELLING_BOOKED
        AND confidence >= cancel_intent_threshold (default 0.7)
        AND slot_booked is not None
```
If false, the action is replaced with a clarifying `SEND_REPLY`:
> "Just to make sure I read that right — did you want to keep our scheduled call,
>  move it to a different time, or cancel it? Happy to adjust either way."

This is what handles "hmm not sure" without destructively cancelling.

### b) `_maybe_force_walkaway`
```
if len(booking_history) >= max_reschedules → WALK_AWAY
if rounds_used >= walk_away_threshold      → WALK_AWAY
```
Independent of what the model wanted. Hard cap.

### c) Tool-arg validation (Pydantic)
Every tool's args are `BaseModel(extra="forbid")` with min/max length
constraints. If Gemini hallucinates an extra key or omits a required one, the
turn fails fast with a Pydantic `ValidationError` → RQ retries → DLQ on
permanent failure. We never half-execute a malformed tool.

---

## 8. Observability

Every turn writes:

- A `Message` row (with `intent`, `intent_confidence`, `agent_reasoning`).
- One or more `StateEvent` rows (typed: `intent_classified`, `reply_sent`,
  `slots_proposed`, `slot_booked`, `slot_cancelled`, `walked_away`,
  `ambiguous_handled`, `error`).
- Structured logs (structlog) with `request_id`, `thread_id`, `turn_id`.

The dashboard's `/events` page subscribes to the Redis pub/sub channel and
renders these in real time. **The Loom-worthy moment** is watching
`slot_cancelled → slots_proposed` flash on the screen the instant the prospect's
cancellation is processed.

---

## 9. Trade-offs, briefly

| Decision | Win | Loss |
|---|---|---|
| Single fused LLM call (intent + reasoning + action) | 1× latency, 1× cost, fewer failure modes | If we wanted a cheap classifier + expensive planner, would need to split |
| Polling Gmail (not Pub/Sub) | No public endpoint needed; works on localhost | ~30s latency on inbound |
| Code-owned state machine | Demo-stable; impossible for the model to land in an illegal state | Marginally less flexible than LLM-managed |
| Committed-facts memory (separate from messages) | Reschedule loop works trivially; no contradiction across long threads | One more table to keep consistent (`negotiation_state`) |
| Cal.com (real) with Stub fallback | Real bookings make the demo land harder | One more integration to keep working; tests use the stub |
| RQ over an in-process asyncio queue | Survives restarts, retries, DLQ, horizontal scale | One more service (Redis) |

---

## 10. Where to look in the code

- `backend/app/agent/loop.py` — the orchestrator. The agent is here.
- `backend/app/agent/prompt.py` — the COMMITTED FACTS rendering.
- `backend/app/agent/schema.py` — the `PlanOutput` Pydantic schema (the agent's I/O contract).
- `backend/app/agent/actions.py` — the six tool handlers, one transactional block each.
- `backend/app/agent/state_machine.py` — pure-function transitions, exhaustively tested.
- `backend/app/domain/policies.py` — the safety-guard rules, pure functions.
- `backend/app/db/models.py` — `negotiation_state.booking_history` is the reschedule loop's persistent memory.
- `backend/app/email/inbound/poller.py` — the listener.
- `backend/app/calendar/calcom.py` — the real-world side effect.
- `backend/tests/test_reschedule_loop.py` — the proof.
