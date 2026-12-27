"use client";

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { OperatorApiClient, type OperatorVerificationEvent } from "@/lib/ops/api-client";
import { InMemoryOperatorAccessTokenProvider } from "@/lib/ops/session-memory";

export type OperatorSessionVerificationStatus =
  | "PREVIEW"
  | "PENDING"
  | "VERIFIED"
  | "REJECTED"
  | "PERMISSION_DENIED"
  | "UNAVAILABLE";

export interface OperatorSessionContextValue {
  /** Selects protected API mode. Remains true after failures to prevent silent fixture fallback. */
  isLiveMode: boolean;
  /** True only while an externally issued credential remains in memory. */
  hasCredential: boolean;
  /** Updated only from validated protected API responses and explicit HTTP outcomes. */
  verificationStatus: OperatorSessionVerificationStatus;
  /** Shared API client backed by the in-memory token provider. */
  client: OperatorApiClient;
  /** Store an externally issued short-lived Bearer token in memory; this does not itself verify it. */
  setAccessToken: (token: string | null) => void;
  /** Explicitly clear the token and return to synthetic preview mode. */
  clearSession: () => void;
}

class OperatorCredentialGuard {
  private currentToken: string | null = null;

  set(token: string | null) {
    this.currentToken = token;
  }

  matches(token: string): boolean {
    return this.currentToken === token;
  }

  clearIfMatches(token: string): boolean {
    if (this.currentToken !== token) return false;
    this.currentToken = null;
    return true;
  }

  clear() {
    this.currentToken = null;
  }
}

const OperatorSessionContext = createContext<OperatorSessionContextValue | null>(null);

export function OperatorSessionProvider({ children }: Readonly<{ children: ReactNode }>) {
  const tokenProvider = useMemo(() => new InMemoryOperatorAccessTokenProvider(), []);
  const credentialGuard = useMemo(() => new OperatorCredentialGuard(), []);
  const [isLiveMode, setIsLiveMode] = useState(false);
  const [hasCredential, setHasCredential] = useState(false);
  const [verificationStatus, setVerificationStatus] = useState<OperatorSessionVerificationStatus>("PREVIEW");

  const handleVerificationChange = useCallback(
    (token: string, event: OperatorVerificationEvent) => {
      if (!token || !credentialGuard.matches(token)) return;

      if (event === "REJECTED") {
        if (!credentialGuard.clearIfMatches(token)) return;
        tokenProvider.clear();
        setHasCredential(false);
        setVerificationStatus("REJECTED");
        // Keep live mode active. A rejected request must never switch to fixtures.
        return;
      }

      setVerificationStatus((current) => {
        // A resource-level 403 or outage does not erase proof from another
        // protected endpoint that has already verified this credential.
        if ((event === "PERMISSION_DENIED" || event === "UNAVAILABLE") && current === "VERIFIED") {
          return current;
        }
        return event;
      });
    },
    [tokenProvider, credentialGuard],
  );

  const client = useMemo(
    () => new OperatorApiClient({ tokenProvider, onVerificationChange: handleVerificationChange }),
    [tokenProvider, handleVerificationChange],
  );

  const setAccessToken = useCallback(
    (token: string | null) => {
      const trimmed = token?.trim() ?? "";
      credentialGuard.set(trimmed || null);
      tokenProvider.setAccessToken(trimmed || null);
      setIsLiveMode(Boolean(trimmed));
      setHasCredential(Boolean(trimmed));
      setVerificationStatus(trimmed ? "PENDING" : "PREVIEW");
    },
    [tokenProvider, credentialGuard],
  );

  const clearSession = useCallback(() => {
    credentialGuard.clear();
    tokenProvider.clear();
    setIsLiveMode(false);
    setHasCredential(false);
    setVerificationStatus("PREVIEW");
  }, [tokenProvider, credentialGuard]);

  const value = useMemo<OperatorSessionContextValue>(
    () => ({
      isLiveMode,
      hasCredential,
      verificationStatus,
      client,
      setAccessToken,
      clearSession,
    }),
    [isLiveMode, hasCredential, verificationStatus, client, setAccessToken, clearSession],
  );

  return (
    <OperatorSessionContext.Provider value={value}>
      {children}
    </OperatorSessionContext.Provider>
  );
}

export function useOperatorSession(): OperatorSessionContextValue {
  const context = useContext(OperatorSessionContext);
  if (!context) {
    throw new Error("useOperatorSession must be used inside OperatorSessionProvider");
  }
  return context;
}
