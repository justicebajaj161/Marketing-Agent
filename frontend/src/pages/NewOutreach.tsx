import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";

import { createProspect, fireOutreach } from "../api/client";

export function NewOutreach() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [company, setCompany] = useState("");
  const [notes, setNotes] = useState("");

  const create = useMutation({
    mutationFn: async () => {
      const prospect = await createProspect({
        email,
        name: name || undefined,
        company: company || undefined,
        notes: notes || undefined,
      });
      const { thread_id } = await fireOutreach(prospect.id);
      return thread_id;
    },
    onSuccess: (threadId) => navigate(`/threads/${threadId}`),
  });

  return (
    <div className="max-w-xl space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">New outreach</h1>
        <p className="text-muted text-sm mt-1">
          The agent will send the first email immediately. Replies are picked up by the Gmail poller and the agent
          will respond automatically.
        </p>
      </div>

      <div className="card p-4 space-y-4">
        <Field label="Email *">
          <input
            className="input"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="prospect@example.com"
            required
          />
        </Field>
        <Field label="Name">
          <input
            className="input"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Priya Kapoor"
          />
        </Field>
        <Field label="Company">
          <input
            className="input"
            value={company}
            onChange={(e) => setCompany(e.target.value)}
            placeholder="Acme Inc."
          />
        </Field>
        <Field label="Notes (private)">
          <textarea
            className="input min-h-[72px]"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Any context the agent should know."
          />
        </Field>
        <div className="flex justify-end">
          <button
            className="btn btn-primary"
            disabled={!email || create.isPending}
            onClick={() => create.mutate()}
          >
            {create.isPending ? "Sending…" : "Send first email"}
          </button>
        </div>
        {create.isError && (
          <div className="text-xs text-rose-700">{(create.error as Error).message}</div>
        )}
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <div className="text-xs uppercase tracking-wider text-muted mb-1">{label}</div>
      {children}
    </label>
  );
}
