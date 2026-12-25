export type ConversationStatus =
  | "NDR_RECEIVED"
  | "CONTACT_PENDING"
  | "ACTIVE"
  | "REMINDER_SENT"
  | "NEEDS_CLARIFICATION"
  | "AWAITING_CONFIRMATION"
  | "ACTION_PENDING"
  | "HUMAN_QUEUE"
  | "HUMAN_ACTIVE"
  | "RESOLVED"
  | "CLOSED_REFUSED"
  | "OPTED_OUT";

export type ActionStatus =
  | "PENDING"
  | "DISPATCHING"
  | "RETRY_SCHEDULED"
  | "UNKNOWN_OUTCOME"
  | "RECONCILING"
  | "ACCEPTED"
  | "REJECTED"
  | "HUMAN_REVIEW"
  | "CANCELLED";

export type DemoMessage = {
  id: string;
  direction: "INBOUND" | "OUTBOUND" | "SYSTEM";
  channel: "WHATSAPP" | "SMS" | "SYSTEM";
  senderLabel: string;
  sentAt: string;
  text: string;
};

export type DemoAction = {
  id: string;
  type: "REATTEMPT" | "ADDRESS_CORRECTION" | "PREPAID";
  status: ActionStatus;
  requestedAt: string;
  description: string;
};

export type DemoConversation = {
  id: string;
  displayId: string;
  status: ConversationStatus;
  statusUpdatedAt: string;
  startedAt: string;
  lastActivityAt: string;
  shipment: {
    maskedAwb: string;
    paymentMode: "COD" | "PREPAID";
    tmsSnapshot: string;
    tmsSnapshotAt: string;
  };
  ndr: {
    reasonCode: string;
    reasonLabel: string;
    attemptedAt: string;
    courierRemark: string;
  };
  owner: {
    reference: string;
    state: "ACTIVE" | "UNASSIGNED" | "RELEASED";
    reason: string;
    assignedAt: string;
  };
  latestOutcome: {
    title: string;
    summary: string;
    fields: Array<{ label: string; value: string }>;
  };
  actions: DemoAction[];
  messages: DemoMessage[];
};

const primaryConversation: DemoConversation = {
  id: "demo-conversation-1042",
  displayId: "CASE-•••-1042",
  status: "HUMAN_ACTIVE",
  statusUpdatedAt: "24 Dec 2026 · 10:44 AM",
  startedAt: "24 Dec 2026 · 10:32 AM",
  lastActivityAt: "24 Dec 2026 · 10:48 AM",
  shipment: {
    maskedAwb: "•••• ••4821",
    paymentMode: "COD",
    tmsSnapshot: "Out for delivery",
    tmsSnapshotAt: "24 Dec 2026 · 9:10 AM",
  },
  ndr: {
    reasonCode: "CUSTOMER_UNAVAILABLE",
    reasonLabel: "Customer unavailable",
    attemptedAt: "24 Dec 2026 · 9:08 AM",
    courierRemark: "Recipient not reached · redacted",
  },
  owner: {
    reference: "OPS-••07",
    state: "ACTIVE",
    reason: "Customer requested an operator follow-up.",
    assignedAt: "24 Dec 2026 · 10:44 AM",
  },
  latestOutcome: {
    title: "Next-day reattempt requested",
    summary: "The synthetic conversation records a customer preference for another delivery attempt.",
    fields: [
      { label: "Preferred window", value: "10:00 AM – 1:00 PM" },
      { label: "Customer intent", value: "REQUEST_REATTEMPT" },
      { label: "Validation", value: "DEMO · NOT VERIFIED" },
    ],
  },
  actions: [
    {
      id: "demo-action-01",
      type: "REATTEMPT",
      status: "ACCEPTED",
      requestedAt: "24 Dec 2026 · 10:45 AM",
      description: "The TMS request was accepted in this fixture. This is not proof of a successful delivery.",
    },
    {
      id: "demo-action-02",
      type: "ADDRESS_CORRECTION",
      status: "PENDING",
      requestedAt: "24 Dec 2026 · 10:47 AM",
      description: "A sample action remains pending review. No address has been changed.",
    },
  ],
  messages: [
    {
      id: "demo-message-01",
      direction: "SYSTEM",
      channel: "SYSTEM",
      senderLabel: "RelayX system",
      sentAt: "24 Dec 2026 · 10:32 AM",
      text: "A delivery exception was added to this synthetic case.",
    },
    {
      id: "demo-message-02",
      direction: "OUTBOUND",
      channel: "WHATSAPP",
      senderLabel: "RelayX assistant",
      sentAt: "24 Dec 2026 · 10:34 AM",
      text: "We could not complete the delivery attempt. Would you like to choose another delivery option?",
    },
    {
      id: "demo-message-03",
      direction: "INBOUND",
      channel: "WHATSAPP",
      senderLabel: "Customer",
      sentAt: "24 Dec 2026 · 10:39 AM",
      text: "I was not available earlier. Please try again tomorrow.",
    },
    {
      id: "demo-message-04",
      direction: "OUTBOUND",
      channel: "WHATSAPP",
      senderLabel: "RelayX assistant",
      sentAt: "24 Dec 2026 · 10:41 AM",
      text: "Understood. I have recorded your request for an operator to review.",
    },
    {
      id: "demo-message-05",
      direction: "INBOUND",
      channel: "WHATSAPP",
      senderLabel: "Customer",
      sentAt: "24 Dec 2026 · 10:46 AM",
      text: "Please keep the delivery window between 10 AM and 1 PM.",
    },
    {
      id: "demo-message-06",
      direction: "SYSTEM",
      channel: "SYSTEM",
      senderLabel: "RelayX system",
      sentAt: "24 Dec 2026 · 10:48 AM",
      text: "Synthetic transcript updated. No provider message was sent.",
    },
  ],
};

const emptyConversation: DemoConversation = {
  ...primaryConversation,
  id: "demo-empty",
  displayId: "CASE-•••-0000",
  messages: [],
  actions: [],
  latestOutcome: {
    title: "No structured outcome",
    summary: "This sample case has no outcome fixture.",
    fields: [],
  },
};

const conversations: Record<string, DemoConversation> = {
  [primaryConversation.id]: primaryConversation,
  [emptyConversation.id]: emptyConversation,
};

export type TranscriptPageResult =
  | {
      kind: "page";
      items: DemoMessage[];
      total: number;
      nextCursor: string | null;
    }
  | { kind: "empty"; total: 0 }
  | { kind: "error"; message: string };

export function getConversationFixture(id: string): DemoConversation | null {
  return conversations[id] ?? null;
}

export function getTranscriptPage(
  conversationId: string,
  cursor: string | null,
  limit = 3,
): TranscriptPageResult {
  const conversation = getConversationFixture(conversationId);

  if (!conversation) {
    return { kind: "error", message: "This demo case is not available in the local fixture set." };
  }

  if (!Number.isInteger(limit) || limit < 1 || limit > 20) {
    return { kind: "error", message: "The requested sample page size is invalid." };
  }

  if (conversation.messages.length === 0) {
    return { kind: "empty", total: 0 };
  }

  const offset = cursor === null ? 0 : Number(cursor);
  if (
    !Number.isInteger(offset) ||
    offset < 0 ||
    offset >= conversation.messages.length
  ) {
    return { kind: "error", message: "The sample transcript page could not be loaded." };
  }

  const items = conversation.messages.slice(offset, offset + limit);
  const nextOffset = offset + items.length;

  return {
    kind: "page",
    items,
    total: conversation.messages.length,
    nextCursor: nextOffset < conversation.messages.length ? String(nextOffset) : null,
  };
}
