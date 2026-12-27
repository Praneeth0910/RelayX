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

/** Exact DTO returned by GET /api/v1/ops/conversations/{id}/timeline. */
export interface CurrentOperatorTimelineResponse {
  conversation_id: string;
  progress_status: "CONTACTED" | "RECOVERY_SECURED" | "RESOLVED" | "RESCUED" | "NOT_YET_KNOWN";
  progress_label: "Contacted" | "Recovery secured" | "Resolved" | "Rescued" | "Not yet known";
  items: Array<{
    id: string;
    source: "TMS" | "RELAYX" | "AUDIT";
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

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function hasRequestId(value: unknown): value is Record<string, unknown> & { request_id: string } {
  return isRecord(value) && typeof value.request_id === "string" && value.request_id.length > 0;
}

function isTimelineResponse(value: unknown): value is CurrentOperatorTimelineResponse {
  if (!hasRequestId(value)) return false;
  const validStatuses = ["CONTACTED", "RECOVERY_SECURED", "RESOLVED", "RESCUED", "NOT_YET_KNOWN"];
  const validLabels = ["Contacted", "Recovery secured", "Resolved", "Rescued", "Not yet known"];
  if (
    typeof value.conversation_id !== "string" ||
    !validStatuses.includes(String(value.progress_status)) ||
    !validLabels.includes(String(value.progress_label)) ||
    !Array.isArray(value.items) ||
    typeof value.limit !== "number" ||
    typeof value.has_more !== "boolean" ||
    !(typeof value.next_cursor === "string" || value.next_cursor === null)
  ) return false;
  return value.items.every((item) =>
    isRecord(item) &&
    typeof item.id === "string" &&
    (item.source === "TMS" || item.source === "RELAYX" || item.source === "AUDIT") &&
    typeof item.event_type === "string" &&
    typeof item.title === "string" &&
    (typeof item.action_id === "string" || item.action_id === null) &&
    typeof item.occurred_at === "string" &&
    typeof item.observed_at === "string" &&
    isRecord(item.details) &&
    Object.values(item.details).every((detail) => typeof detail === "string" || typeof detail === "number")
  );
}

function isOwnershipResponse(value: unknown): value is OperatorConversationOwnershipResponse {
  if (!hasRequestId(value) || !isRecord(value.conversation) || !isRecord(value.intervention)) {
    return false;
  }
  const owner = value.conversation.human_owner;
  return (
    typeof value.conversation.id === "string" &&
    typeof value.conversation.status === "string" &&
    (owner === null || (isRecord(owner) && typeof owner.operator_ref === "string")) &&
    typeof value.conversation.updated_at === "string" &&
    typeof value.intervention.id === "string" &&
    (value.intervention.status === "ACTIVE" || value.intervention.status === "RELEASED") &&
    typeof value.intervention.reason_code === "string" &&
    (typeof value.intervention.released_at === "string" || value.intervention.released_at === null)
  );
}

function invalidOperatorResponse(): OperatorApiError {
  return new OperatorApiError({
    status: 0,
    code: "INVALID_API_RESPONSE",
    message: "The operator API returned an unexpected response. The operation outcome may be unknown; retry the same operation.",
    retryable: true,
  });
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
    return this.request<unknown>(
      "/api/v1/ops/conversations/" + encodeURIComponent(conversationId) + "/timeline" + suffix,
    ).then((payload) => {
      if (!isTimelineResponse(payload)) throw invalidOperatorResponse();
      return payload;
    });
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
    return this.request<unknown>(path, {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "Idempotency-Key": idempotencyKey },
    }).then((payload) => {
      if (!isOwnershipResponse(payload)) throw invalidOperatorResponse();
      return payload as T;
    });
  }

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const method = (init.method ?? "GET").toUpperCase();
    const isMutation = method !== "GET" && method !== "HEAD";
    let token: string | null;
    try {
      token = await this.tokenProvider.getAccessToken();
    } catch {
      throw new OperatorApiError({
        status: 0,
        code: "OPERATOR_CREDENTIAL_UNAVAILABLE",
        message: "The approved operator credential source is unavailable. No API request was sent.",
        retryable: true,
      });
    }
    if (!token?.trim()) {
      throw new OperatorApiError({
        status: 401,
        code: "OPERATOR_SESSION_REQUIRED",
        message: "An externally issued operator credential is required. This UI does not create or verify operator identities.",
      });
    }

    let response: Response;
    try {
      response = await this.fetchImpl(path, {
        ...init,
        credentials: "omit",
        headers: {
          "Content-Type": "application/json",
          Authorization: "Bearer " + token,
          ...(init.headers ?? {}),
        },
      });
    } catch {
      throw new OperatorApiError({
        status: 0,
        code: isMutation ? "NETWORK_OUTCOME_UNKNOWN" : "NETWORK_ERROR",
        message: isMutation
          ? "The ownership request outcome is unknown. Retry the same operation so the original idempotency key can be replayed."
          : "The operator API could not be reached. No live data was substituted.",
        retryable: true,
      });
    }

    if (!response.ok) throw await parseOperatorError(response);

    let payload: unknown;
    try {
      payload = await response.json();
    } catch {
      throw invalidOperatorResponse();
    }
    if (!hasRequestId(payload)) throw invalidOperatorResponse();
    return payload as T;
  }
}
