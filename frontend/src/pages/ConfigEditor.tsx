import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { getConfig, putConfig } from "../api/client";
import type { AppConfig } from "../api/types";

export function ConfigEditor() {
  const qc = useQueryClient();
  const cfg = useQuery({ queryKey: ["config"], queryFn: getConfig });
  const [draft, setDraft] = useState<AppConfig | null>(null);

  useEffect(() => {
    if (cfg.data) setDraft(JSON.parse(JSON.stringify(cfg.data)));
  }, [cfg.data]);

  const save = useMutation({
    mutationFn: (next: AppConfig) => putConfig(next),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["config"] }),
  });

  if (cfg.isLoading || !draft) return <div className="text-muted">Loading config…</div>;

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">Agent config</h1>
        <p className="text-muted text-sm mt-1">
          Live-edits <code className="text-xs bg-stone-100 px-1 rounded">config.yaml</code>. Changes apply on the
          next agent turn.
        </p>
      </div>

      <Section title="Gig">
        <Field label="Title">
          <input
            className="input"
            value={draft.gig.title}
            onChange={(e) => setDraft({ ...draft, gig: { ...draft.gig, title: e.target.value } })}
          />
        </Field>
        <Field label="Description">
          <textarea
            className="input min-h-[88px]"
            value={draft.gig.description}
            onChange={(e) =>
              setDraft({ ...draft, gig: { ...draft.gig, description: e.target.value } })
            }
          />
        </Field>
        <Field label="Duration">
          <input
            className="input"
            value={draft.gig.duration}
            onChange={(e) => setDraft({ ...draft, gig: { ...draft.gig, duration: e.target.value } })}
          />
        </Field>
      </Section>

      <Section title="Negotiation">
        <Grid>
          <NumberField
            label="Budget ceiling ($)"
            value={draft.negotiation.budget_ceiling}
            onChange={(v) =>
              setDraft({ ...draft, negotiation: { ...draft.negotiation, budget_ceiling: v } })
            }
          />
          <NumberField
            label="Min rate ($)"
            value={draft.negotiation.min_rate}
            onChange={(v) => setDraft({ ...draft, negotiation: { ...draft.negotiation, min_rate: v } })}
          />
          <NumberField
            label="Opening offer ($)"
            value={draft.negotiation.opening_offer}
            onChange={(v) =>
              setDraft({ ...draft, negotiation: { ...draft.negotiation, opening_offer: v } })
            }
          />
          <NumberField
            label="Walk-away threshold (rounds)"
            value={draft.negotiation.walk_away_threshold}
            onChange={(v) =>
              setDraft({ ...draft, negotiation: { ...draft.negotiation, walk_away_threshold: v } })
            }
          />
          <NumberField
            label="Max reschedules"
            value={draft.negotiation.max_reschedules}
            onChange={(v) =>
              setDraft({ ...draft, negotiation: { ...draft.negotiation, max_reschedules: v } })
            }
          />
        </Grid>
      </Section>

      <Section title="Agent voice">
        <Field label="Tone">
          <input
            className="input"
            value={draft.agent.tone}
            onChange={(e) => setDraft({ ...draft, agent: { ...draft.agent, tone: e.target.value } })}
          />
        </Field>
        <Grid>
          <Field label="Sender name">
            <input
              className="input"
              value={draft.agent.sender_name}
              onChange={(e) =>
                setDraft({ ...draft, agent: { ...draft.agent, sender_name: e.target.value } })
              }
            />
          </Field>
          <Field label="Signature">
            <input
              className="input"
              value={draft.agent.signature}
              onChange={(e) =>
                setDraft({ ...draft, agent: { ...draft.agent, signature: e.target.value } })
              }
            />
          </Field>
        </Grid>
      </Section>

      <div className="flex items-center justify-end gap-3">
        {save.isSuccess && <span className="text-xs text-emerald-700">Saved.</span>}
        {save.isError && (
          <span className="text-xs text-rose-700">{(save.error as Error).message}</span>
        )}
        <button className="btn btn-primary" onClick={() => save.mutate(draft)} disabled={save.isPending}>
          {save.isPending ? "Saving…" : "Save"}
        </button>
      </div>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="card p-4 space-y-3">
      <div className="text-xs uppercase tracking-wider text-muted">{title}</div>
      {children}
    </section>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block">
      <div className="text-xs text-muted mb-1">{label}</div>
      {children}
    </label>
  );
}

function NumberField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
}) {
  return (
    <Field label={label}>
      <input
        className="input"
        type="number"
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
      />
    </Field>
  );
}

function Grid({ children }: { children: React.ReactNode }) {
  return <div className="grid grid-cols-2 gap-3">{children}</div>;
}
