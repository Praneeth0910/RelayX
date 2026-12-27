import { describe, expect, it, vi } from "vitest";
import { OperatorApiClient, OperatorApiError } from "@/lib/ops/api-client";
import { InMemoryOperatorAccessTokenProvider } from "@/lib/ops/session-memory";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function detailResponse() {
  return {
    conversation: {
      id: "conversation-1",
      status: "HUMAN_ACTIVE",
      language: "en",
      script: "LATIN",
      started_at: "2026-12-25T08:00:00Z",
      last_message_at: null,
      closed_at: null,
      reminder_count: 0,
      updated_at: "2026-12-25T08:30:00Z",
      human_owner: { operator_ref: "operator-1" },
      intervention_status: "ACTIVE",
    },
    shipment: {
      masked_awb: null,
      awb_display_state: "UNAVAILABLE",
      tms_status: null,
      tms_status_state: "UNAVAILABLE",
      tms_status_as_of: null,
      payment_mode: null,
    },
    ndr: {
      reason_code: "CUSTOMER_NOT_REACHABLE",
      attempt_no: null,
      attempted_at: null,
      occurred_at: "2026-12-25T07:55:00Z",
      courier_remark_redacted: null,
    },
    messages: { items: [], limit: 20, next_cursor: null, has_more: false },
    latest_outcome: null,
    actions: [],
    actions_truncated: false,
    request_id: "r1",
  };
}

describe("OperatorApiClient", () => {
  it("uses an injected short-lived bearer for the existing detail route", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse(detailResponse()));
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock });

    await client.getConversationDetail("conversation/1", { messageLimit: 20 });

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/ops/conversations/conversation%2F1?message_limit=20",
      expect.objectContaining({
        credentials: "omit",
        headers: expect.objectContaining({ Authorization: "Bearer signed-operator-token" }),
      }),
    );
  });

  it("fails closed when there is no approved operator token source", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    const fetchMock = vi.fn<typeof fetch>();
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock });

    await expect(client.listBrands()).rejects.toMatchObject({
      name: "OperatorApiError",
      code: "OPERATOR_SESSION_REQUIRED",
      status: 401,
    } satisfies Partial<OperatorApiError>);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("posts takeover with the server's required idempotency key", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse({
      conversation: {
        id: "conversation-1",
        status: "HUMAN_ACTIVE",
        human_owner: { operator_ref: "operator-1" },
        updated_at: "2026-12-25T08:30:00Z",
      },
      intervention: {
        id: "intervention-1",
        status: "ACTIVE",
        reason_code: "COMPLEX_CASE",
        released_at: null,
      },
      request_id: "r2",
    }));
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock });

    await client.takeover("conversation-1", "CUSTOMER_REQUEST", "takeover-key");

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/v1/ops/conversations/conversation-1/takeover",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ reason: "CUSTOMER_REQUEST" }),
        headers: expect.objectContaining({
          Authorization: "Bearer signed-operator-token",
          "Idempotency-Key": "takeover-key",
        }),
      }),
    );
  });
  it("rejects legacy timeline source values instead of silently coercing them", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse({
      conversation_id: "conversation-1",
      progress_status: "CONTACTED",
      progress_label: "Contacted",
      items: [{
        id: "event-1",
        source: "CUSTOMER_COMMUNICATION",
        event_type: "OUTBOUND_MESSAGE_DELIVERED",
        title: "Contacted",
        action_id: null,
        occurred_at: "2026-12-25T08:00:00Z",
        observed_at: "2026-12-25T08:00:01Z",
        details: {},
      }],
      limit: 10,
      next_cursor: null,
      has_more: false,
      request_id: "timeline-1",
    }));
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock });

    await expect(client.getTimeline("conversation-1")).rejects.toMatchObject({
      code: "INVALID_API_RESPONSE",
      status: 0,
      retryable: true,
    });
  });

  it("accepts the exact TMS/RELAYX/AUDIT timeline DTO", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse({
      conversation_id: "conversation-1",
      progress_status: "RECOVERY_SECURED",
      progress_label: "Recovery secured",
      items: [{
        id: "event-1",
        source: "TMS",
        event_type: "REATTEMPT_ACCEPTED",
        title: "Recovery secured",
        action_id: "action-1",
        occurred_at: "2026-12-25T08:00:00Z",
        observed_at: "2026-12-25T08:00:01Z",
        details: { action_type: "REATTEMPT" },
      }],
      limit: 10,
      next_cursor: null,
      has_more: false,
      request_id: "timeline-2",
    }));
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock });

    await expect(client.getTimeline("conversation-1")).resolves.toMatchObject({
      progress_status: "RECOVERY_SECURED",
      items: [{ source: "TMS" }],
    });
  });

  it("classifies network loss on ownership POST as an unknown outcome", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const fetchMock = vi.fn<typeof fetch>().mockRejectedValueOnce(new TypeError("socket closed"));
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock });

    await expect(client.takeover("conversation-1", "COMPLEX_CASE", "same-key")).rejects.toMatchObject({
      code: "NETWORK_OUTCOME_UNKNOWN",
      status: 0,
      retryable: true,
    });
  });

  it("preserves permission and validation HTTP statuses", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ error: { code: "OPERATOR_SESSION_EXPIRED", message: "Authentication expired", retryable: false, request_id: "r401" } }, 401))
      .mockResolvedValueOnce(jsonResponse({ error: { code: "PERMISSION_DENIED", message: "Forbidden", retryable: false, request_id: "r403" } }, 403))
      .mockResolvedValueOnce(jsonResponse({ error: { code: "CONVERSATION_CONFLICT", message: "Ownership conflict", retryable: false, request_id: "r409" } }, 409))
      .mockResolvedValueOnce(jsonResponse({ error: { code: "INVALID_REASON", message: "Invalid reason", retryable: false, request_id: "r422" } }, 422))
      .mockResolvedValueOnce(new Response("Unavailable", { status: 503 }));
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock });

    await expect(client.listBrands()).rejects.toMatchObject({ status: 401, code: "OPERATOR_SESSION_EXPIRED" });
    await expect(client.listBrands()).rejects.toMatchObject({ status: 403, code: "PERMISSION_DENIED" });
    await expect(client.takeover("conversation-1", "COMPLEX_CASE", "same-key")).rejects.toMatchObject({ status: 409, code: "CONVERSATION_CONFLICT" });
    await expect(client.listBrands()).rejects.toMatchObject({ status: 422, code: "INVALID_REASON" });
    await expect(client.listBrands()).rejects.toMatchObject({ status: 503, retryable: true });
  });

  it("reports validated success, 401, 403 and service failures as separate verification events", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const onVerificationChange = vi.fn();
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ brands: [], request_id: "verified" }))
      .mockResolvedValueOnce(jsonResponse({ error: { code: "TOKEN_EXPIRED", message: "Expired", request_id: "r401" } }, 401))
      .mockResolvedValueOnce(jsonResponse({ error: { code: "PERMISSION_DENIED", message: "Forbidden", request_id: "r403" } }, 403))
      .mockResolvedValueOnce(new Response("Unavailable", { status: 503 }));
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock, onVerificationChange });

    await client.listBrands();
    await expect(client.listBrands()).rejects.toMatchObject({ status: 401, code: "TOKEN_EXPIRED" });
    await expect(client.listBrands()).rejects.toMatchObject({ status: 403, code: "PERMISSION_DENIED" });
    await expect(client.listBrands()).rejects.toMatchObject({ status: 503 });

    expect(onVerificationChange.mock.calls).toEqual([
      ["signed-operator-token", "VERIFIED"],
      ["signed-operator-token", "REJECTED"],
      ["signed-operator-token", "PERMISSION_DENIED"],
      ["signed-operator-token", "UNAVAILABLE"],
    ]);
  });

  it("reports network failure as unavailable rather than credential rejection", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const onVerificationChange = vi.fn();
    const fetchMock = vi.fn<typeof fetch>().mockRejectedValueOnce(new TypeError("socket closed"));
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock, onVerificationChange });

    await expect(client.listBrands()).rejects.toMatchObject({ status: 0, code: "NETWORK_ERROR" });
    expect(onVerificationChange).toHaveBeenCalledWith("signed-operator-token", "UNAVAILABLE");
  });

  it("rejects malformed 200 DTOs for every operator read surface", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const fetchMock = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ request_id: "brands", brands: [{ id: "incomplete" }] }))
      .mockResolvedValueOnce(jsonResponse({ request_id: "brand", brand: { id: "incomplete" } }))
      .mockResolvedValueOnce(jsonResponse({ request_id: "queue", items: [{ id: "incomplete" }], limit: 25, next_cursor: null, has_more: false }))
      .mockResolvedValueOnce(jsonResponse({ request_id: "metrics", total_conversations: "0" }))
      .mockResolvedValueOnce(jsonResponse({ request_id: "detail", conversation: { id: "incomplete" } }));
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock });

    await expect(client.listBrands()).rejects.toMatchObject({ code: "INVALID_API_RESPONSE", retryable: true });
    await expect(client.getBrand("brand-1")).rejects.toMatchObject({ code: "INVALID_API_RESPONSE", retryable: true });
    await expect(client.listConversations()).rejects.toMatchObject({ code: "INVALID_API_RESPONSE", retryable: true });
    await expect(client.getMetrics()).rejects.toMatchObject({ code: "INVALID_API_RESPONSE", retryable: true });
    await expect(client.getConversationDetail("conversation-1")).rejects.toMatchObject({ code: "INVALID_API_RESPONSE", retryable: true });
    expect(fetchMock).toHaveBeenCalledTimes(5);
  });

  it("rejects malformed successful ownership receipts and retains retryable operation outcome", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse({
      conversation: { id: "conversation-1", status: "HUMAN_ACTIVE" },
      intervention: { id: "intervention-1", status: "ACTIVE" },
      request_id: "incomplete-receipt",
    }));
    const client = new OperatorApiClient({ tokenProvider, fetchImpl: fetchMock });

    await expect(client.takeover("conversation-1", "COMPLEX_CASE", "same-key")).rejects.toMatchObject({
      code: "INVALID_API_RESPONSE",
      retryable: true,
    });
  });

});
