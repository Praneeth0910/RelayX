import type { ReactNode } from "react";
import { OperationsShell } from "@/components/navigation/ops-shell";
import { OperatorSessionProvider } from "@/components/ops/operator-session-provider";

export default function OperationsLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <OperatorSessionProvider>
      <OperationsShell>{children}</OperationsShell>
    </OperatorSessionProvider>
  );
}
