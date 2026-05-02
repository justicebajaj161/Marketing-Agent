import type { ThreadState } from "../api/types";

const PALETTE: Record<ThreadState, { bg: string; fg: string; label: string }> = {
  outreach_sent:   { bg: "bg-stone-100",   fg: "text-stone-700",   label: "outreach sent" },
  awaiting_reply:  { bg: "bg-stone-100",   fg: "text-stone-700",   label: "awaiting reply" },
  negotiating:     { bg: "bg-amber-100",   fg: "text-amber-800",   label: "negotiating" },
  slots_proposed:  { bg: "bg-blue-100",    fg: "text-blue-800",    label: "slots proposed" },
  booked:          { bg: "bg-emerald-100", fg: "text-emerald-800", label: "booked" },
  re_negotiating:  { bg: "bg-orange-100",  fg: "text-orange-800",  label: "re-negotiating" },
  rebooked:        { bg: "bg-emerald-100", fg: "text-emerald-800", label: "rebooked" },
  walked_away:     { bg: "bg-stone-200",   fg: "text-stone-700",   label: "walked away" },
  dead:            { bg: "bg-stone-200",   fg: "text-stone-700",   label: "dead" },
};

export function StateBadge({ state }: { state: ThreadState }) {
  const p = PALETTE[state] ?? PALETTE.dead;
  return <span className={`pill ${p.bg} ${p.fg}`}>{p.label}</span>;
}
