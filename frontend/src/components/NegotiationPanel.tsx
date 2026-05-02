import type { NegotiationStateOut, ThreadState } from "../api/types";
import { StateBadge } from "./StateBadge";
import { BookingHistoryTimeline } from "./BookingHistoryTimeline";

export function NegotiationPanel({
  ns,
  state,
}: {
  ns: NegotiationStateOut | null;
  state: ThreadState;
}) {
  if (!ns) {
    return (
      <div className="card p-4 text-sm text-muted">
        No negotiation state yet — fire the first outreach to start.
      </div>
    );
  }

  return (
    <div className="card p-4 space-y-4">
      <div className="flex items-center justify-between">
        <div className="text-xs uppercase tracking-wider text-muted">Negotiation state</div>
        <StateBadge state={state} />
      </div>

      <Row label="Rate offered">
        {ns.rate_offered != null ? `$${ns.rate_offered.toLocaleString()}` : <em className="text-muted">none yet</em>}
      </Row>
      <Row label="Allowed range">
        ${ns.rate_floor.toLocaleString()} – ${ns.rate_ceiling.toLocaleString()}
      </Row>
      {ns.last_rate_from_prospect != null && (
        <Row label="Prospect's number">${ns.last_rate_from_prospect.toLocaleString()}</Row>
      )}
      <Row label="Scope">{ns.scope_summary || <em className="text-muted">not pinned down</em>}</Row>

      <Row label="Slots offered">
        {ns.slots_offered.length === 0 ? (
          <em className="text-muted">none</em>
        ) : (
          <span className="font-mono text-xs">{ns.slots_offered.join(", ")}</span>
        )}
      </Row>
      <Row label="Currently booked">
        {ns.slot_booked ? (
          <span className="font-mono text-xs">{ns.slot_booked}</span>
        ) : (
          <em className="text-muted">none</em>
        )}
      </Row>

      <Row label="Rounds used">{ns.rounds_used}</Row>
      <Row label="Cancellations">{ns.booking_history.length}</Row>
      {ns.walked_away && (
        <div className="rounded-md bg-stone-100 px-3 py-2 text-xs text-stone-700">
          Agent has walked away from this thread.
        </div>
      )}

      {ns.booking_history.length > 0 && (
        <div>
          <div className="text-xs uppercase tracking-wider text-muted mb-2">Booking history</div>
          <BookingHistoryTimeline history={ns.booking_history} currentlyBooked={ns.slot_booked} />
        </div>
      )}
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-4 text-sm">
      <span className="text-muted">{label}</span>
      <span className="text-right">{children}</span>
    </div>
  );
}
