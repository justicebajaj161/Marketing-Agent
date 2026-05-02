# Email Wake-Up Agent

An autonomous email outreach agent that talks to prospects, negotiates within a
configured budget, and books a call — built for production, not a demo.

The standout feature is the **reschedule loop**: when a prospect cancels a booked
call, the agent recognizes it, cancels the calendar booking, preserves all prior
context (rate, scope, agreements), and re-opens the negotiation gracefully. It
works N times in a row without the agent ever contradicting itself or sounding
like a different person.

---

## At a glance

| | |
|---|---|
| **Backend** | FastAPI · SQLAlchemy 2.0 (async) · Alembic |
| **Storage** | PostgreSQL 16 · Redis 7 |
| **Frontend** | React (Vite) · TypeScript · Tailwind · TanStack Query |
| **LLM** | Google Gemini 2.0 Flash (structured-output JSON) |
| **Email out** | Resend |
| **Email in** | Gmail API (OAuth2, polled every 30s with `historyId` watermark) |
| **Calendar** | Cal.com v2 (real bookings) — swappable Stub for offline/CI |
| **Containerization** | Docker · docker-compose · multi-stage Dockerfiles |

---

## Architecture

> **For the deep agent design** — perception/planning/action separation, why
> there isn't a separate "listener agent," memory layout, the reschedule loop in
> detail, safety guards — see [`Architecture.md`](./Architecture.md).
> This section is the system-shape overview.

```
┌─────────────────────────────────────────────────────────────────────┐
│  React SPA (Vite)                                                   │
│   prospect list · thread detail · new outreach                      │
│   config editor · live event log (SSE)                              │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ REST + SSE
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│  FastAPI app (uvicorn)                                              │
│   /api/prospects · /api/threads · /api/config · /api/events         │
│   /oauth/start · /oauth/callback · /health · /ready                 │
└─────────┬─────────────────────┬─────────────────────────┬───────────┘
          │ enqueue              │ read/write              │ pub
          ▼                     ▼                         ▼
┌──────────────┐         ┌──────────────┐          ┌──────────────────┐
│  Redis (RQ)  │         │  PostgreSQL  │          │  Redis pub/sub   │
└──────┬───────┘         └──────────────┘          └──────────────────┘
       ▲                        ▲
       │ poll                    │
       │                        │
┌──────────────────┐    ┌────────────────────────────────────────────┐
│ Gmail Poller     │    │  Agent Worker (RQ)                         │
│ (asyncio task)   │    │   PERCEPTION → CONTEXT → PLAN → ACT → PERSIST│
│  every 30s       │    └────────────────────────────────────────────┘
└──────────────────┘                  │
       │ history.list                 │ Adapters (DI'd)
       ▼                              ▼
┌──────────────────┐          ┌──────────────────────────────────────┐
│ Gmail API        │          │  - Gemini LLM                        │
└──────────────────┘          │  - Resend (outbound email)           │
                              │  - CalendarProvider (Cal.com|Stub)   │
                              └──────────────────────────────────────┘
```

Three runtime processes (`docker compose up`):
1. **api** — FastAPI; serves REST + SSE; hosts the Gmail poller as a lifespan task.
2. **worker** — RQ worker; runs the agent loop one inbound at a time.
3. **frontend** — Vite dev server (or nginx in prod).

Plus `postgres` and `redis` service containers.

### Agent turn (single Gemini call, structured output)

```
Inbound arrives → poller persists Message → enqueue agent-turn job
                                            │
                                            ▼
                  ┌─────────────────────────────────────┐
                  │ AgentTurn.run(thread, message)       │
                  │                                      │
                  │  PERCEPTION  load thread / ns / msgs │
                  │  CONTEXT     render COMMITTED FACTS  │
                  │  PLAN        ONE Gemini call →       │
                  │              {intent, confidence,    │
                  │               reasoning, action,     │
                  │               state_updates}         │
                  │                                      │
                  │  GUARDS      • cancel-trust check    │
                  │              • walk-away thresholds  │
                  │                                      │
                  │  ACT         dispatch tool handler   │
                  │              (transactional DB +     │
                  │               email + calendar)      │
                  │                                      │
                  │  PERSIST     state machine advance,  │
                  │              rounds++, summarize     │
                  │                                      │
                  │  PUBLISH     Redis → SSE → dashboard │
                  └─────────────────────────────────────┘
```

### Why "committed facts" memory matters

Most agents that fail the reschedule loop fail because they're asked to
"remember the rate" from raw email text. We don't.

- `messages` is the immutable transcript (audit trail).
- `negotiation_state` is the **committed-facts memory** — what the agent has bound
  itself to: `rate_offered`, `scope_summary`, `slots_offered`, `slot_booked`,
  `booking_history`. Mutated only by tool handlers, never reconstructed from text.

The prompt renders `negotiation_state` as a `=== COMMITTED FACTS ===` block. The
system prompt instructs: *never contradict this block*. When a prospect cancels,
only `slot_booked` and `slots_offered` clear — `rate_offered`, `scope_summary`,
and `booking_history` survive. So the next reply doesn't re-pitch the rate.

### State machine

```
OUTREACH_SENT → AWAITING_REPLY → NEGOTIATING | SLOTS_PROPOSED | WALKED_AWAY
NEGOTIATING → SLOTS_PROPOSED | WALKED_AWAY
SLOTS_PROPOSED → BOOKED | NEGOTIATING | WALKED_AWAY
BOOKED → RE_NEGOTIATING (on cancel) | (terminal success)
RE_NEGOTIATING → SLOTS_PROPOSED → REBOOKED → RE_NEGOTIATING (loop) | WALKED_AWAY
```

Code-owned. The LLM emits *data* updates; transitions are deterministic.

---

## Setup

### Prerequisites
- Docker + Docker Compose
- A Gmail account for the agent's inbox (we used `agenticemail2026@gmail.com`)
- A Google Cloud OAuth client (`credentials.json`, web app type, with
  `http://localhost:8000/oauth/callback` as an authorized redirect)
- Resend API key
- Cal.com API key + an event type id (we use a 30-min one)
- Gemini API key

### One-time

```bash
cp .env.example .env
# Fill in: GEMINI_API_KEY, RESEND_API_KEY, CALCOM_API_KEY,
#         CALCOM_EVENT_TYPE_ID, OAUTH_CALLBACK_URL.
# Drop credentials.json into the project root.

make build
make up
make migrate
```

Then visit:
- **Dashboard:** http://localhost:5173
- **API docs:** http://localhost:8000/docs

Click **Connect Gmail** in the dashboard (or visit `http://localhost:8000/oauth/start`)
to complete OAuth. The poller will start watching the connected inbox.

### Daily

```bash
make up         # bring up the stack
make logs       # tail logs from all services
make seed       # add a few demo prospects
make test       # run pytest (includes the headline reschedule test)
make down       # stop everything
make clean      # also remove volumes
```

### Production-shape locally

```bash
make prod-up    # uses docker-compose.prod.yml
                # frontend served by nginx, api without --reload
make prod-down
```

The same images deploy to Render, Fly, AWS ECS, or Kubernetes. SQL → managed
Postgres. Redis → managed Redis. Frontend → static host (the nginx image is
already built).

---

## Configuration

Two layers, intentionally separated:

- **`.env`** — secrets and environment-specific values. Git-ignored.
- **`config.yaml`** — agent behavior (gig copy, budget, tone, thresholds, slots).
  Editable via the **/config** dashboard page or by hand. Hot-reloaded on the next
  agent turn.

`config.yaml` excerpt:

```yaml
negotiation:
  budget_ceiling: 6000      # USD hard cap — never exceed
  min_rate: 3000            # below this, walk away politely
  opening_offer: 4000
  walk_away_threshold: 8    # rounds of no progress
  max_reschedules: 3        # cancellations before forced walk-away

agent:
  tone: "warm, sharp, low-pressure; founder voice not recruiter; concise; never pushy"
  signature: "— Justice"
  sender_name: "Justice"
```

---

## How the reschedule loop works (the headline feature)

When a prospect cancels:

1. The Gemini call returns `intent=cancelling_booked, confidence=0.92`.
2. The orchestrator's **trust guard** checks `slot_booked is not None` and
   `confidence >= 0.7` — otherwise it downgrades to a clarifying `send_reply`
   ("just to confirm — should I move our 10am Tue to a different time?").
3. `handle_cancel_booking()` runs in one DB transaction:
   - `CalendarProvider.cancel(...)` (Cal.com API).
   - `bookings.status = "cancelled"`, sets `cancelled_at`, `cancel_reason`.
   - `negotiation_state.slot_booked = None`, clears `slots_offered`.
   - **Appends** to `negotiation_state.booking_history` (never overwrites).
   - Logs `StateEvent("slot_cancelled")`.
4. Outbound email sent — typically with new slot proposals in the same body.
5. **Forced walk-away guard:** if `len(booking_history) >= max_reschedules`, the
   loop converts any next action into a polite `walk_away`.

The next turn's prompt now reads:

```
- Rate offered: $4,500 (you offered on 2026-04-28)
- Scope: 1-week brand sprint, ~5–10 hrs
- Currently booked: NONE (was Mon 5/4 10am, cancelled by prospect — "got pulled into a launch")
- Cancellation history: 1 prior cancellation
```

The model picks up exactly where it left off, with no repetition.

---

## Sample transcripts

See [`transcripts/`](./transcripts):

1. [`01_happy_path.md`](./transcripts/01_happy_path.md) — outreach → curiosity → rate → slots → booking
2. [`02_reschedule.md`](./transcripts/02_reschedule.md) — cancellation + clean rebooking (the showcase)
3. [`03_double_reschedule.md`](./transcripts/03_double_reschedule.md) — two cancellations → graceful walk-away
4. [`04_walk_away.md`](./transcripts/04_walk_away.md) — prospect floor above ceiling → polite close

---

## Tests

```bash
make test
```

Headline: `tests/test_reschedule_loop.py` runs the full loop with a `FakeLLM`
emitting scripted plans, asserting:
- `booking_history` accumulates one entry per cancellation.
- The agent's reply to a cancellation **never contains the rate** (no re-pitch).
- After `max_reschedules` cancellations, the next cancel is converted to walk-away.
- An ambiguous cancel ("hmm not sure") with no booked slot → clarifying reply,
  not destructive cancellation.

Plus pure-function tests for the state machine and the inbound parser
(quoted-reply stripping, MIME tree walking).

---

## Operations

- **Health:** `GET /health` (process up), `GET /ready` (DB + Redis reachable).
  Suitable for k8s liveness/readiness probes.
- **Idempotency:** every inbound is dedup'd by `gmail_message_id` (DB unique
  constraint). Every outbound stores `resend_message_id`. Repeated agent turns
  on the same message are no-ops.
- **Structured logs:** `structlog` JSON in prod, console in dev. Each request
  carries `request_id`; agent turns include `thread_id`.
- **Dead-letter queue:** RQ retries failed jobs with exponential backoff. Hard
  failures land in the failed-job registry for inspection.

---

## Trade-offs

- **Postgres over SQLite.** SQLite is fine for a take-home; Postgres removes the
  prod migration cliff. Same image runs locally.
- **Single Gemini call with structured output, not multi-step ReAct.** The action
  space is small (6 tools, 10 intents). JSON-schema-enforced output is
  deterministic enough; ReAct would multiply latency and failure modes.
- **Polling Gmail every 30s rather than Pub/Sub push.** Push needs a public
  endpoint and a day of yak-shaving. Polling with `historyId` watermarking is
  boring and correct.
- **Code-owned state machine.** LLM-only state management is the single biggest
  source of demo regressions. Explicit transitions kill that class of bug.
- **Cal.com over a calendar stub** (with a stub fallback). Real bookings make the
  demo land harder; the Stub provider keeps tests + offline demos clean.
- **No multi-tenant model yet.** Single-mailbox, single-user. The shape of the
  schema (prospects + threads + state) doesn't preclude tenancy; it's just not
  wired.

---

## What's next

- Domain authentication on Resend (DKIM/SPF) so we can send `from:` a real domain.
- Pub/Sub push for inbound (lower latency, cheaper at scale).
- Multi-tenant: scope all the tables by an `account_id`, add RBAC.
- Vector recall across prospects (cross-thread context retrieval).
- A/B'd opening-line variants with a small eval harness.
