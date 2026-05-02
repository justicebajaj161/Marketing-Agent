# Transcript 04 — Budget walk-away

> Demonstrates: when prospect's floor is above the configured ceiling, the agent
> walks away gracefully after a single counter — not a slow grind.

> Configuration: `min_rate=3000`, `budget_ceiling=6000`.

---

**[OUTBOUND · 2026-05-01 09:14 PT · agent: send_reply (outreach)]**

Hi Marcus,

Saw your work at Northwind — we're scoping a 1-week brand sprint and thought you might be the right fit. Refined logo, color/type, and a short guidelines doc, ~5–10 hours.

If something like that lands at the right moment, would love to share more.

— Justice

---

**[INBOUND · 2026-05-01 12:30 PT · intent: negotiating_rate (0.95)]**

Sounds reasonable — but my floor for senior brand work is $9,500 for a sprint that size. If that's in range I'm in.

— Marcus

---

> Internal: `last_rate_from_prospect = 9500`; ceiling = $6000.
> `domain.policies.should_walk_away_for_rate` returns `true` (9500 > 6000).
> Agent could also offer a final number to confirm there's no overlap. The prompt
> + state machine produce a single, graceful close.

**[OUTBOUND · 2026-05-01 12:31 PT · agent: walk_away · reason="prospect floor above ceiling"]**

Appreciate you being direct. Our budget for this one tops out at $6k, which doesn't get us there. Totally fair — wishing you a good rest of the week, and I'll keep you in mind for projects that fit.

— Justice

---

### Final state

| Field | Value |
|---|---|
| `state` | `WALKED_AWAY` |
| `walked_away` | `true` |
| `rate_offered` | `null` (never quoted a number — appropriate) |
| `last_rate_from_prospect` | `$9,500` |
| Tone | Warm, no pressure, no protracted negotiation. |
