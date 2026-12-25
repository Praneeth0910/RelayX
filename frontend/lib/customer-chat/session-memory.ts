import type {
  CustomerApiClient,
  CustomerSessionResponse,
} from "@/lib/customer-chat/api-client";

/**
 * Session-bound CSRF material held only in JavaScript memory.
 *
 * Populate this from CustomerApiClient.getSession(). Never mirror it into
 * localStorage, sessionStorage, cookies or a URL. Clear it when the session is
 * invalidated or when the server reports a CSRF/session error.
 */
export class CustomerSessionMemory {
  private csrfToken: string | null = null;
  private expiresAt: string | null = null;

  setFromSessionResponse(session: CustomerSessionResponse): void {
    const token = session.csrf_token.trim();
    if (!token) {
      throw new Error("The customer session response did not contain a CSRF token.");
    }
    this.csrfToken = token;
    this.expiresAt = session.expires_at;
  }

  async refresh(
    client: Pick<CustomerApiClient, "getSession">,
  ): Promise<CustomerSessionResponse> {
    const session = await client.getSession();
    this.setFromSessionResponse(session);
    return session;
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

  clear(): void {
    this.csrfToken = null;
    this.expiresAt = null;
  }
}
