import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { listProspects, listThreads } from "../api/client";
import { StateBadge } from "../components/StateBadge";

export function ProspectList() {
  const prospects = useQuery({
    queryKey: ["prospects"],
    queryFn: listProspects,
    refetchInterval: 5_000,
  });
  const threads = useQuery({
    queryKey: ["threads"],
    queryFn: listThreads,
    refetchInterval: 5_000,
  });

  if (prospects.isLoading || threads.isLoading) return <div className="text-muted">Loading…</div>;

  return (
    <div className="space-y-6">
      <div className="flex items-baseline justify-between">
        <h1 className="text-2xl font-semibold tracking-tight">Threads</h1>
        <Link to="/new" className="btn btn-primary">
          + New outreach
        </Link>
      </div>

      <div className="card overflow-hidden">
        <table className="w-full text-sm">
          <thead className="bg-stone-50 text-xs uppercase tracking-wider text-muted">
            <tr>
              <th className="text-left p-3 font-medium">Prospect</th>
              <th className="text-left p-3 font-medium">Subject</th>
              <th className="text-left p-3 font-medium">State</th>
              <th className="text-left p-3 font-medium">Rate</th>
              <th className="text-left p-3 font-medium">Booking</th>
              <th className="text-left p-3 font-medium">Cancels</th>
              <th className="text-left p-3 font-medium">Last activity</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {(threads.data || []).map((t) => (
              <tr key={t.id} className="hover:bg-stone-50">
                <td className="p-3">
                  <div className="font-medium">{t.prospect_name || "—"}</div>
                  <div className="text-xs text-muted">{t.prospect_email}</div>
                </td>
                <td className="p-3 max-w-xs">
                  <Link to={`/threads/${t.id}`} className="hover:underline">
                    {t.subject}
                  </Link>
                </td>
                <td className="p-3">
                  <StateBadge state={t.state} />
                </td>
                <td className="p-3">
                  {t.rate_offered != null ? `$${t.rate_offered.toLocaleString()}` : "—"}
                </td>
                <td className="p-3 font-mono text-xs">{t.slot_booked || "—"}</td>
                <td className="p-3">{t.cancellations}</td>
                <td className="p-3 text-xs text-muted">
                  {t.last_inbound_at
                    ? new Date(t.last_inbound_at).toLocaleString()
                    : t.last_outbound_at
                    ? new Date(t.last_outbound_at).toLocaleString()
                    : "—"}
                </td>
              </tr>
            ))}
            {(threads.data || []).length === 0 && (
              <tr>
                <td colSpan={7} className="p-6 text-center text-muted">
                  No threads yet — start with{" "}
                  <Link to="/new" className="underline">
                    a new outreach
                  </Link>
                  .
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      <div>
        <h2 className="text-sm uppercase tracking-wider text-muted mb-2">All prospects</h2>
        <div className="card divide-y divide-line">
          {(prospects.data || []).map((p) => (
            <div key={p.id} className="flex items-center justify-between p-3 text-sm">
              <div>
                <div className="font-medium">{p.name || "—"}</div>
                <div className="text-xs text-muted">{p.email}</div>
              </div>
              <div className="text-xs text-muted">
                {p.thread_count} thread{p.thread_count === 1 ? "" : "s"}
              </div>
            </div>
          ))}
          {(prospects.data || []).length === 0 && (
            <div className="p-3 text-muted text-sm">No prospects yet.</div>
          )}
        </div>
      </div>
    </div>
  );
}
