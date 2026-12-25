import type {
  CustomerApiErrorEnvelope,
  CustomerConversationResponse,
  SubmitCustomerMessageRequest,
  SubmitCustomerMessageResponse,
} from "@/lib/customer-chat/contracts";

export interface ExchangeCustomerSessionRequest {
  token: string;
}

export interface ExchangeCustomerSessionResponse {
  conversation_id: string;
  expires_at: string;
  request_id: string;
}

export interface CustomerSessionResponse {
  conversation_id: string;
  expires_at: string;
  csrf_token: string;
  request_id: string;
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
    // Intentionally ignore JSON parse failures and fall back to status-based error.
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

  constructor(options: CustomerApiClientOptions = {}) {
    this.baseUrl = normalizeBaseUrl(options.baseUrl);
    this.fetchImpl = options.fetchImpl ?? fetch;
  }

  /** Exchanges a one-time customer link token for an HttpOnly session cookie. */
  async exchangeSession(
    payload: ExchangeCustomerSessionRequest,
  ): Promise<ExchangeCustomerSessionResponse> {
    return this.request<ExchangeCustomerSessionResponse>("/api/v1/customer/session/exchange", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  /** Read the browser session and CSRF token without consuming or exposing the one-time link again. */
  async getSession(): Promise<CustomerSessionResponse> {
    return this.request<CustomerSessionResponse>("/api/v1/customer/session", {
      method: "GET",
    });
  }

  /** The authenticated cookie scopes the conversation; no browser-supplied ID is accepted. */
  async getConversation(): Promise<CustomerConversationResponse> {
    return this.request<CustomerConversationResponse>("/api/v1/customer/conversation", {
      method: "GET",
    });
  }

  /**
   * Submit with immutable request idempotency and CSRF proof.
   * The CSRF token is passed by the caller from an in-memory session response;
   * this client deliberately does not persist it in browser storage.
   */
  async submitMessage(
    payload: SubmitCustomerMessageRequest,
    idempotencyKey: string,
    csrfToken: string,
  ): Promise<SubmitCustomerMessageResponse> {
    if (!idempotencyKey.trim()) {
      throw new TypeError("An Idempotency-Key is required.");
    }
    if (!csrfToken.trim()) {
      throw new TypeError("An X-CSRF-Token is required.");
    }
    return this.request<SubmitCustomerMessageResponse>("/api/v1/customer/conversation/messages", {
      method: "POST",
      body: JSON.stringify(payload),
      headers: {
        "Idempotency-Key": idempotencyKey,
        "X-CSRF-Token": csrfToken,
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
