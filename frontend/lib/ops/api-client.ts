export interface OperatorAccessTokenProvider {
  /** Obtain a short-lived, already-issued token from the approved identity bridge. */
  getAccessToken(): Promise<string | null>;
}

export class OperatorApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly retryable: boolean;
  readonly requestId: string | null;

  constructor(options: {
    status: number;
    code: string;
    message: string;
    retryable?: boolean;
    requestId?: string | null;
  }) {
    super(options.message);
    this.name = "OperatorApiError";
    this.status = options.status;
    this.code = options.code;
    this.retryable = options.retryable ?? false;
    this.requestId = options.requestId ?? null;
  }
}

export interface OperatorBrand {
  id: string;
  name: string;
  tone: string | null;
  supported_languages: string[];
  allowed_actions: string[];
  updated_at: string;
}

export interface OperatorBrandListResponse {
  brands: OperatorBrand[];
  request_id: string;
}

export interface OperatorBrandResponse {
  brand: OperatorBrand;
  request_id: string;
}

export interface OperatorConversationListItem {
  id: string;
  status: string;
  language: "en" | "hi" | "hinglish" | "ta" | null;
  script: "LATIN" | "DEVANAGARI" | "TAMIL" | "MIXED" | "UNKNOWN" | null;
  ndr_reason_code: string;
  tms_status: string | null;
  payment_mode: "COD" | "PREPAID" | "PREPAID_PENDING" | null;
  human_owner: { operator_ref: string } | null;
  started_at: string;
  last_message_at: string | null;
  updated_at: string;
}

export interface OperatorConversationListResponse {
  items: OperatorConversationListItem[];
  limit: number;
  next_cursor: string | null;
  has_more: boolean;
  request_id: string;
}

export interface OperatorConversationListOptions {
  status?: string;
  owner?: "ALL" | "ASSIGNED" | "UNASSIGNED";
  query?: string;
  limit?: number;
  cursor?: string | null;
  offset?: number;
}

export interface OperatorMetricsResponse {
  total_conversations: number;
  contacted: number;
  resolved: number;
  rescued: number;
  median_time_to_resolve_seconds: number | null;
  cost_per_rescued_inr: number | null;
  request_id: string;
}

export interface OperatorConversationDetailResponse {
  conversation: {
    id: string;
    status: string;
    language: string | null;
    script: string | null;
    started_at: string;
    last_message_at: string | null;
    closed_at: string | null;
    reminder_count: number;
    updated_at: string;
    human_owner: { operator_ref: string } | null;
    intervention_status: "ACTIVE" | "RELEASED" | null;
  };
  shipment: {
    masked_awb: string | null;
    awb_display_state: "UNAVAILABLE";
    tms_status: string | null;
    tms_status_state: "LAST_RECORDED_SNAPSHOT" | "UNAVAILABLE";
    tms_status_as_of: string | null;
    payment_mode: "COD" | "PREPAID" | "PREPAID_PENDING" | null;
  };
  ndr: {
    reason_code: string;
    attempt_no: number | null;
    attempted_at: string | null;
    occurred_at: string;
    courier_remark_redacted: string | null;
  };
  messages: {
    items: Array<{
      id: string;
      direction: "INBOUND" | "OUTBOUND" | "SYSTEM";
      channel: "WHATSAPP" | "SMS" | "WEB" | "WEB_CHAT" | "SYSTEM" | "UNAVAILABLE";
      text: string | null;
      redaction_state: "PII_SCRUBBED" | "SCRUB_NOT_CONFIRMED" | "BODY_UNAVAILABLE";
      text_truncated: boolean;
      language: "en" | "hi" | "hinglish" | "ta" | null;
      processing_state: "UNAVAILABLE";
      created_at: string;
    }>;
    limit: number;
    next_cursor: string | null;
    has_more: boolean;
  };
  latest_outcome: {
    action_type: string;
    validation_status: string;
    confidence: number | null;
    fields: Record<string, string>;
  } | null;
  actions: Array<{
    id: string;
    type: string;
    status: string;
    accepted_at: string | null;
    reason_code: string | null;
  }>;
  actions_truncated: boolean;
  request_id: string;
}

export interface OperatorConversationOwnershipResponse {
  conversation: {
    id: string;
    status: string;
    human_owner: { operator_ref: string } | null;
    updated_at: string;
  };
  intervention: {
    id: string;
    status: "ACTIVE" | "RELEASED";
    reason_code: string;
    released_at: string | null;
  };
  request_id: string;
}

/** Transitional shape matching the current server DTO until FORGE publishes the frozen five-source timeline DTO. */
export interface CurrentOperatorTimelineResponse {
  conversation_id: string;
  progress_status: "CONTACTED" | "RECOVERY_SECURED" | "RESOLVED" | "RESCUED" | "NOT_YET_KNOWN";
  progress_label: "Contacted" | "Recovery secured" | "Resolved" | "Rescued" | "Not yet known";
  items: Array<{
    id: string;
    source: "TMS" | "CUSTOMER_COMMUNICATION" | "ACTION" | "HUMAN_INTERVENTION" | "RELAYX_AUDIT";
    event_type: string;
    title: string;
    action_id: string | null;
    occurred_at: string;
    observed_at: string;
    details: Record<string, string | number>;
  }>;
  limit: number;
  next_cursor: string | null;
  has_more: boolean;
  request_id: string;
}

export interface OperatorApiClientOptions {
  tokenProvider: OperatorAccessTokenProvider;
  fetchImpl?: typeof fetch;
}

async function parseOperatorError(response: Response): Promise<OperatorApiError> {
  try {
    const body = await response.json() as {
      error?: {
        code?: unknown;
        message?: unknown;
        retryable?: unknown;
        request_id?: unknown;
      };
      detail?: unknown;
    };
    if (
      body.error &&
      typeof body.error.code === "string" &&
      typeof body.error.message === "string"
    ) {
      return new OperatorApiError({
        status: response.status,
        code: body.error.code,
        message: body.error.message,
        retryable: Boolean(body.error.retryable),
        requestId: typeof body.error.request_id === "string" ? body.error.request_id : null,
      });
    }
    return new OperatorApiError({
      status: response.status,
      code: "HTTP_" + response.status,
      message: typeof body.detail === "string" ? body.detail : "The operator request failed.",
      retryable: response.status >= 500 || response.status === 429,
    });
  } catch {
    return new OperatorApiError({
      status: response.status,
      code: "HTTP_" + response.status,
      message: "The operator request failed with status " + response.status + ".",
      retryable: response.status >= 500 || response.status === 429,
    });
  }
}

/**
 * Uses the backend's existing Bearer/JWKS verifier. Token acquisition is
 * intentionally injected: this client does not implement an IdP login flow,
 * mint credentials, trust client-supplied permissions, or persist tokens.
 */
export class OperatorApiClient {
  private readonly tokenProvider: OperatorAccessTokenProvider;
  private readonly fetchImpl: typeof fetch;

  constructor(options: OperatorApiClientOptions) {
    this.tokenProvider = options.tokenProvider;
    this.fetchImpl = options.fetchImpl ?? fetch;
  }

  listBrands(): Promise<OperatorBrandListResponse> {
    return this.request("/api/v1/ops/brands");
  }

  getBrand(brandId: string): Promise<OperatorBrandResponse> {
    return this.request("/api/v1/ops/brands/" + encodeURIComponent(brandId));
  }

  listConversations(
    options: OperatorConversationListOptions = {},
  ): Promise<OperatorConversationListResponse> {
    const params = new URLSearchParams();
    if (options.status && options.status !== "ALL") params.set("status", options.status);
    if (options.owner && options.owner !== "ALL") params.set("owner", options.owner);
    if (options.query?.trim()) params.set("query", options.query.trim());
    if (options.limit !== undefined) params.set("limit", String(options.limit));
    if (options.cursor) params.set("cursor", options.cursor);
    if (options.offset !== undefined && options.offset > 0) {
      params.set("offset", String(options.offset));
    }
    const suffix = params.size ? "?" + params.toString() : "";
    return this.request("/api/v1/ops/conversations" + suffix);
  }

  getMetrics(): Promise<OperatorMetricsResponse> {
    return this.request("/api/v1/ops/metrics");
  }

  getConversationDetail(
    conversationId: string,
    options: { messageLimit?: number; messageCursor?: string | null } = {},
  ): Promise<OperatorConversationDetailResponse> {
    const params = new URLSearchParams();
    if (options.messageLimit !== undefined) params.set("message_limit", String(options.messageLimit));
    if (options.messageCursor) params.set("message_cursor", options.messageCursor);
    const suffix = params.size ? "?" + params.toString() : "";
    return this.request(
      "/api/v1/ops/conversations/" + encodeURIComponent(conversationId) + suffix,
    );
  }

  getTimeline(
    conversationId: string,
    options: { limit?: number; cursor?: string | null } = {},
  ): Promise<CurrentOperatorTimelineResponse> {
    const params = new URLSearchParams();
    if (options.limit !== undefined) params.set("limit", String(options.limit));
    if (options.cursor) params.set("cursor", options.cursor);
    const suffix = params.size ? "?" + params.toString() : "";
    return this.request(
      "/api/v1/ops/conversations/" + encodeURIComponent(conversationId) + "/timeline" + suffix,
    );
  }

  takeover(
    conversationId: string,
    reason: string,
    idempotencyKey: string,
  ): Promise<OperatorConversationOwnershipResponse> {
    return this.mutate(
      "/api/v1/ops/conversations/" + encodeURIComponent(conversationId) + "/takeover",
      { reason },
      idempotencyKey,
    );
  }

  release(
    conversationId: string,
    reason: string,
    idempotencyKey: string,
  ): Promise<OperatorConversationOwnershipResponse> {
    return this.mutate(
      "/api/v1/ops/conversations/" + encodeURIComponent(conversationId) + "/release",
      { reason },
      idempotencyKey,
    );
  }

  private async mutate<T>(path: string, body: unknown, idempotencyKey: string): Promise<T> {
    if (!idempotencyKey.trim()) {
      throw new OperatorApiError({
        status: 400,
        code: "IDEMPOTENCY_KEY_REQUIRED",
        message: "An idempotency key is required.",
      });
    }
    return this.request<T>(path, {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "Idempotency-Key": idempotencyKey },
    });
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const token = await this.tokenProvider.getAccessToken();
    if (!token?.trim()) {
      throw new OperatorApiError({
        status: 401,
        code: "OPERATOR_SESSION_REQUIRED",
        message: "An approved operator identity session is required.",
      });
    }

    const response = await this.fetchImpl(path, {
      ...init,
      credentials: "omit",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + token,
        ...(init.headers ?? {}),
      },
    });
    if (!response.ok) throw await parseOperatorError(response);
    return await response.json() as T;
  }
}
