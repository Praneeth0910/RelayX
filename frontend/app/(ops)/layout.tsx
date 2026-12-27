import type { Metadata } from "next";
import type { ReactNode } from "react";
import { OperationsShell } from "@/components/navigation/ops-shell";
import { OperatorSessionProvider } from "@/components/ops/operator-session-provider";

export const metadata: Metadata = {
  title: { default: "Operations", template: "%s · RelayX" },
  description: "A clear view of delivery recovery operations and evidence-backed case work.",
};

export default function OperationsLayout({ children }: Readonly<{ children: ReactNode }>) {
  return (
    <OperatorSessionProvider>
      <OperationsShell>{children}</OperationsShell>
    </OperatorSessionProvider>
  );
}
