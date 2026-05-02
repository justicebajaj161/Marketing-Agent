import type { Intent } from "../api/types";

const COLOR: Record<Intent, string> = {
  interested:        "bg-emerald-50 text-emerald-700",
  curious:           "bg-blue-50 text-blue-700",
  objecting:         "bg-amber-50 text-amber-700",
  negotiating_rate:  "bg-amber-50 text-amber-700",
  proposing_time:    "bg-violet-50 text-violet-700",
  accepting_time:    "bg-emerald-50 text-emerald-700",
  cancelling_booked: "bg-rose-50 text-rose-700",
  declining:         "bg-stone-100 text-stone-700",
  off_topic:         "bg-stone-100 text-stone-700",
  silent:            "bg-stone-100 text-stone-700",
};

export function IntentBadge({ intent, confidence }: { intent: Intent; confidence?: number | null }) {
  const c = COLOR[intent] || "bg-stone-100 text-stone-700";
  return (
    <span className={`pill ${c} font-mono`}>
      {intent.replace(/_/g, " ")}
      {confidence != null && (
        <span className="ml-1 opacity-60">{(confidence * 100).toFixed(0)}%</span>
      )}
    </span>
  );
}
