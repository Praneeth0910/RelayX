"use client";

import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { OperatorApiClient } from "@/lib/ops/api-client";
import { InMemoryOperatorAccessTokenProvider } from "@/lib/ops/session-memory";

export interface OperatorSessionContextValue {
  /** True when a short-lived external token is present; the backend verifies it on each API request. */
  isConnected: boolean;
  /** Shared API client backed by the in-memory token provider. */
  client: OperatorApiClient;
  /** Store an externally issued short-lived Bearer token in memory; this does not verify identity or permissions. */
  setAccessToken: (token: string | null) => void;
  /** Clear the in-memory token immediately. */
  clearSession: () => void;
}

const OperatorSessionContext = createContext<OperatorSessionContextValue | null>(null);

export function OperatorSessionProvider({ children }: Readonly<{ children: ReactNode }>) {
  const tokenProvider = useMemo(() => new InMemoryOperatorAccessTokenProvider(), []);
  const client = useMemo(() => new OperatorApiClient({ tokenProvider }), [tokenProvider]);
  const [isConnected, setIsConnected] = useState(false);

  const setAccessToken = useCallback(
    (token: string | null) => {
      const trimmed = token?.trim() ?? "";
      tokenProvider.setAccessToken(trimmed || null);
      setIsConnected(Boolean(trimmed));
    },
    [tokenProvider],
  );

  const clearSession = useCallback(() => {
    tokenProvider.clear();
    setIsConnected(false);
  }, [tokenProvider]);

  const value = useMemo<OperatorSessionContextValue>(
    () => ({ isConnected, client, setAccessToken, clearSession }),
    [isConnected, client, setAccessToken, clearSession],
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
