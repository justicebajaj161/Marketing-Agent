interface HistoryItem {
  slot_id: string;
  cancelled_at: string;
  cancel_reason: string | null;
}

export function BookingHistoryTimeline({
  history,
  currentlyBooked,
}: {
  history: HistoryItem[];
  currentlyBooked: string | null;
}) {
  return (
    <ol className="relative border-l border-line pl-4 space-y-3">
      {history.map((h, i) => (
        <li key={i} className="text-sm">
          <span className="absolute -left-[5px] mt-1.5 h-2 w-2 rounded-full bg-rose-500"></span>
          <div className="font-mono text-xs text-stone-700">{h.slot_id}</div>
          <div className="text-xs text-muted">
            cancelled {new Date(h.cancelled_at).toLocaleDateString()}
            {h.cancel_reason && ` — "${h.cancel_reason}"`}
          </div>
        </li>
      ))}
      {currentlyBooked && (
        <li className="text-sm">
          <span className="absolute -left-[5px] mt-1.5 h-2 w-2 rounded-full bg-emerald-500"></span>
          <div className="font-mono text-xs text-stone-700">{currentlyBooked}</div>
          <div className="text-xs text-emerald-700">currently booked</div>
        </li>
      )}
    </ol>
  );
}
