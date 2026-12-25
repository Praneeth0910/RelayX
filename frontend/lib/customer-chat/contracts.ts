export const CUSTOMER_CONVERSATION_STATUSES = [
  "NDR_RECEIVED", "CONTACT_PENDING", "ACTIVE", "REMINDER_SENT",
  "NEEDS_CLARIFICATION", "AWAITING_CONFIRMATION", "ACTION_PENDING",
  "HUMAN_QUEUE", "HUMAN_ACTIVE", "RESOLVED", "CLOSED_REFUSED", "OPTED_OUT",
] as const;
export type CustomerConversationStatus=(typeof CUSTOMER_CONVERSATION_STATUSES)[number];
export type CustomerLanguage="en"|"hi"|"hinglish"|"ta";
export type CustomerScript="LATIN"|"DEVANAGARI"|"TAMIL"|"MIXED"|"UNKNOWN";
export type CustomerMessageDirection="INBOUND"|"OUTBOUND";
export type CustomerMessageProcessingState="PROVIDER_ACCEPTED"|"PROVIDER_REJECTED"|"UNKNOWN"|"SUPPRESSED";
export interface CustomerPendingPrompt{
  kind:"REATTEMPT_SLOT";
  text:string;
  allowed_values:readonly("morning"|"afternoon"|"evening")[];
}
export interface CustomerConversation{
  id:string;status:CustomerConversationStatus;language:CustomerLanguage|null;script:CustomerScript|null;
  started_at:string;last_message_at:string|null;opted_out:boolean;pending_prompt:CustomerPendingPrompt|null;
}
export interface CustomerMessage{
  id:string;direction:CustomerMessageDirection;text:string;language:CustomerLanguage|null;
  created_at:string;processing_state:CustomerMessageProcessingState|null;
}
export interface CustomerConversationResponse{
  conversation:CustomerConversation;messages:CustomerMessage[];request_id:string;
}
export interface SubmitCustomerMessageRequest{text:string;language_hint?:CustomerLanguage;}
/** Immutable 202 acceptance projection proposed by FORGE; it is not delivery state. */
export interface SubmitCustomerMessageResponse{message_id:string;status:"QUEUED";request_id:string;}
