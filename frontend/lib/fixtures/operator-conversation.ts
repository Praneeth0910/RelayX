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

export const DEMO_NDR_REASON_CODES = [
  "CUSTOMER_NOT_REACHABLE",
  "FUTURE_DELIVERY_REQUESTED",
  "ADDRESS_ISSUE",
  "CUSTOMER_REFUSED",
  "COD_NOT_READY",
] as const;
export type DemoNdrReasonCode = (typeof DEMO_NDR_REASON_CODES)[number];

export type DemoAction = {
  id: string;
  type: "REATTEMPT" | "ADDRESS_CORRECTION" | "PREPAID";
  status: ActionStatus;
  requestedAt: string;
  description: string;
};

export type DemoProposal = {
  id: string;
  actionType: DemoAction["type"];
  state: "PENDING_CONFIRMATION" | "CONFIRMED_PREVIEW";
  proposedDate: string;
  proposedSlot: "morning" | "afternoon" | "evening";
  summary: string;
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
    reasonCode: DemoNdrReasonCode;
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
  proposal: DemoProposal | null;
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
    reasonCode: "CUSTOMER_NOT_REACHABLE",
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
  proposal: {
    id: "demo-proposal-1042",
    actionType: "REATTEMPT",
    state: "PENDING_CONFIRMATION",
    proposedDate: "25 Dec 2026",
    proposedSlot: "morning",
    summary: "Synthetic reattempt proposal for the customer's review. Confirmation changes this local preview only.",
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
  proposal: null,
  actions: [],
  latestOutcome: {
    title: "No structured outcome",
    summary: "This sample case has no outcome fixture.",
    fields: [],
  },
};

const queueCase103 = {
  ...primaryConversation,
  id: "demo-conversation-1043",
  displayId: "CASE-•••-1043",
  status: "HUMAN_QUEUE" as const,
  statusUpdatedAt: "24 Dec 2026 · 10:52 AM",
  startedAt: "24 Dec 2026 · 10:50 AM",
  lastActivityAt: "24 Dec 2026 · 10:52 AM",
  shipment: { ...primaryConversation.shipment, maskedAwb: "•••• ••7342" },
  owner: {
    reference: "UNASSIGNED",
    state: "UNASSIGNED" as const,
    reason: "This synthetic case is waiting for an operator.",
    assignedAt: "Not assigned",
  },
  proposal: null,
  actions: [],
  messages: [],
  latestOutcome: {
    title: "No structured outcome",
    summary: "No accepted action is present in this synthetic case.",
    fields: [],
  },
};

const queueCase104 = {
  ...primaryConversation,
  id: "demo-conversation-1044",
  displayId: "CASE-•••-1044",
  status: "AWAITING_CONFIRMATION" as const,
  statusUpdatedAt: "24 Dec 2026 · 11:03 AM",
  startedAt: "24 Dec 2026 · 10:58 AM",
  lastActivityAt: "24 Dec 2026 · 11:03 AM",
  shipment: { ...primaryConversation.shipment, maskedAwb: "•••• ••9156", paymentMode: "PREPAID" as const },
  owner: { ...primaryConversation.owner, reference: "OPS-••12", state: "ACTIVE" as const },
  proposal: {
    id: "demo-proposal-1044",
    actionType: "REATTEMPT" as const,
    state: "PENDING_CONFIRMATION" as const,
    proposedDate: "26 Dec 2026",
    proposedSlot: "afternoon" as const,
    summary: "Synthetic customer-confirmable reattempt request. No delivery action is sent from this view.",
  },
  actions: [],
  messages: [],
  latestOutcome: {
    title: "Awaiting customer confirmation",
    summary: "This synthetic case has no confirmed shipment action.",
    fields: [{ label: "Validation", value: "DEMO · NOT VERIFIED" }],
  },
};

const queueCase105 = {
  ...primaryConversation,
  id: "demo-conversation-1045",
  displayId: "CASE-•••-1045",
  status: "OPTED_OUT" as const,
  statusUpdatedAt: "24 Dec 2026 · 11:18 AM",
  startedAt: "24 Dec 2026 · 11:11 AM",
  lastActivityAt: "24 Dec 2026 · 11:18 AM",
  shipment: { ...primaryConversation.shipment, maskedAwb: "•••• ••2084" },
  owner: {
    ...primaryConversation.owner,
    reference: "UNASSIGNED",
    state: "RELEASED" as const,
    reason: "STOP is recorded in this local synthetic fixture.",
  },
  proposal: null,
  actions: [],
  messages: [],
  latestOutcome: {
    title: "Customer opted out",
    summary: "This is a local STOP example only. It is not a real suppression record.",
    fields: [{ label: "Validation", value: "SYNTHETIC FIXTURE" }],
  },
};

const conversations: Record<string, DemoConversation> = {
  [primaryConversation.id]: primaryConversation,
  [emptyConversation.id]: emptyConversation,
  [queueCase103.id]: queueCase103,
  [queueCase104.id]: queueCase104,
  [queueCase105.id]: queueCase105,
};

export type DemoQueueFilters = {
  query?: string;
  status?: ConversationStatus | "ALL";
  owner?: "ALL" | "ASSIGNED" | "UNASSIGNED";
};

export function getQueueFixtures(filters: DemoQueueFilters = {}): DemoConversation[] {
  const query = filters.query?.trim().toLowerCase() ?? "";
  return Object.values(conversations)
    .filter((item) => item.id !== "demo-empty")
    .filter((item) => filters.status === undefined || filters.status === "ALL" || item.status === filters.status)
    .filter((item) =>
      filters.owner === undefined || filters.owner === "ALL" ||
      (filters.owner === "ASSIGNED" ? item.owner.state === "ACTIVE" : item.owner.state !== "ACTIVE"))
    .filter((item) => !query || [
      item.displayId,
      item.shipment.maskedAwb,
      item.ndr.reasonCode,
      item.ndr.reasonLabel,
      item.owner.reference,
    ].some((value) => value.toLowerCase().includes(query)))
    .sort((a, b) => {
      const aTime = Date.parse(a.lastActivityAt.replace(" · ", " "));
      const bTime = Date.parse(b.lastActivityAt.replace(" · ", " "));
      return (Number.isFinite(bTime) ? bTime : 0) - (Number.isFinite(aTime) ? aTime : 0);
    })
    .map((item) => structuredClone(item));
}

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
