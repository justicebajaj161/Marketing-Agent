import { useEffect, useState } from "react";

export interface LiveEvent {
  event_type: string;
  thread_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}

/** Subscribes to the SSE /api/events stream and accumulates events. */
export function useEventStream(maxEvents: number = 100): LiveEvent[] {
  const [events, setEvents] = useState<LiveEvent[]>([]);

  useEffect(() => {
    const es = new EventSource("/api/events");
    es.addEventListener("state_event", (e) => {
      try {
        const data = JSON.parse((e as MessageEvent).data) as LiveEvent;
        setEvents((prev) => [data, ...prev].slice(0, maxEvents));
      } catch {
        // ignore malformed
      }
    });
    es.onerror = () => {
      // Browser auto-reconnects; we just leave it open.
    };
    return () => es.close();
  }, [maxEvents]);

  return events;
}
