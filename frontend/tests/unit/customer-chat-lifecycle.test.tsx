import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  AcknowledgeRenderedCustomerMessageResponse,
  CustomerConversationResponse,
  CustomerMessage,
  SubmitCustomerMessageRequest,
} from "@/lib/customer-chat/contracts";
import { CustomerApiClient, CustomerApiError } from "@/lib/customer-chat/api-client";
import {
  CustomerMessageSubmissionCoordinator,
  PendingCustomerSubmissionError,
} from "@/lib/customer-chat/submission-coordinator";
import { CustomerSessionMemory } from "@/lib/customer-chat/session-memory";
import { LiveCustomerChatPage } from "@/components/customer-chat/live-customer-chat";
import {
  CustomerMessageRenderAckQueue,
  useOutboundMessageRenderAcknowledgements,
} from "@/lib/customer-chat/render-ack";

const accepted = {
  message_id: "message-accepted-1",
  status: "QUEUED" as const,
  request_id: "request-accepted-1",
};

afterEach(() => {
  vi.unstubAllGlobals();
});

function message(
  id: string,
  direction: "INBOUND" | "OUTBOUND" | "SYSTEM",
  text: string | null = `${id} text`,
): CustomerMessage {
  return {
    id,
    direction,
    text,
    language: "en",
    created_at: "2026-12-25T08:00:00Z",
    display_state: null,
    displayed_at: null,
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
        idle_expires_at: "2026-12-25T09:00:00Z",
        absolute_expires_at: "2026-12-25T16:00:00Z",
        csrf_token: "csrf-from-session",
        csrf_expires_at: "2026-12-25T16:00:00Z",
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
        idle_expires_at: "2026-12-25T09:00:00Z",
        absolute_expires_at: "2026-12-25T16:00:00Z",
        csrf_token: "  ",
        csrf_expires_at: "2026-12-25T16:00:00Z",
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

  it("coalesces duplicate render acknowledgements and retains server DISPLAYED evidence", async () => {
    const queue = new CustomerMessageRenderAckQueue(() => "ack-key-1");
    let finish!: (response: AcknowledgeRenderedCustomerMessageResponse) => void;
    const pending = new Promise<AcknowledgeRenderedCustomerMessageResponse>((resolve) => { finish = resolve; });
    const acknowledge = vi.fn(() => pending);

    const first = queue.acknowledgeRendered("outbound-1", acknowledge);
    const second = queue.acknowledgeRendered("outbound-1", acknowledge);
    expect(first).toBe(second);
    await waitFor(() => expect(acknowledge).toHaveBeenCalledTimes(1));
    expect(acknowledge).toHaveBeenCalledWith("outbound-1", "ack-key-1");

    const displayed = {
      message_id: "outbound-1",
      status: "DISPLAYED" as const,
      displayed_at: "2026-12-25T08:45:00Z",
      request_id: "req_displayed",
    };
    await act(async () => {
      finish(displayed);
      await expect(first).resolves.toEqual(displayed);
    });

    expect(queue.hasAcknowledged("outbound-1")).toBe(true);
    expect(queue.getAcknowledgement("outbound-1")).toEqual(displayed);
    await expect(queue.acknowledgeRendered("outbound-1", acknowledge)).resolves.toEqual(displayed);
    expect(acknowledge).toHaveBeenCalledTimes(1);
  });

  it("reuses the render-ack idempotency key after a failed acknowledgement", async () => {
    const queue = new CustomerMessageRenderAckQueue(() => "ack-stable-key");
    const acknowledge = vi
      .fn()
      .mockRejectedValueOnce(new Error("temporary failure"))
      .mockResolvedValueOnce({
        message_id: "outbound-2",
        status: "DISPLAYED",
        displayed_at: "2026-12-25T08:46:00Z",
        request_id: "req_retry_ack",
      });

    await expect(queue.acknowledgeRendered("outbound-2", acknowledge)).rejects.toThrow(
      "temporary failure",
    );
    await expect(queue.acknowledgeRendered("outbound-2", acknowledge)).resolves.toMatchObject({
      message_id: "outbound-2",
      status: "DISPLAYED",
      displayed_at: "2026-12-25T08:46:00Z",
    });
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
          expect(_idempotencyKey).toBeTruthy();
          outboundWasInDom = Boolean(screen.getByText("outbound-1 text"));
          acknowledged.push(messageId);
          return {
            message_id: messageId,
            status: "DISPLAYED",
            displayed_at: "2026-12-25T08:47:00Z",
            request_id: "req_hook_ack",
          };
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
    const acknowledge = vi.fn().mockResolvedValue({
      message_id: "stale-outbound",
      status: "DISPLAYED",
      displayed_at: "2026-12-25T08:48:00Z",
      request_id: "req_stale",
    });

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

  it("keeps the same pending message key across session re-exchange", async () => {
    const memory = new CustomerSessionMemory();
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({
        conversation_id: "conversation-session-1",
        expires_at: "2026-12-25T16:00:00Z",
        idle_expires_at: "2026-12-25T09:00:00Z",
        absolute_expires_at: "2026-12-25T16:00:00Z",
        request_id: "exchange-1",
      }))
      .mockResolvedValueOnce(jsonResponse({
        conversation_id: "conversation-session-1",
        expires_at: "2026-12-25T16:00:00Z",
        idle_expires_at: "2026-12-25T09:00:00Z",
        absolute_expires_at: "2026-12-25T16:00:00Z",
        csrf_token: "csrf-first-session",
        csrf_expires_at: "2026-12-25T16:00:00Z",
        request_id: "session-1",
      }))
      .mockResolvedValueOnce(jsonResponse({
        conversation_id: "conversation-session-1",
        expires_at: "2026-12-25T16:00:00Z",
        idle_expires_at: "2026-12-25T09:30:00Z",
        absolute_expires_at: "2026-12-25T16:00:00Z",
        request_id: "exchange-2",
      }))
      .mockResolvedValueOnce(jsonResponse({
        conversation_id: "conversation-session-1",
        expires_at: "2026-12-25T16:00:00Z",
        idle_expires_at: "2026-12-25T09:30:00Z",
        absolute_expires_at: "2026-12-25T16:00:00Z",
        csrf_token: "csrf-second-session",
        csrf_expires_at: "2026-12-25T16:00:00Z",
        request_id: "session-2",
      }));
    const client = new CustomerApiClient({ baseUrl: "", fetchImpl: fetchMock });
    await client.exchangeSession({ token: "one-time-token-initial" });
    await memory.refresh(client);

    const coordinator = new CustomerMessageSubmissionCoordinator(() => "customer-message-key-replay");
    const payload: SubmitCustomerMessageRequest = {
      text: "Please try tomorrow afternoon.",
      language_hint: "en",
    };
    const send = vi.fn()
      .mockRejectedValueOnce(new TypeError("response was lost"))
      .mockResolvedValueOnce(accepted);

    await expect(coordinator.submit(payload, memory.requireCsrfToken(), send))
      .rejects.toThrow("response was lost");
    expect(coordinator.pendingIdempotencyKey).toBe("customer-message-key-replay");

    await client.exchangeSession({ token: "one-time-token-re-exchange" });
    await memory.refresh(client);
    await expect(coordinator.submit(payload, memory.requireCsrfToken(), send))
      .resolves.toEqual(accepted);

    expect(send).toHaveBeenNthCalledWith(1, payload, {
      idempotencyKey: "customer-message-key-replay",
      csrfToken: "csrf-first-session",
    });
    expect(send).toHaveBeenNthCalledWith(2, payload, {
      idempotencyKey: "customer-message-key-replay",
      csrfToken: "csrf-second-session",
    });
    expect(coordinator.pendingIdempotencyKey).toBeNull();
  });

  it("clears cached CSRF/session metadata on a 403 without losing the pending submission key", async () => {
    const memory = new CustomerSessionMemory();
    memory.setFromSessionResponse({
      conversation_id: "conversation-session-1",
      expires_at: "2026-12-25T16:00:00Z",
      idle_expires_at: "2026-12-25T09:00:00Z",
      absolute_expires_at: "2026-12-25T16:00:00Z",
      csrf_token: "csrf-to-clear",
      csrf_expires_at: "2026-12-25T16:00:00Z",
      request_id: "session-request",
    });
    const coordinator = new CustomerMessageSubmissionCoordinator(() => "preserve-this-key");
    const payload = { text: "Same logical customer message" };
    const error = new CustomerApiError({
      code: "CSRF_TOKEN_INVALID",
      message: "Refresh session CSRF token.",
      status: 403,
      retryable: false,
    });
    const send = vi.fn().mockRejectedValue(error);

    await expect(coordinator.submit(payload, memory.requireCsrfToken(), send))
      .rejects.toMatchObject({ status: 403 });
    expect(memory.clearForAuthorizationFailure(error)).toBe(true);
    expect(memory.getCsrfToken()).toBeNull();
    expect(memory.getAbsoluteExpiresAt()).toBeNull();
    expect(memory.getCsrfExpiresAt()).toBeNull();
    expect(coordinator.pendingIdempotencyKey).toBe("preserve-this-key");
  });


  it("updates the in-memory token only after the explicit CSRF rotation endpoint succeeds", async () => {
    const memory = new CustomerSessionMemory();
    memory.setFromSessionResponse({
      conversation_id: "conversation-session-1",
      expires_at: "2026-12-25T16:00:00Z",
      idle_expires_at: "2026-12-25T09:00:00Z",
      absolute_expires_at: "2026-12-25T16:00:00Z",
      csrf_token: "csrf-before-rotation",
      csrf_expires_at: "2026-12-25T16:00:00Z",
      request_id: "session-before-rotation",
    });
    const rotated = {
      conversation_id: "conversation-session-1",
      expires_at: "2026-12-25T16:00:00Z",
      idle_expires_at: "2026-12-25T09:30:00Z",
      absolute_expires_at: "2026-12-25T16:00:00Z",
      csrf_token: "csrf-after-rotation",
      csrf_expires_at: "2026-12-25T16:00:00Z",
      request_id: "session-after-rotation",
    };
    const rotateCsrfToken = vi.fn().mockResolvedValue(rotated);

    await expect(memory.rotate({ rotateCsrfToken })).resolves.toEqual(rotated);
    expect(rotateCsrfToken).toHaveBeenCalledWith("csrf-before-rotation");
    expect(memory.requireCsrfToken()).toBe("csrf-after-rotation");
    expect(memory.getIdleExpiresAt()).toBe(rotated.idle_expires_at);
    expect(memory.getAbsoluteExpiresAt()).toBe(rotated.absolute_expires_at);
    expect(memory.getCsrfExpiresAt()).toBe(rotated.csrf_expires_at);
  });

  it("locks the composer immediately on STOP and renders one final server-confirmed state", async () => {
    const sessionResponse = {
      conversation_id: "stop-conversation",
      expires_at: "2026-12-25T16:00:00Z",
      idle_expires_at: "2026-12-25T09:00:00Z",
      absolute_expires_at: "2026-12-25T16:00:00Z",
      csrf_token: "stop-csrf",
      csrf_expires_at: "2026-12-25T16:00:00Z",
      request_id: "stop-session",
    };
    const conversationResponse = (optedOut: boolean): CustomerConversationResponse => ({
      conversation: {
        id: "stop-conversation",
        status: optedOut ? "OPTED_OUT" : "ACTIVE",
        language: "en",
        script: "LATIN",
        started_at: "2026-12-25T08:00:00Z",
        last_message_at: null,
        opted_out: optedOut,
        pending_prompt: null,
      },
      messages: [],
      request_id: optedOut ? "stop-confirmed" : "stop-active",
    });

    let resolveWrite!: (response: Response) => void;
    const writeGate = new Promise<Response>((resolve) => {
      resolveWrite = resolve;
    });
    let conversationReads = 0;
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/customer/session") && init?.method === "GET") {
        return jsonResponse(sessionResponse);
      }
      if (url.endsWith("/api/v1/customer/conversation/messages") && init?.method === "POST") {
        return writeGate;
      }
      if (url.endsWith("/api/v1/customer/conversation") && init?.method === "GET") {
        conversationReads += 1;
        return jsonResponse(conversationResponse(conversationReads > 1));
      }
      return jsonResponse({ error: { code: "NOT_FOUND", message: "Not found", retryable: false } }, 404);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<LiveCustomerChatPage />);
    const composer = await screen.findByRole("textbox", { name: "Write a message" });
    await waitFor(() => expect(composer).not.toBeDisabled());

    fireEvent.change(composer, { target: { value: "STOP" } });
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));

    // The STOP lock must apply while the POST is still unresolved.
    await waitFor(() => expect(composer).toBeDisabled());
    expect(screen.queryByText("Messaging is switched off")).toBeNull();

    await act(async () => {
      resolveWrite(jsonResponse({
        message_id: "stop-message-1",
        status: "QUEUED",
        request_id: "stop-queued",
      }, 202));
    });

    await screen.findByText("Messaging is switched off");
    expect(screen.getAllByText("Messaging is switched off")).toHaveLength(1);
    expect(screen.queryByRole("textbox", { name: "Write a message" })).toBeNull();
    expect(screen.queryByTestId("customer-chat-notice")).toBeNull();
    expect(screen.queryByText(/opt-out request accepted/i)).toBeNull();
    expect(conversationReads).toBe(2);
  });

});
