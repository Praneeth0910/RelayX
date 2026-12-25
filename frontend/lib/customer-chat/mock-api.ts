import type { CustomerConversationResponse, SubmitCustomerMessageRequest, SubmitCustomerMessageResponse } from "./contracts";

const INITIAL: CustomerConversationResponse = {
  conversation: {
    id: "demo-customer-conversation-1001",
    status: "ACTIVE",
    language: "en",
    script: "LATIN",
    started_at: "2026-12-25T08:30:00Z",
    last_message_at: "2026-12-25T08:31:00Z",
    opted_out: false,
    pending_prompt: {
      kind: "REATTEMPT_SLOT",
      text: "Choose a time window that usually works for you. This is a preference, not a confirmed delivery change.",
      allowed_values: ["morning", "afternoon", "evening"],
    },
  },
  messages: [{
    id: "demo-customer-message-1001",
    direction: "OUTBOUND",
    text: "Hello. We could not complete your delivery today. Would you like to discuss one more delivery attempt?",
    language: "en",
    created_at: "2026-12-25T08:31:00Z",
    processing_state: null,
  }],
  request_id: "mock-read-001",
};

export class CustomerChatMockError extends Error {
  constructor(readonly code: string, message: string, readonly status = 409) {
    super(message);
    this.name = "CustomerChatMockError";
  }
}
let state = structuredClone(INITIAL);
const responses = new Map<string, {payload:string; response:SubmitCustomerMessageResponse}>();
let sequence = 1;
const clone = <T,>(value:T):T => structuredClone(value);
const delay = () => new Promise<void>((resolve) => setTimeout(resolve, 70));

export function resetCustomerChatMock(): void {
  state = clone(INITIAL);
  responses.clear();
  sequence = 1;
}
export async function getMockCustomerConversation(): Promise<CustomerConversationResponse> {
  await delay();
  return clone(state);
}

/** Explicit in-memory adapter for POST /api/v1/customer/messages. No network I/O. */
export async function postMockCustomerMessage(request:SubmitCustomerMessageRequest):Promise<SubmitCustomerMessageResponse>{
  await delay();
  const text = request.text.trim();
  if (!text) throw new CustomerChatMockError("VALIDATION_ERROR","Enter a message before sending.",422);
  if (text.length > 4000) throw new CustomerChatMockError("MESSAGE_TOO_LONG","Messages must be 4,000 characters or fewer.",422);
  if (!request.client_message_id) throw new CustomerChatMockError("IDEMPOTENCY_KEY_REQUIRED","A message request ID is required.",422);
  const previous = responses.get(request.client_message_id);
  if (previous) {
    if (previous.payload !== text) throw new CustomerChatMockError("IDEMPOTENCY_KEY_REUSED","This request ID was already used with different content.");
    return clone(previous.response);
  }
  if (state.conversation.status === "OPTED_OUT") {
    throw new CustomerChatMockError("OUTBOUND_SUPPRESSED","This customer has opted out. The conversation cannot be restarted.");
  }
  const createdAt = new Date().toISOString();
  const stop = text.toUpperCase() === "STOP";
  const confirmation = /^I confirm a delivery reattempt in the (morning|afternoon|evening) slot\.$/i.test(text);
  const status = stop ? "OPTED_OUT" : state.conversation.status;
  const response:SubmitCustomerMessageResponse = {
    message:{id:request.client_message_id,direction:"INBOUND",processing_state:"ACCEPTED_FOR_PROCESSING",created_at:createdAt},
    conversation:{id:state.conversation.id,status},
    request_id:`mock-message-${sequence++}`,
  };
  state = {
    conversation:{
      ...state.conversation,
      status,
      opted_out:stop || state.conversation.opted_out,
      pending_prompt:stop || confirmation ? null : state.conversation.pending_prompt,
      last_message_at:createdAt,
    },
    messages:[...state.messages,{
      id:response.message.id,direction:"INBOUND",text,language:state.conversation.language,
      created_at:createdAt,processing_state:"ACCEPTED_FOR_PROCESSING",
    }],
    request_id:response.request_id,
  };
  responses.set(request.client_message_id,{payload:text,response:clone(response)});
  return clone(response);
}
