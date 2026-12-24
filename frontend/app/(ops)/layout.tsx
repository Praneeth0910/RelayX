import type { ReactNode } from "react";
import { OperationsShell } from "@/components/navigation/ops-shell";

export default function OperationsLayout({ children }: Readonly<{ children: ReactNode }>) {
  return <OperationsShell>{children}</OperationsShell>;
}
