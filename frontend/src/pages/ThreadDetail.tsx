import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";

import { getThread, sendCustomReply } from "../api/client";
import { MessageBubble } from "../components/MessageBubble";
import { NegotiationPanel } from "../components/NegotiationPanel";
import { StateBadge } from "../components/StateBadge";

export function ThreadDetail() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();

  const thread = useQuery({
    queryKey: ["thread", id],
    queryFn: () => getThread(id!),
    refetchInterval: 4_000,
    enabled: !!id,
  });

  const [customBody, setCustomBody] = useState("");
  const sendCustom = useMutation({
    mutationFn: (body: string) => sendCustomReply(id!, body),
    onSuccess: () => {
      setCustomBody("");
      qc.invalidateQueries({ queryKey: ["thread", id] });
    },
  });

  if (!id) return <div>Missing thread id</div>;
  if (thread.isLoading) return <div className="text-muted">Loading thread…</div>;
  if (thread.isError) return <div className="text-rose-700">Error loading thread.</div>;
  const t = thread.data!;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
      <div className="lg:col-span-2 space-y-4">
        <div>
          <Link to="/" className="text-xs text-muted hover:underline">
            ← all threads
          </Link>
          <h1 className="text-xl font-semibold mt-1">{t.subject}</h1>
          <div className="text-xs text-muted mt-1">
            {t.prospect_name && <span className="font-medium">{t.prospect_name} · </span>}
            {t.prospect_email}
          </div>
          <div className="mt-2">
            <StateBadge state={t.state} />
          </div>
        </div>

        {t.summary && (
          <div className="card p-4 text-xs">
            <div className="uppercase tracking-wider text-muted mb-1">Rolling summary</div>
            <div>{t.summary}</div>
          </div>
        )}

        <div className="space-y-3">
          {t.messages.map((m) => (
            <MessageBubble key={m.id} msg={m} />
          ))}
          {t.messages.length === 0 && (
            <div className="card p-4 text-muted text-sm">No messages yet.</div>
          )}
        </div>

        <div className="card p-4 space-y-2">
          <div className="text-xs uppercase tracking-wider text-muted">Send custom reply</div>
          <textarea
            className="input min-h-[88px]"
            placeholder="Type a message — bypasses the agent and sends directly."
            value={customBody}
            onChange={(e) => setCustomBody(e.target.value)}
          />
          <div className="flex justify-end">
            <button
              className="btn btn-primary"
              disabled={!customBody.trim() || sendCustom.isPending}
              onClick={() => sendCustom.mutate(customBody)}
            >
              {sendCustom.isPending ? "Sending…" : "Send"}
            </button>
          </div>
          {sendCustom.isError && (
            <div className="text-xs text-rose-700">
              {(sendCustom.error as Error).message}
            </div>
          )}
        </div>
      </div>

      <aside className="space-y-4">
        <NegotiationPanel ns={t.negotiation_state} state={t.state} />

        <div className="card p-4">
          <div className="text-xs uppercase tracking-wider text-muted mb-2">
            State events
          </div>
          <ol className="space-y-2 text-xs">
            {t.state_events.slice(-15).reverse().map((e) => (
              <li key={e.id} className="flex items-baseline gap-2">
                <span className="font-mono text-stone-700">{e.event_type}</span>
                <span className="text-muted">
                  {new Date(e.created_at).toLocaleTimeString()}
                </span>
              </li>
            ))}
          </ol>
        </div>
      </aside>
    </div>
  );
}
