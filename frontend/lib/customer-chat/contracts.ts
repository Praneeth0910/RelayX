export const CUSTOMER_CONVERSATION_STATUSES = [
  "NDR_RECEIVED", "CONTACT_PENDING", "ACTIVE", "REMINDER_SENT",
  "NEEDS_CLARIFICATION", "AWAITING_CONFIRMATION", "ACTION_PENDING",
  "HUMAN_QUEUE", "HUMAN_ACTIVE", "RESOLVED", "CLOSED_REFUSED", "OPTED_OUT",
] as const;

export type CustomerConversationStatus = (typeof CUSTOMER_CONVERSATION_STATUSES)[number];
export type CustomerLanguage = "en" | "hi" | "hinglish" | "ta";
export type CustomerScript = "LATIN" | "DEVANAGARI" | "TAMIL" | "MIXED" | "UNKNOWN";
export type CustomerMessageDirection = "INBOUND" | "OUTBOUND" | "SYSTEM";

/** RelayX web-chat display lifecycle; independent of legacy/provider processing metadata. */
export type CustomerMessageDisplayState =
  | "NOT_APPLICABLE"
  | "QUEUED"
  | "AVAILABLE"
  | "DISPLAYED"
  | "SUPPRESSED"
  | "UNKNOWN_OUTCOME"
  | "FAILED";

export interface CustomerPendingPrompt {
  kind: "REATTEMPT_SLOT";
  text: string;
  allowed_values: readonly ("morning" | "afternoon" | "evening")[];
}

/** Opaque server-owned projection of one currently confirmable proposal. */
export interface CustomerPendingProposal {
  proposal_id: string;
  status: "PENDING";
  expires_at: string;
}

export interface CustomerConversation {
  id: string;
  status: CustomerConversationStatus;
  language: CustomerLanguage | null;
  script?: CustomerScript | null;
  started_at: string;
  last_message_at: string | null;
  opted_out: boolean;
  pending_prompt?: CustomerPendingPrompt | null;
  /** Present only while a session-bound proposal is pending and unexpired. */
  pending_proposal?: CustomerPendingProposal | null;
}

export interface CustomerMessage {
  id: string;
  direction: CustomerMessageDirection;
  /** Null when the server redacts message text from this session's projection. */
  text: string | null;
  language: CustomerLanguage | null;
  created_at: string;
  display_state?: CustomerMessageDisplayState | null;
  displayed_at?: string | null;
}

export interface CustomerConversationResponse {
  conversation: CustomerConversation;
  messages: CustomerMessage[];
  request_id: string;
  mock_only?: boolean;
}

export interface SubmitCustomerMessageRequest {
  text: string;
  language_hint?: CustomerLanguage;
}

/** Immutable 202 queue-acceptance projection; it is not a delivery or TMS outcome. */
export interface SubmitCustomerMessageResponse {
  message_id: string;
  status: "QUEUED";
  request_id: string;
}

/** Authenticated render acknowledgement; DISPLAYED is not provider delivery. */
/** Persisted explicit customer confirmation; not proof of TMS acceptance. */
export interface ConfirmCustomerProposalResponse {
  proposal_id: string;
  status: "CONFIRMED";
  confirmed_at: string;
  replayed: boolean;
  request_id: string;
}

export interface AcknowledgeRenderedCustomerMessageResponse {
  message_id: string;
  status: "DISPLAYED";
  displayed_at: string;
  request_id: string;
}

export interface CustomerApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    retryable: boolean;
    request_id?: string | null;
    field_errors?: Array<{ field: string; code: string }>;
  };
}
