import {
  CustomerApiError,
  type CustomerApiClient,
  type CustomerSessionResponse,
} from "@/lib/customer-chat/api-client";

/**
 * Session-bound CSRF material held only in JavaScript memory.
 *
 * Populate this from CustomerApiClient.getSession(). Never mirror it into
 * localStorage, sessionStorage, cookies or a URL. Clear it when the session is
 * invalidated or when the server reports a CSRF/session error.
 */
export class CustomerSessionMemory {
  private conversationId: string | null = null;
  private csrfToken: string | null = null;
  private expiresAt: string | null = null;
  private idleExpiresAt: string | null = null;
  private absoluteExpiresAt: string | null = null;
  private csrfExpiresAt: string | null = null;

  setFromSessionResponse(session: CustomerSessionResponse): void {
    const token = session.csrf_token.trim();
    if (!token) {
      throw new Error("The customer session response did not contain a CSRF token.");
    }
    this.conversationId = session.conversation_id;
    this.csrfToken = token;
    this.expiresAt = session.expires_at;
    this.idleExpiresAt = session.idle_expires_at;
    this.absoluteExpiresAt = session.absolute_expires_at;
    this.csrfExpiresAt = session.csrf_expires_at;
  }

  async refresh(
    client: Pick<CustomerApiClient, "getSession">,
  ): Promise<CustomerSessionResponse> {
    try {
      const session = await client.getSession();
      this.setFromSessionResponse(session);
      return session;
    } catch (error) {
      this.clearForAuthorizationFailure(error);
      throw error;
    }
  }

  getConversationId(): string | null {
    return this.conversationId;
  }

  getCsrfToken(): string | null {
    return this.csrfToken;
  }

  requireCsrfToken(): string {
    if (!this.csrfToken) {
      throw new Error("CSRF_TOKEN_REQUIRED");
    }
    return this.csrfToken;
  }

  getExpiresAt(): string | null {
    return this.expiresAt;
  }

  getIdleExpiresAt(): string | null {
    return this.idleExpiresAt;
  }

  getAbsoluteExpiresAt(): string | null {
    return this.absoluteExpiresAt;
  }

  getCsrfExpiresAt(): string | null {
    return this.csrfExpiresAt;
  }

  /** Explicit rotation uses the current token; GET session returns it unchanged. */
  async rotate(
    client: Pick<CustomerApiClient, "rotateCsrfToken">,
  ): Promise<CustomerSessionResponse> {
    try {
      const rotated = await client.rotateCsrfToken(this.requireCsrfToken());
      this.setFromSessionResponse(rotated);
      return rotated;
    } catch (error) {
      this.clearForAuthorizationFailure(error);
      throw error;
    }
  }

  clearForAuthorizationFailure(error: unknown): boolean {
    if (!(error instanceof CustomerApiError) || (error.status !== 401 && error.status !== 403)) {
      return false;
    }
    this.clear();
    return true;
  }

  clear(): void {
    this.conversationId = null;
    this.csrfToken = null;
    this.expiresAt = null;
    this.idleExpiresAt = null;
    this.absoluteExpiresAt = null;
    this.csrfExpiresAt = null;
  }
}
