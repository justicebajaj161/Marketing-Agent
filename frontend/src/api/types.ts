// Types mirror the backend Pydantic schemas. Keep aligned manually.

export type ThreadState =
  | "outreach_sent"
  | "awaiting_reply"
  | "negotiating"
  | "slots_proposed"
  | "booked"
  | "re_negotiating"
  | "rebooked"
  | "walked_away"
  | "dead";

export type Intent =
  | "interested"
  | "curious"
  | "objecting"
  | "negotiating_rate"
  | "proposing_time"
  | "accepting_time"
  | "cancelling_booked"
  | "declining"
  | "off_topic"
  | "silent";

export interface ProspectListItem {
  id: string;
  email: string;
  name: string | null;
  company: string | null;
  thread_count: number;
  last_state: ThreadState | null;
  rate_offered: number | null;
  slot_booked: string | null;
  cancellations: number;
}

export interface ThreadListItem {
  id: string;
  subject: string;
  state: ThreadState;
  prospect_id: string;
  prospect_email: string;
  prospect_name: string | null;
  rate_offered: number | null;
  slot_booked: string | null;
  cancellations: number;
  rounds_used: number;
  last_inbound_at: string | null;
  last_outbound_at: string | null;
}

export interface MessageOut {
  id: string;
  direction: "inbound" | "outbound";
  sender: string;
  recipient: string;
  subject: string | null;
  body_text: string;
  intent: Intent | null;
  intent_confidence: number | null;
  created_at: string;
}

export interface NegotiationStateOut {
  rate_offered: number | null;
  rate_floor: number;
  rate_ceiling: number;
  last_rate_from_prospect: number | null;
  scope_summary: string | null;
  slots_offered: string[];
  slot_booked: string | null;
  booking_history: Array<{
    slot_id: string;
    cancelled_at: string;
    cancel_reason: string | null;
  }>;
  rounds_used: number;
  walked_away: boolean;
}

export interface BookingOut {
  id: string;
  slot_id: string;
  slot_start_iso: string;
  status: "active" | "cancelled" | "superseded";
  cancelled_at: string | null;
  cancel_reason: string | null;
  created_at: string;
}

export interface StateEventOut {
  id: number;
  event_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface ThreadDetail {
  id: string;
  subject: string;
  state: ThreadState;
  summary: string;
  prospect_id: string;
  prospect_email: string;
  prospect_name: string | null;
  messages: MessageOut[];
  negotiation_state: NegotiationStateOut | null;
  bookings: BookingOut[];
  state_events: StateEventOut[];
}

export interface AppConfig {
  gig: { title: string; description: string; duration: string };
  negotiation: {
    budget_ceiling: number;
    min_rate: number;
    opening_offer: number;
    walk_away_threshold: number;
    max_reschedules: number;
  };
  agent: { tone: string; signature: string; sender_name: string; company_name: string };
  email: { reply_to: string; default_subject_prefix: string };
  calendar: {
    timezone: string;
    stub_slots: Array<{ id: string; start: string; label?: string }>;
  };
  llm: {
    model: string;
    temperature: number;
    summary_temperature: number;
    summarize_every_n_turns: number;
    max_recent_messages: number;
    max_response_tokens: number;
  };
  polling: { gmail_interval_seconds: number; gmail_initial_lookback_days: number };
  confidence: { cancel_intent_threshold: number };
}
