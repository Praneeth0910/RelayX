import { act, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CustomerMessage, SubmitCustomerMessageRequest } from "@/lib/customer-chat/contracts";
import { CustomerApiClient, CustomerApiError } from "@/lib/customer-chat/api-client";
import {
  CustomerMessageSubmissionCoordinator,
  PendingCustomerSubmissionError,
} from "@/lib/customer-chat/submission-coordinator";
import { CustomerSessionMemory } from "@/lib/customer-chat/session-memory";
import {
  CustomerMessageRenderAckQueue,
  useOutboundMessageRenderAcknowledgements,
} from "@/lib/customer-chat/render-ack";

const accepted = {
  message_id: "message-accepted-1",
  status: "QUEUED" as const,
  request_id: "request-accepted-1",
};

function message(id: string, direction: "INBOUND" | "OUTBOUND"): CustomerMessage {
  return {
    id,
    direction,
    text: `${id} text`,
    language: "en",
    created_at: "2026-12-25T08:00:00Z",
    processing_state: null,
  };
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("customer chat frontend lifecycle boundaries", () => {
  it("keeps CSRF material in memory and refreshes it only from the session endpoint", async () => {
    const memory = new CustomerSessionMemory();
    expect(memory.getCsrfToken()).toBeNull();
    expect(() => memory.requireCsrfToken()).toThrow("CSRF_TOKEN_REQUIRED");

    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(
      jsonResponse({
        conversation_id: "conversation-session-1",
        expires_at: "2026-12-25T16:00:00Z",
        csrf_token: "csrf-from-session",
        request_id: "session-request-1",
      }),
    );
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });

    const session = await memory.refresh(client);
    expect(memory.requireCsrfToken()).toBe("csrf-from-session");
    expect(memory.getExpiresAt()).toBe(session.expires_at);
    expect(fetchMock).toHaveBeenCalledWith("/api/v1/customer/session", {
      method: "GET",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
    });

    memory.clear();
    expect(memory.getCsrfToken()).toBeNull();
    expect(memory.getExpiresAt()).toBeNull();
  });

  it("rejects an empty CSRF token rather than caching a fabricated value", () => {
    const memory = new CustomerSessionMemory();
    expect(() =>
      memory.setFromSessionResponse({
        conversation_id: "conversation-session-1",
        expires_at: "2026-12-25T16:00:00Z",
        csrf_token: "  ",
        request_id: "session-request-1",
      }),
    ).toThrow("did not contain a CSRF token");
  });

  it("reuses the exact idempotency key after an ambiguous transport failure and CSRF refresh", async () => {
    const coordinator = new CustomerMessageSubmissionCoordinator(() => "stable-key-1");
    const payload: SubmitCustomerMessageRequest = {
      text: "Please try tomorrow afternoon.",
      language_hint: "en",
    };
    const send = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("network connection was interrupted"))
      .mockResolvedValueOnce(accepted);

    await expect(coordinator.submit(payload, "csrf-1", send)).rejects.toThrow(
      "network connection was interrupted",
    );
    expect(coordinator.pendingIdempotencyKey).toBe("stable-key-1");

    await expect(coordinator.submit(payload, "csrf-rotated", send)).resolves.toEqual(accepted);
    expect(send).toHaveBeenNthCalledWith(1, payload, {
      idempotencyKey: "stable-key-1",
      csrfToken: "csrf-1",
    });
    expect(send).toHaveBeenNthCalledWith(2, payload, {
      idempotencyKey: "stable-key-1",
      csrfToken: "csrf-rotated",
    });
    expect(coordinator.pendingIdempotencyKey).toBeNull();
  });

  it("blocks a changed payload while the previous submission outcome is unknown", async () => {
    const coordinator = new CustomerMessageSubmissionCoordinator(() => "stable-key-2");
    const send = vi.fn().mockRejectedValue(new TypeError("request timed out"));

    await expect(
      coordinator.submit({ text: "same request" }, "csrf", send),
    ).rejects.toThrow("request timed out");

    await expect(
      coordinator.submit({ text: "different request" }, "csrf", send),
    ).rejects.toBeInstanceOf(PendingCustomerSubmissionError);

    expect(send).toHaveBeenCalledTimes(1);
    expect(coordinator.pendingIdempotencyKey).toBe("stable-key-2");
  });

  it("clears a key only after an explicit definitive 409 resolution", async () => {
    let sequence = 0;
    const coordinator = new CustomerMessageSubmissionCoordinator(
      () => `new-key-${++sequence}`,
    );
    const send = vi.fn().mockRejectedValueOnce(
      new CustomerApiError({
        code: "IDEMPOTENCY_KEY_REUSED",
        message: "The key was already used with different content.",
        status: 409,
        retryable: false,
      }),
    ).mockRejectedValueOnce(new TypeError("new request timed out"));

    await expect(
      coordinator.submit({ text: "message with conflict" }, "csrf", send),
    ).rejects.toMatchObject({ code: "IDEMPOTENCY_KEY_REUSED", status: 409 });
    expect(coordinator.pendingIdempotencyKey).toBe("new-key-1");

    coordinator.abandon("new-key-1");
    await expect(
      coordinator.submit({ text: "corrected message" }, "csrf", send),
    ).rejects.toThrow("new request timed out");
    expect(send).toHaveBeenNthCalledWith(1, { text: "message with conflict" }, {
      idempotencyKey: "new-key-1",
      csrfToken: "csrf",
    });
    expect(send).toHaveBeenNthCalledWith(2, { text: "corrected message" }, {
      idempotencyKey: "new-key-2",
      csrfToken: "csrf",
    });
  });

  it("coalesces duplicate render acknowledgements and remembers success", async () => {
    const queue = new CustomerMessageRenderAckQueue(() => "ack-key-1");
    let finish!: () => void;
    const acknowledge = vi.fn(
      (_messageId: string, _idempotencyKey: string) =>
        new Promise<void>((resolve) => { finish = resolve; }),
    );

    const first = queue.acknowledgeRendered("outbound-1", acknowledge);
    const second = queue.acknowledgeRendered("outbound-1", acknowledge);
    expect(first).toBe(second);
    await waitFor(() => expect(acknowledge).toHaveBeenCalledTimes(1));
    expect(acknowledge).toHaveBeenCalledWith("outbound-1", "ack-key-1");

    await act(async () => {
      finish();
      await first;
    });

    expect(queue.hasAcknowledged("outbound-1")).toBe(true);
    await queue.acknowledgeRendered("outbound-1", acknowledge);
    expect(acknowledge).toHaveBeenCalledTimes(1);
  });

  it("reuses the render-ack idempotency key after a failed acknowledgement", async () => {
    const queue = new CustomerMessageRenderAckQueue(() => "ack-stable-key");
    const acknowledge = vi
      .fn()
      .mockRejectedValueOnce(new Error("temporary failure"))
      .mockResolvedValueOnce(undefined);

    await expect(queue.acknowledgeRendered("outbound-2", acknowledge)).rejects.toThrow(
      "temporary failure",
    );
    await queue.acknowledgeRendered("outbound-2", acknowledge);
    expect(acknowledge).toHaveBeenNthCalledWith(1, "outbound-2", "ack-stable-key");
    expect(acknowledge).toHaveBeenNthCalledWith(2, "outbound-2", "ack-stable-key");
  });

  it("acknowledges only outbound messages after their message DOM has committed", async () => {
    const messages = [message("inbound-1", "INBOUND"), message("outbound-1", "OUTBOUND")];
    const acknowledged: string[] = [];
    let outboundWasInDom = false;

    function ChatFixture() {
      useOutboundMessageRenderAcknowledgements(
        "conversation-active",
        "conversation-active",
        messages,
        async (_conversationId, messageId, _idempotencyKey) => {
          outboundWasInDom = Boolean(screen.getByText("outbound-1 text"));
          acknowledged.push(messageId);
        },
      );
      return (
        <ol>
          {messages.map((item) => <li key={item.id}>{item.text}</li>)}
        </ol>
      );
    }

    render(<ChatFixture />);

    await waitFor(() => expect(acknowledged).toEqual(["outbound-1"]));
    expect(outboundWasInDom).toBe(true);
  });

  it("does not acknowledge stale messages when active and message conversations differ", async () => {
    const messages = [message("stale-outbound", "OUTBOUND")];
    const acknowledge = vi.fn().mockResolvedValue(undefined);

    function ChatFixture() {
      useOutboundMessageRenderAcknowledgements(
        "conversation-new",
        "conversation-old",
        messages,
        acknowledge,
      );
      return <p>new conversation</p>;
    }

    render(<ChatFixture />);
    await act(async () => { await Promise.resolve(); });
    expect(acknowledge).not.toHaveBeenCalled();
  });
});
