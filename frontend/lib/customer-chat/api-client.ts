import type {
  CustomerApiErrorEnvelope,
  CustomerConversationResponse,
  SubmitCustomerMessageRequest,
  SubmitCustomerMessageResponse,
  CustomerMessageRenderAcknowledgementResponse,
} from "@/lib/customer-chat/contracts";
import {
  prepareCustomerMessageSubmission,
  prepareCustomerRenderAcknowledgement,
  type IdempotencyKeyFactory,
  type PreparedCustomerMessageSubmission,
  type PreparedCustomerRenderAcknowledgement,
} from "@/lib/customer-chat/submission";

export interface ExchangeCustomerSessionRequest {
  token: string;
}

export interface ExchangeCustomerSessionResponse {
  conversation_id: string;
  expires_at: string;
  request_id: string;
  mock_only?: boolean;
}

export interface CustomerSessionResponse {
  conversation_id: string;
  expires_at: string;
  csrf_token: string;
  request_id: string;
}

export interface SubmitCustomerMessageOptions {
  idempotencyKey: string;
  csrfToken: string;
}

export class CustomerApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly retryable: boolean;
  readonly requestId: string | null;

  constructor(options: {
    code: string;
    message: string;
    status: number;
    retryable: boolean;
    requestId?: string | null;
  }) {
    super(options.message);
    this.name = "CustomerApiError";
    this.code = options.code;
    this.status = options.status;
    this.retryable = options.retryable;
    this.requestId = options.requestId ?? null;
  }
}

export interface CustomerApiClientOptions {
  baseUrl?: string;
  fetchImpl?: typeof fetch;
  idempotencyKeyFactory?: IdempotencyKeyFactory;
}

function normalizeBaseUrl(baseUrl?: string): string {
  const raw = baseUrl ?? process.env.NEXT_PUBLIC_API_BASE_URL ?? "";
  return raw.replace(/\/+$/, "");
}

async function parseErrorResponse(response: Response): Promise<CustomerApiError> {
  try {
    const body = (await response.json()) as Partial<CustomerApiErrorEnvelope>;
    if (body?.error && typeof body.error.code === "string" && typeof body.error.message === "string") {
      return new CustomerApiError({
        code: body.error.code,
        message: body.error.message,
        status: response.status,
        retryable: Boolean(body.error.retryable),
        requestId: typeof body.error.request_id === "string" ? body.error.request_id : null,
      });
    }
  } catch {
    // Fall through to a status-based error when the response is not a valid envelope.
  }

  return new CustomerApiError({
    code: `HTTP_${response.status}`,
    message: `Request failed with status ${response.status}.`,
    status: response.status,
    retryable: response.status >= 500 || response.status === 429,
  });
}

export class CustomerApiClient {
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;
  private readonly idempotencyKeyFactory: IdempotencyKeyFactory | undefined;

  constructor(options: CustomerApiClientOptions = {}) {
    this.baseUrl = normalizeBaseUrl(options.baseUrl);
    this.fetchImpl = options.fetchImpl ?? fetch;
    this.idempotencyKeyFactory = options.idempotencyKeyFactory;
  }

  /** Prepare once per logical message and retain the result through ambiguous transport failures. */
  prepareMessage(payload: SubmitCustomerMessageRequest): PreparedCustomerMessageSubmission {
    return prepareCustomerMessageSubmission(payload, this.idempotencyKeyFactory);
  }

  /** Retry a previously prepared submission without changing its key or canonical payload. */
  async submitPreparedMessage(
    prepared: PreparedCustomerMessageSubmission,
    csrfToken: string,
  ): Promise<SubmitCustomerMessageResponse> {
    return this.submitMessage(prepared.payload, {
      idempotencyKey: prepared.idempotencyKey,
      csrfToken,
    });
  }

  /** Prepare one stable ACK identity for an outbound message. */
  prepareRenderAcknowledgement(messageId: string): PreparedCustomerRenderAcknowledgement {
    return prepareCustomerRenderAcknowledgement(messageId, this.idempotencyKeyFactory);
  }

  /** Acknowledge only the authenticated outbound message that has rendered in the active conversation. */
  async acknowledgeRenderedMessage(
    prepared: PreparedCustomerRenderAcknowledgement,
    csrfToken: string,
  ): Promise<CustomerMessageRenderAcknowledgementResponse> {
    if (!prepared.messageId.trim()) {
      throw new CustomerApiError({
        code: "MESSAGE_ID_REQUIRED",
        message: "A message ID is required for render acknowledgement.",
        status: 400,
        retryable: false,
      });
    }
    if (!prepared.idempotencyKey.trim()) {
      throw new CustomerApiError({
        code: "IDEMPOTENCY_KEY_REQUIRED",
        message: "An idempotency key is required.",
        status: 400,
        retryable: false,
      });
    }
    if (!csrfToken.trim()) {
      throw new CustomerApiError({
        code: "CSRF_TOKEN_REQUIRED",
        message: "A CSRF token is required for render acknowledgement.",
        status: 400,
        retryable: false,
      });
    }

    const path =
      `/api/v1/customer/conversation/messages/${encodeURIComponent(prepared.messageId)}/render-ack`;
    return this.request<CustomerMessageRenderAcknowledgementResponse>(path, {
      method: "POST",
      body: JSON.stringify({}),
      headers: {
        "Idempotency-Key": prepared.idempotencyKey,
        "X-CSRF-Token": csrfToken,
      },
    });
  }

  /** Exchange a one-time link for a session cookie; the token is never stored in browser storage. */
  async exchangeSession(
    payload: ExchangeCustomerSessionRequest,
  ): Promise<ExchangeCustomerSessionResponse> {
    return this.request<ExchangeCustomerSessionResponse>("/api/v1/customer/session/exchange", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  /** Read the cookie-backed session and CSRF token for in-memory use by the caller. */
  async getSession(): Promise<CustomerSessionResponse> {
    return this.request<CustomerSessionResponse>("/api/v1/customer/session", {
      method: "GET",
    });
  }

  /** Read the conversation bound to the HttpOnly customer session, never a client-selected ID. */
  async getConversation(): Promise<CustomerConversationResponse> {
    return this.request<CustomerConversationResponse>("/api/v1/customer/conversation", {
      method: "GET",
    });
  }

  /** Submit to the session-bound conversation with the owner-approved idempotency and CSRF headers. */
  async submitMessage(
    payload: SubmitCustomerMessageRequest,
    options: SubmitCustomerMessageOptions,
  ): Promise<SubmitCustomerMessageResponse> {
    if (!options.idempotencyKey.trim()) {
      throw new CustomerApiError({
        code: "IDEMPOTENCY_KEY_REQUIRED",
        message: "An idempotency key is required.",
        status: 400,
        retryable: false,
      });
    }
    if (!options.csrfToken.trim()) {
      throw new CustomerApiError({
        code: "CSRF_TOKEN_REQUIRED",
        message: "A CSRF token is required for customer message submission.",
        status: 400,
        retryable: false,
      });
    }

    return this.request<SubmitCustomerMessageResponse>("/api/v1/customer/conversation/messages", {
      method: "POST",
      body: JSON.stringify(payload),
      headers: {
        "Idempotency-Key": options.idempotencyKey,
        "X-CSRF-Token": options.csrfToken,
      },
    });
  }

  private async request<T>(path: string, init: RequestInit): Promise<T> {
    const response = await this.fetchImpl(`${this.baseUrl}${path}`, {
      ...init,
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        ...(init.headers ?? {}),
      },
    });

    if (!response.ok) {
      throw await parseErrorResponse(response);
    }

    return (await response.json()) as T;
  }
}
