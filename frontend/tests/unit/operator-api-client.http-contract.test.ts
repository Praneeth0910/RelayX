import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { OperatorApiClient } from "@/lib/ops/api-client";
import { InMemoryOperatorAccessTokenProvider } from "@/lib/ops/session-memory";

interface CapturedRequest {
  method: string;
  url: string;
  headers: IncomingMessage["headers"];
  body: unknown;
}

function readBody(request: IncomingMessage): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const chunks: Buffer[] = [];
    request.on("data", (chunk: Buffer | string) => {
      chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(chunk));
    });
    request.on("end", () => {
      const raw = Buffer.concat(chunks).toString("utf8");
      if (!raw) return resolve(null);
      try {
        resolve(JSON.parse(raw) as unknown);
      } catch (cause) {
        reject(cause);
      }
    });
    request.on("error", reject);
  });
}

function sendJson(response: ServerResponse, status: number, body: unknown): void {
  response.writeHead(status, { "Content-Type": "application/json" });
  response.end(JSON.stringify(body));
}

const ownershipResponse = (status: "ACTIVE" | "RELEASED", reason: string) => ({
  conversation: {
    id: "conversation-local",
    status: status === "ACTIVE" ? "HUMAN_ACTIVE" : "ACTIVE",
    human_owner: status === "ACTIVE" ? { operator_ref: "operator-local" } : null,
    updated_at: "2026-12-27T12:02:00Z",
  },
  intervention: {
    id: "intervention-local",
    status,
    reason_code: reason,
    released_at: status === "RELEASED" ? "2026-12-27T12:03:00Z" : null,
  },
  request_id: "ownership-request",
});

describe("OperatorApiClient local HTTP contract", () => {
  let server: Server;
  let baseUrl = "";
  let captured: CapturedRequest[] = [];
  let client: OperatorApiClient;

  beforeEach(async () => {
    captured = [];
    server = createServer((request, response) => {
      void readBody(request).then((body) => {
        captured.push({
          method: request.method ?? "GET",
          url: request.url ?? "",
          headers: request.headers,
          body,
        });

        const url = request.url ?? "";
        if (url === "/api/v1/ops/brands") {
          sendJson(response, 200, { brands: [], request_id: "brands-request" });
        } else if (url.startsWith("/api/v1/ops/conversations?")) {
          sendJson(response, 200, {
            items: [],
            limit: 25,
            next_cursor: null,
            has_more: false,
            request_id: "queue-request",
          });
        } else if (url === "/api/v1/ops/metrics") {
          sendJson(response, 200, {
            total_conversations: 0,
            contacted: 0,
            resolved: 0,
            rescued: 0,
            median_time_to_resolve_seconds: null,
            cost_per_rescued_inr: null,
            request_id: "metrics-request",
          });
        } else if (url === "/api/v1/ops/conversations/conversation-local?message_limit=20&message_cursor=message-cursor") {
          sendJson(response, 200, {
            conversation: {
              id: "conversation-local",
              status: "HUMAN_QUEUE",
              language: "en",
              script: "LATIN",
              started_at: "2026-12-27T11:30:00Z",
              last_message_at: null,
              closed_at: null,
              reminder_count: 0,
              updated_at: "2026-12-27T11:45:00Z",
              human_owner: null,
              intervention_status: null,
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
              occurred_at: "2026-12-27T11:29:00Z",
              courier_remark_redacted: null,
            },
            messages: { items: [], limit: 20, next_cursor: null, has_more: false },
            latest_outcome: null,
            actions: [],
            actions_truncated: false,
            request_id: "detail-request",
          });
        } else if (url === "/api/v1/ops/conversations/conversation-local/timeline?limit=10&cursor=timeline-cursor") {
          sendJson(response, 200, {
            conversation_id: "conversation-local",
            progress_status: "CONTACTED",
            progress_label: "Contacted",
            items: [{
              id: "timeline-event",
              source: "RELAYX",
              event_type: "OUTBOUND_MESSAGE_DELIVERED",
              title: "Customer message delivered",
              action_id: null,
              occurred_at: "2026-12-27T12:00:00Z",
              observed_at: "2026-12-27T12:00:01Z",
              details: { channel: "WHATSAPP" },
            }],
            limit: 10,
            next_cursor: null,
            has_more: false,
            request_id: "timeline-request",
          });
        } else if (url === "/api/v1/ops/conversations/conversation-local/takeover") {
          sendJson(response, 200, ownershipResponse("ACTIVE", "COMPLEX_CASE"));
        } else if (url === "/api/v1/ops/conversations/conversation-local/release") {
          sendJson(response, 200, ownershipResponse("RELEASED", "OPERATOR_RELEASED"));
        } else {
          sendJson(response, 404, {
            error: { code: "NOT_FOUND", message: "Not found", retryable: false, request_id: "not-found" },
          });
        }
      }).catch(() => sendJson(response, 400, { detail: "Invalid JSON" }));
    });

    await new Promise<void>((resolve, reject) => {
      server.once("error", reject);
      server.listen(0, "127.0.0.1", resolve);
    });
    const address = server.address() as AddressInfo;
    baseUrl = `http://127.0.0.1:${address.port}`;

    const tokenProvider = new InMemoryOperatorAccessTokenProvider();
    tokenProvider.setAccessToken("externally-issued-local-test-token");
    const nativeFetch = globalThis.fetch.bind(globalThis);
    const fetchImpl: typeof fetch = (input, init) => {
      expect(init?.credentials).toBe("omit");
      return nativeFetch(new URL(String(input), baseUrl), init);
    };
    client = new OperatorApiClient({ tokenProvider, fetchImpl });
  });

  afterEach(async () => {
    await new Promise<void>((resolve, reject) => {
      server.close((error) => error ? reject(error) : resolve());
    });
  });

  it("sends only source-backed operator reads and idempotent ownership mutations", async () => {
    await client.listBrands();
    await client.listConversations({
      status: "HUMAN_QUEUE",
      owner: "UNASSIGNED",
      query: "CUSTOMER_NOT_REACHABLE",
      limit: 25,
      cursor: "opaque-cursor",
    });
    await client.getMetrics();
    await client.getConversationDetail("conversation-local", { messageLimit: 20, messageCursor: "message-cursor" });
    await client.getTimeline("conversation-local", { limit: 10, cursor: "timeline-cursor" });
    await client.takeover("conversation-local", "COMPLEX_CASE", "takeover-operation-key");
    await client.release("conversation-local", "OPERATOR_RELEASED", "release-operation-key");

    expect(captured.map(({ method, url }) => [method, url])).toEqual([
      ["GET", "/api/v1/ops/brands"],
      ["GET", "/api/v1/ops/conversations?status=HUMAN_QUEUE&owner=UNASSIGNED&query=CUSTOMER_NOT_REACHABLE&limit=25&cursor=opaque-cursor"],
      ["GET", "/api/v1/ops/metrics"],
      ["GET", "/api/v1/ops/conversations/conversation-local?message_limit=20&message_cursor=message-cursor"],
      ["GET", "/api/v1/ops/conversations/conversation-local/timeline?limit=10&cursor=timeline-cursor"],
      ["POST", "/api/v1/ops/conversations/conversation-local/takeover"],
      ["POST", "/api/v1/ops/conversations/conversation-local/release"],
    ]);

    for (const request of captured) {
      expect(request.headers.authorization).toBe("Bearer externally-issued-local-test-token");
      expect(request.headers.cookie).toBeUndefined();
    }
    expect(captured[5].body).toEqual({ reason: "COMPLEX_CASE" });
    expect(captured[5].headers["idempotency-key"]).toBe("takeover-operation-key");
    expect(captured[6].body).toEqual({ reason: "OPERATOR_RELEASED" });
    expect(captured[6].headers["idempotency-key"]).toBe("release-operation-key");
  });
});
