import { createServer, type IncomingMessage, type Server, type ServerResponse } from "node:http";
import type { AddressInfo } from "node:net";
import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { CustomerApiClient } from "@/lib/customer-chat/api-client";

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

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function sendJson(response: ServerResponse, status: number, body: unknown): void {
  response.writeHead(status, { "Content-Type": "application/json" });
  response.end(JSON.stringify(body));
}

describe("CustomerApiClient local HTTP contract", () => {
  let server: Server;
  let baseUrl = "";
  let captured: CapturedRequest[] = [];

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

        switch (request.url) {
          case "/api/v1/customer/session/exchange":
            response.setHeader(
              "Set-Cookie",
              "relayx_customer_session=local-test-session; HttpOnly; SameSite=Lax; Path=/",
            );
            sendJson(response, 200, {
              conversation_id: "conversation-local",
              expires_at: "2026-12-27T13:00:00Z",
              idle_expires_at: "2026-12-27T12:30:00Z",
              absolute_expires_at: "2026-12-27T13:00:00Z",
              request_id: "exchange-request",
            });
            break;
          case "/api/v1/customer/session":
            sendJson(response, 200, {
              conversation_id: "conversation-local",
              expires_at: "2026-12-27T13:00:00Z",
              idle_expires_at: "2026-12-27T12:30:00Z",
              absolute_expires_at: "2026-12-27T13:00:00Z",
              csrf_token: "local-csrf-token-that-is-long-enough-0001",
              csrf_expires_at: "2026-12-27T12:30:00Z",
              request_id: "session-request",
            });
            break;
          case "/api/v1/customer/conversation":
            sendJson(response, 200, {
              conversation: {
                id: "conversation-local",
                status: "ACTIVE",
                language: "en",
                script: "LATIN",
                started_at: "2026-12-27T12:00:00Z",
                last_message_at: null,
                opted_out: false,
                pending_prompt: null,
                pending_proposal: null,
              },
              messages: [],
              request_id: "conversation-request",
            });
            break;
          case "/api/v1/customer/conversation/messages":
            sendJson(response, 202, {
              message_id: isRecord(body) && body.text === "STOP" ? "stop-message-local" : "message-local",
              status: "QUEUED",
              request_id: "message-request",
            });
            break;
          case "/api/v1/customer/conversation/messages/message-local/render-ack":
            sendJson(response, 200, {
              message_id: "message-local",
              status: "DISPLAYED",
              displayed_at: "2026-12-27T12:01:00Z",
              request_id: "render-request",
            });
            break;
          case "/api/v1/customer/conversation/proposals/proposal-local/confirm":
            sendJson(response, 200, {
              proposal_id: "proposal-local",
              status: "CONFIRMED",
              confirmed_at: "2026-12-27T12:02:00Z",
              replayed: false,
              request_id: "confirm-request",
            });
            break;
          default:
            sendJson(response, 404, { error: { code: "NOT_FOUND", message: "Not found", retryable: false } });
        }
      }).catch(() => sendJson(response, 400, { detail: "Invalid JSON" }));
    });

    await new Promise<void>((resolve, reject) => {
      server.once("error", reject);
      server.listen(0, "127.0.0.1", resolve);
    });
    const address = server.address() as AddressInfo;
    baseUrl = `http://127.0.0.1:${address.port}`;
  });

  afterEach(async () => {
    await new Promise<void>((resolve, reject) => {
      server.close((error) => error ? reject(error) : resolve());
    });
  });

  it("sends the session, conversation, message, render-ack and confirmation HTTP contracts", async () => {
    const nativeFetch = globalThis.fetch.bind(globalThis);
    const fetchImpl: typeof fetch = (input, init) => {
      expect(init?.credentials).toBe("include");
      return nativeFetch(new URL(String(input), baseUrl), init);
    };
    const client = new CustomerApiClient({ baseUrl, fetchImpl });

    await client.exchangeSession({ token: "g".repeat(32) });
    await client.getSession();
    await client.getConversation();
    await client.submitMessage(
      { text: "Please reattempt tomorrow afternoon.", language_hint: "en" },
      { idempotencyKey: "message-operation-key", csrfToken: "local-csrf-token-that-is-long-enough-0001" },
    );
    await client.acknowledgeRenderedMessage("message-local", {
      idempotencyKey: "render-operation-key",
      csrfToken: "local-csrf-token-that-is-long-enough-0001",
    });
    await client.confirmProposal("proposal-local", {
      idempotencyKey: "proposal-operation-key",
      csrfToken: "local-csrf-token-that-is-long-enough-0001",
    });
    await client.submitMessage(
      { text: "STOP" },
      { idempotencyKey: "stop-operation-key", csrfToken: "local-csrf-token-that-is-long-enough-0001" },
    );

    expect(captured.map(({ method, url }) => [method, url])).toEqual([
      ["POST", "/api/v1/customer/session/exchange"],
      ["GET", "/api/v1/customer/session"],
      ["GET", "/api/v1/customer/conversation"],
      ["POST", "/api/v1/customer/conversation/messages"],
      ["POST", "/api/v1/customer/conversation/messages/message-local/render-ack"],
      ["POST", "/api/v1/customer/conversation/proposals/proposal-local/confirm"],
      ["POST", "/api/v1/customer/conversation/messages"],
    ]);

    const message = captured[3];
    expect(message.body).toEqual({
      text: "Please reattempt tomorrow afternoon.",
      language_hint: "en",
    });
    expect(message.headers["idempotency-key"]).toBe("message-operation-key");
    expect(message.headers["x-csrf-token"]).toBe("local-csrf-token-that-is-long-enough-0001");
    expect(message.headers["content-type"]).toContain("application/json");

    const renderAck = captured[4];
    expect(renderAck.headers["idempotency-key"]).toBe("render-operation-key");
    expect(renderAck.headers["x-csrf-token"]).toBe("local-csrf-token-that-is-long-enough-0001");

    const confirmation = captured[5];
    expect(confirmation.body).toEqual({});
    expect(confirmation.headers["idempotency-key"]).toBe("proposal-operation-key");
    expect(confirmation.headers["x-csrf-token"]).toBe("local-csrf-token-that-is-long-enough-0001");

    const stop = captured[6];
    expect(stop.body).toEqual({ text: "STOP" });
    expect(stop.headers["idempotency-key"]).toBe("stop-operation-key");
    expect(stop.headers["x-csrf-token"]).toBe("local-csrf-token-that-is-long-enough-0001");

    // The client requests browser-managed credentials on every call. This
    // Node harness verifies that fetch contract; browser cookie persistence is
    // exercised by the browser integration suite. Session/customer tokens
    // are never copied into mutation payloads or Authorization headers.
    expect(message.headers.authorization).toBeUndefined();
    expect(confirmation.headers.authorization).toBeUndefined();
  });
});
