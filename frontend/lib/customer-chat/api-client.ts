import type {
  AcknowledgeRenderedCustomerMessageResponse,
  CustomerApiErrorEnvelope,
  CustomerConversationResponse,
  SubmitCustomerMessageRequest,
  SubmitCustomerMessageResponse,
  ConfirmCustomerProposalResponse,
} from "@/lib/customer-chat/contracts";

export interface ExchangeCustomerSessionRequest {
  token: string;
}

export interface ExchangeCustomerSessionResponse {
  conversation_id: string;
  expires_at: string;
  idle_expires_at: string;
  absolute_expires_at: string;
  request_id: string;
}

export interface CustomerSessionResponse {
  conversation_id: string;
  /** Effective expiry: min(idle_expires_at, absolute_expires_at). */
  expires_at: string;
  idle_expires_at: string;
  absolute_expires_at: string;
  csrf_token: string;
  csrf_expires_at: string;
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
}

function normalizeBaseUrl(baseUrl?: string): string {
  const raw = baseUrl ?? "";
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

function requireMutationHeaders(options: SubmitCustomerMessageOptions): Record<string, string> {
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
      status: 403,
      retryable: false,
    });
  }
  return {
    "Idempotency-Key": options.idempotencyKey,
    "X-CSRF-Token": options.csrfToken,
  };
}

export class CustomerApiClient {
  private readonly baseUrl: string;
  private readonly fetchImpl: typeof fetch;

  constructor(options: CustomerApiClientOptions = {}) {
    this.baseUrl = normalizeBaseUrl(options.baseUrl);
    this.fetchImpl = options.fetchImpl ?? fetch;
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


  /** Explicit security-driven CSRF rotation; GET /session itself never rotates the token. */
  async rotateCsrfToken(currentCsrfToken: string): Promise<CustomerSessionResponse> {
    if (!currentCsrfToken.trim()) {
      throw new CustomerApiError({
        code: "CSRF_TOKEN_REQUIRED",
        message: "The current CSRF token is required for rotation.",
        status: 403,
        retryable: false,
      });
    }
    return this.request<CustomerSessionResponse>("/api/v1/customer/session/csrf/rotate", {
      method: "POST",
      body: JSON.stringify({}),
      headers: { "X-CSRF-Token": currentCsrfToken },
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
    const headers = requireMutationHeaders(options);
    return this.request<SubmitCustomerMessageResponse>("/api/v1/customer/conversation/messages", {
      method: "POST",
      body: JSON.stringify(payload),
      headers,
    });
  }

  /** Persist explicit customer confirmation; it is not TMS acceptance. */
  async confirmProposal(
    proposalId: string,
    options: SubmitCustomerMessageOptions,
  ): Promise<ConfirmCustomerProposalResponse> {
    const id = proposalId.trim();
    if (!id) {
      throw new CustomerApiError({
        code: "PROPOSAL_ID_REQUIRED",
        message: "A proposal identifier is required.",
        status: 400,
        retryable: false,
      });
    }
    const headers = requireMutationHeaders(options);
    return this.request<ConfirmCustomerProposalResponse>(
      "/api/v1/customer/conversation/proposals/" + encodeURIComponent(id) + "/confirm",
      { method: "POST", body: JSON.stringify({}), headers },
    );
  }

  /**
   * Acknowledge an outbound message only after its bubble has committed to the
   * active chat DOM. The server verifies the cookie-bound conversation and
   * returns DISPLAYED; this is not a provider delivery receipt.
   */
  async acknowledgeRenderedMessage(
    messageId: string,
    options: SubmitCustomerMessageOptions,
  ): Promise<AcknowledgeRenderedCustomerMessageResponse> {
    const id = messageId.trim();
    if (!id) {
      throw new CustomerApiError({
        code: "MESSAGE_ID_REQUIRED",
        message: "A message identifier is required.",
        status: 400,
        retryable: false,
      });
    }
    const headers = requireMutationHeaders(options);
    return this.request<AcknowledgeRenderedCustomerMessageResponse>(
      `/api/v1/customer/conversation/messages/${encodeURIComponent(id)}/render-ack`,
      {
        method: "POST",
        body: JSON.stringify({}),
        headers,
      },
    );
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
