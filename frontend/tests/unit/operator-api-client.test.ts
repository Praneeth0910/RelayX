import { describe, expect, it, vi } from "vitest";
import { OperatorApiClient, OperatorApiError } from "@/lib/ops/api-client";
import { InMemoryOperatorAccessTokenProvider } from "@/lib/ops/session-memory";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("OperatorApiClient", () => {
  it("uses an injected short-lived bearer for the existing detail route", async () => {
    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("signed-operator-token");
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse({ request_id: "r1" }));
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
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse({ request_id: "r2" }));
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
});
