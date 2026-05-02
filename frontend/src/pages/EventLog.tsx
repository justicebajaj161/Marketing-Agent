import { useEventStream } from "../hooks/useEventStream";

export function EventLog() {
  const events = useEventStream(200);

  return (
    <div className="space-y-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Live events</h1>
        <p className="text-muted text-sm mt-1">
          Streaming from <code className="text-xs bg-stone-100 px-1 rounded">/api/events</code> via SSE. New
          events appear at the top in real time.
        </p>
      </div>

      <div className="card overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-stone-50 text-xs uppercase tracking-wider text-muted">
            <tr>
              <th className="text-left p-3 font-medium w-44">Time</th>
              <th className="text-left p-3 font-medium w-56">Event</th>
              <th className="text-left p-3 font-medium">Payload</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {events.length === 0 && (
              <tr>
                <td colSpan={3} className="p-6 text-center text-muted">
                  Waiting for events… (this stream stays open)
                </td>
              </tr>
            )}
            {events.map((e, i) => (
              <tr key={i} className="hover:bg-stone-50">
                <td className="p-3 font-mono text-xs text-muted">
                  {new Date(e.created_at).toLocaleTimeString()}
                </td>
                <td className="p-3 font-mono text-xs">
                  <span
                    className={
                      e.event_type === "slot_cancelled"
                        ? "pill bg-rose-100 text-rose-700"
                        : e.event_type === "slot_booked"
                        ? "pill bg-emerald-100 text-emerald-700"
                        : e.event_type === "slots_proposed"
                        ? "pill bg-blue-100 text-blue-700"
                        : e.event_type === "walked_away"
                        ? "pill bg-stone-200 text-stone-700"
                        : "pill bg-stone-100 text-stone-700"
                    }
                  >
                    {e.event_type}
                  </span>
                </td>
                <td className="p-3 font-mono text-xs text-stone-600 whitespace-pre-wrap break-all">
                  {JSON.stringify(e.payload, null, 0)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
