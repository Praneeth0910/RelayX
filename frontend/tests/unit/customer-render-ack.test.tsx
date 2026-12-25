import { act, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type {
  AcknowledgeRenderedCustomerMessageResponse,
  CustomerMessage,
} from "@/lib/customer-chat/contracts";
import {
  CustomerMessageRenderAckQueue,
  useOutboundMessageRenderAcknowledgements,
} from "@/lib/customer-chat/render-ack";

function displayed(messageId: string): AcknowledgeRenderedCustomerMessageResponse {
  return {
    message_id: messageId,
    status: "DISPLAYED",
    displayed_at: "2026-12-25T09:01:00Z",
    request_id: `request-${messageId}`,
  };
}

function outbound(messageId: string): CustomerMessage {
  return {
    id: messageId,
    direction: "OUTBOUND",
    text: `${messageId} text`,
    language: "en",
    created_at: "2026-12-25T09:00:00Z",
    display_state: "QUEUED",
  };
}

describe("CustomerMessageRenderAckQueue", () => {
  it("coalesces duplicate ACK requests and replays original DISPLAYED evidence", async () => {
    const queue = new CustomerMessageRenderAckQueue(() => "render-key-1");
    let finish!: (response: AcknowledgeRenderedCustomerMessageResponse) => void;
    const pending = new Promise<AcknowledgeRenderedCustomerMessageResponse>((resolve) => {
      finish = resolve;
    });
    const acknowledge = vi.fn(() => pending);
    const expected = displayed("outbound-1");

    const first = queue.acknowledgeRendered("outbound-1", acknowledge);
    const duplicate = queue.acknowledgeRendered("outbound-1", acknowledge);
    expect(first).toBe(duplicate);
    await waitFor(() => expect(acknowledge).toHaveBeenCalledTimes(1));

    await act(async () => {
      finish(expected);
      await expect(first).resolves.toEqual(expected);
    });

    expect(queue.hasAcknowledged("outbound-1")).toBe(true);
    expect(queue.getAcknowledgement("outbound-1")).toEqual(expected);
    await expect(queue.acknowledgeRendered("outbound-1", acknowledge)).resolves.toEqual(expected);
    expect(acknowledge).toHaveBeenCalledTimes(1);
  });

  it("reuses the same ACK idempotency key after an ambiguous response", async () => {
    const queue = new CustomerMessageRenderAckQueue(() => "render-key-retry");
    const acknowledge = vi.fn()
      .mockRejectedValueOnce(new TypeError("response lost"))
      .mockResolvedValueOnce(displayed("outbound-2"));

    await expect(queue.acknowledgeRendered("outbound-2", acknowledge)).rejects.toThrow(
      "response lost",
    );
    await expect(queue.acknowledgeRendered("outbound-2", acknowledge)).resolves.toEqual(
      displayed("outbound-2"),
    );
    expect(acknowledge).toHaveBeenNthCalledWith(1, "outbound-2", "render-key-retry");
    expect(acknowledge).toHaveBeenNthCalledWith(2, "outbound-2", "render-key-retry");
  });

  it("rejects mismatched ACK evidence instead of storing it", async () => {
    const queue = new CustomerMessageRenderAckQueue(() => "render-key-invalid");
    const acknowledge = vi.fn().mockResolvedValue(displayed("another-message"));

    await expect(queue.acknowledgeRendered("outbound-3", acknowledge)).rejects.toThrow(
      "RENDER_ACK_RESPONSE_INVALID",
    );
    expect(queue.hasAcknowledged("outbound-3")).toBe(false);
  });
});

describe("useOutboundMessageRenderAcknowledgements", () => {
  it("ACKs only outbound messages after their bubbles commit and surfaces displayed_at", async () => {
    const messages = [
      { ...outbound("inbound-1"), direction: "INBOUND" as const },
      outbound("outbound-1"),
    ];
    const onAcknowledged = vi.fn();
    const acknowledge = vi.fn(async (_conversationId: string, messageId: string) => {
      expect(screen.getByText("outbound-1 text")).toBeInTheDocument();
      return displayed(messageId);
    });

    function ChatFixture() {
      useOutboundMessageRenderAcknowledgements(
        "conversation-current",
        "conversation-current",
        messages,
        acknowledge,
        undefined,
        onAcknowledged,
      );
      return (
        <ol>
          {messages.map(item => (
            <li key={item.id}>{item.text ?? "Message unavailable."}</li>
          ))}
        </ol>
      );
    }

    render(<ChatFixture />);
    await waitFor(() => {
      expect(onAcknowledged).toHaveBeenCalledWith("outbound-1", displayed("outbound-1"));
    });
    expect(acknowledge).toHaveBeenCalledTimes(1);
  });

  it("does not ACK messages from a previous conversation", async () => {
    const acknowledge = vi.fn().mockResolvedValue(displayed("stale-message"));
    function ChatFixture() {
      useOutboundMessageRenderAcknowledgements(
        "conversation-new",
        "conversation-old",
        [outbound("stale-message")],
        acknowledge,
      );
      return <p>Current conversation</p>;
    }

    render(<ChatFixture />);
    await act(async () => { await Promise.resolve(); });
    expect(acknowledge).not.toHaveBeenCalled();
  });

  it("does not publish a stale ACK completion into a newly active conversation", async () => {
    let finish!: (response: AcknowledgeRenderedCustomerMessageResponse) => void;
    const pending = new Promise<AcknowledgeRenderedCustomerMessageResponse>((resolve) => {
      finish = resolve;
    });
    const acknowledge = vi.fn(() => pending);
    const onAcknowledged = vi.fn();

    function ChatFixture({
      activeConversationId,
      messagesConversationId,
    }: {
      activeConversationId: string;
      messagesConversationId: string;
    }) {
      useOutboundMessageRenderAcknowledgements(
        activeConversationId,
        messagesConversationId,
        [outbound("stale-outbound")],
        acknowledge,
        undefined,
        onAcknowledged,
      );
      return <p>Conversation {activeConversationId}</p>;
    }

    const view = render(
      <ChatFixture
        activeConversationId="conversation-old"
        messagesConversationId="conversation-old"
      />,
    );
    await waitFor(() => expect(acknowledge).toHaveBeenCalledTimes(1));

    // The rendered list still belongs to the previous conversation while
    // the new one is active; the old messages must not be acknowledged.
    view.rerender(
      <ChatFixture
        activeConversationId="conversation-new"
        messagesConversationId="conversation-old"
      />,
    );
    await waitFor(() => {
      expect(screen.getByText("Conversation conversation-new")).toBeInTheDocument();
    });

    await act(async () => {
      finish(displayed("stale-outbound"));
      await pending;
    });
    expect(onAcknowledged).not.toHaveBeenCalled();
  });

  it("renders nullable SYSTEM and INBOUND messages without ACK", async () => {
    const messages: CustomerMessage[] = [
      {
        id: "system-1",
        direction: "SYSTEM",
        text: null,
        language: null,
        created_at: "2026-12-25T09:00:00Z",
        display_state: null,
        displayed_at: null,
      },
      {
        id: "inbound-1",
        direction: "INBOUND",
        text: "Customer reply",
        language: "en",
        created_at: "2026-12-25T09:00:01Z",
        display_state: null,
        displayed_at: null,
      },
    ];
    const acknowledge = vi.fn().mockResolvedValue(displayed("unused"));
    function ChatFixture() {
      useOutboundMessageRenderAcknowledgements(
        "conversation-current",
        "conversation-current",
        messages,
        acknowledge,
      );
      return (
        <ol>
          {messages.map(item => (
            <li key={item.id}>{item.text ?? "Message unavailable."}</li>
          ))}
        </ol>
      );
    }

    render(<ChatFixture />);
    expect(screen.getByText("Message unavailable.")).toBeInTheDocument();
    expect(screen.getByText("Customer reply")).toBeInTheDocument();
    await act(async () => { await Promise.resolve(); });
    expect(acknowledge).not.toHaveBeenCalled();
  });
});
