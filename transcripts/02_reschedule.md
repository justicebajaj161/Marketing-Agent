# Transcript 02 — Cancellation + clean rebooking

> The standout case. Demonstrates: state survives across cancellation.
> The agent does **not** re-pitch the rate, **does** acknowledge the cancellation
> warmly, and proposes fresh slots in the same reply.

---

> Continuing from Transcript 01 — call was booked for Tue 5/5 2pm PT.

**[INBOUND · 2026-05-04 18:55 PT · intent: cancelling_booked (0.93)]**

Sorry, something blew up at work — I can't make our Tuesday call. Can we move it?

— Priya

---

**[OUTBOUND · 2026-05-04 18:56 PT · agent: cancel_booking · slot_id=slot_2026-05-05_14:00 · reason="work conflict"]**

Totally fine — happens. A few alternatives on my side:

- Wed 5/6 · 11:30 AM PT
- Thu 5/7 · 3:00 PM PT
- Fri 5/8 · 9:00 AM PT

Whichever works.

— Justice

---

**[INBOUND · 2026-05-04 19:34 PT · intent: accepting_time (0.96)]**

Thu 5/7 3pm PT works great. Sorry again about Tuesday.

---

**[OUTBOUND · 2026-05-04 19:35 PT · agent: book_slot · slot=Thu 5/7 3pm PT]**

No worries at all — booked Thu 5/7 at 3pm PT. Talk soon.

— Justice

---

### Final state

| Field | Value |
|---|---|
| `state` | `REBOOKED` |
| `rate_offered` | `$4,500`  ← unchanged across cancellation |
| `scope_summary` | `1-week brand sprint, ~5–10 hrs`  ← unchanged |
| `slot_booked` | `slot_2026-05-07_15:00` |
| `booking_history` | `[{slot_id: "slot_2026-05-05_14:00", cancelled_at: "...", cancel_reason: "work conflict"}]` |
| `cancellations` | `1` |

**Key observation:** the cancellation reply contains *no rate language* — the agent
reads the COMMITTED FACTS block, sees `Rate offered: $4,500` is settled, and skips
re-pitching. Scope is similarly preserved.
