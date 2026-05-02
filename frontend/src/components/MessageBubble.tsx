import type { MessageOut } from "../api/types";
import { IntentBadge } from "./IntentBadge";

export function MessageBubble({ msg }: { msg: MessageOut }) {
  const isInbound = msg.direction === "inbound";
  const time = new Date(msg.created_at).toLocaleString();

  return (
    <div className={`flex ${isInbound ? "justify-start" : "justify-end"}`}>
      <div
        className={`max-w-[80%] rounded-lg px-4 py-3 border text-sm whitespace-pre-wrap leading-relaxed ${
          isInbound
            ? "bg-white border-line"
            : "bg-stone-900 text-stone-50 border-stone-900"
        }`}
      >
        <div className={`flex items-center gap-2 text-xs mb-1 ${isInbound ? "text-muted" : "text-stone-300"}`}>
          <span className="font-medium">{isInbound ? "Prospect" : "Agent"}</span>
          <span>·</span>
          <span>{time}</span>
          {msg.intent && (
            <>
              <span>·</span>
              <IntentBadge intent={msg.intent} confidence={msg.intent_confidence} />
            </>
          )}
        </div>
        <div>{msg.body_text}</div>
      </div>
    </div>
  );
}
