import type { OperatorAccessTokenProvider } from "@/lib/ops/api-client";

/**
 * Holds an externally issued short-lived operator access token in memory only.
 * This is a transport seam, not a login, refresh or token-issuance mechanism.
 */
export class InMemoryOperatorAccessTokenProvider implements OperatorAccessTokenProvider {
  private token: string | null = null;

  setAccessToken(token: string | null): void {
    const value = token?.trim() ?? "";
    this.token = value || null;
  }

  getAccessToken(): Promise<string | null> {
    return Promise.resolve(this.token);
  }

  clear(): void {
    this.token = null;
  }
}
