import type {
  ConfirmCustomerProposalResponse,
  CustomerConversationResponse,
  SubmitCustomerMessageRequest,
  SubmitCustomerMessageResponse,
} from "./contracts";

function createInitialState(): CustomerConversationResponse {
  const now = Date.now();
  return {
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
        text: "A delivery reattempt is proposed for tomorrow afternoon. Review the option above and confirm only if it works for you.",
        allowed_values: ["morning", "afternoon", "evening"],
      },
      pending_proposal: {
        proposal_id: "demo-proposal-1001",
        status: "PENDING",
        expires_at: new Date(now + 15 * 60 * 1000).toISOString(),
      },
    },
    messages: [
      {
        id: "demo-customer-message-1001",
        direction: "OUTBOUND",
        text: "We can offer another delivery attempt tomorrow afternoon. Would you like to confirm this proposed option?",
        language: "en",
        created_at: "2026-12-25T08:31:00Z",
        display_state: null,
        displayed_at: null,
      },
    ],
    request_id: "mock-read-001",
    mock_only: true,
  };
}

export class CustomerChatMockError extends Error {
  constructor(
    readonly code: string,
    message: string,
    readonly status = 409,
  ) {
    super(message);
    this.name = "CustomerChatMockError";
  }
}

interface StoredConfirmation {
  proposalId: string;
  response: ConfirmCustomerProposalResponse;
}

let state = createInitialState();
const messageIdempotency = new Map<
  string,
  { payload: string; response: SubmitCustomerMessageResponse }
>();
const proposalIdempotency = new Map<string, StoredConfirmation>();
let sequence = 1;

const clone = <T,>(value: T): T => structuredClone(value);
const delay = () => new Promise<void>((resolve) => setTimeout(resolve, 30));

export function resetCustomerChatMock(): void {
  state = createInitialState();
  messageIdempotency.clear();
  proposalIdempotency.clear();
  sequence = 1;
}

export async function getMockCustomerConversation(): Promise<CustomerConversationResponse> {
  await delay();
  return clone(state);
}

/** Local-only imitation of the customer message endpoint; it never performs HTTP or CSRF exchange. */
export async function postMockCustomerMessage(
  body: SubmitCustomerMessageRequest,
  idempotencyKey: string,
): Promise<SubmitCustomerMessageResponse> {
  await delay();
  const text = body.text.trim();
  if (!text) {
    throw new CustomerChatMockError("VALIDATION_ERROR", "Enter a message before sending.", 422);
  }
  if (text.length > 2000) {
    throw new CustomerChatMockError(
      "MESSAGE_TOO_LONG",
      "Messages must be 2,000 characters or fewer.",
      422,
    );
  }
  if (!idempotencyKey.trim()) {
    throw new CustomerChatMockError(
      "IDEMPOTENCY_KEY_REQUIRED",
      "A message request key is required.",
      422,
    );
  }

  const previous = messageIdempotency.get(idempotencyKey);
  if (previous) {
    if (previous.payload !== text) {
      throw new CustomerChatMockError(
        "IDEMPOTENCY_KEY_REUSED",
        "This request key was already used with different content.",
      );
    }
    return clone(previous.response);
  }
  if (state.conversation.status === "OPTED_OUT") {
    throw new CustomerChatMockError(
      "OUTBOUND_SUPPRESSED",
      "This customer has opted out. The conversation cannot be restarted.",
    );
  }

  const createdAt = new Date().toISOString();
  const stop = text.toUpperCase() === "STOP";
  const response: SubmitCustomerMessageResponse = {
    message_id: `mock-message-${sequence}`,
    status: "QUEUED",
    request_id: `mock-submit-${sequence++}`,
  };
  state = {
    conversation: {
      ...state.conversation,
      status: stop ? "OPTED_OUT" : state.conversation.status,
      opted_out: stop || state.conversation.opted_out,
      pending_prompt: stop ? null : state.conversation.pending_prompt,
      pending_proposal: stop ? null : state.conversation.pending_proposal,
      last_message_at: createdAt,
    },
    messages: [
      ...state.messages,
      {
        id: response.message_id,
        direction: "INBOUND",
        text,
        language: body.language_hint ?? state.conversation.language,
        created_at: createdAt,
        display_state: null,
        displayed_at: null,
      },
    ],
    request_id: response.request_id,
    mock_only: true,
  };
  messageIdempotency.set(idempotencyKey, { payload: text, response: clone(response) });
  return clone(response);
}

/** Preview-only adapter. It accepts an opaque proposal ID and never creates an Action or TMS write. */
export async function confirmMockCustomerProposal(
  proposalId: string,
  idempotencyKey: string,
): Promise<ConfirmCustomerProposalResponse> {
  await delay();
  const id = proposalId.trim();
  if (!id) {
    throw new CustomerChatMockError(
      "PROPOSAL_ID_REQUIRED",
      "A proposal identifier is required.",
      400,
    );
  }
  if (!idempotencyKey.trim()) {
    throw new CustomerChatMockError(
      "IDEMPOTENCY_KEY_REQUIRED",
      "A confirmation request key is required.",
      400,
    );
  }

  const previous = proposalIdempotency.get(idempotencyKey);
  if (previous) {
    if (previous.proposalId !== id) {
      throw new CustomerChatMockError(
        "IDEMPOTENCY_CONFLICT",
        "This confirmation key belongs to a different proposal.",
      );
    }
    return { ...clone(previous.response), replayed: true };
  }

  const pending = state.conversation.pending_proposal;
  if (
    state.conversation.opted_out ||
    !pending ||
    pending.proposal_id !== id ||
    pending.status !== "PENDING"
  ) {
    throw new CustomerChatMockError(
      "CUSTOMER_PROPOSAL_NOT_PENDING",
      "This preview proposal is no longer pending.",
    );
  }

  const expiry = Date.parse(pending.expires_at);
  if (!Number.isFinite(expiry) || expiry <= Date.now()) {
    state = {
      ...state,
      conversation: {
        ...state.conversation,
        pending_prompt: null,
        pending_proposal: null,
      },
    };
    throw new CustomerChatMockError(
      "CUSTOMER_PROPOSAL_EXPIRED",
      "This preview proposal has expired. Request an updated option.",
    );
  }

  const response: ConfirmCustomerProposalResponse = {
    proposal_id: id,
    status: "CONFIRMED",
    confirmed_at: new Date().toISOString(),
    replayed: false,
    request_id: `mock-confirm-${sequence++}`,
  };
  state = {
    ...state,
    conversation: {
      ...state.conversation,
      pending_prompt: null,
      pending_proposal: null,
    },
    request_id: response.request_id,
    mock_only: true,
  };
  proposalIdempotency.set(idempotencyKey, {
    proposalId: id,
    response: clone(response),
  });
  return clone(response);
}
