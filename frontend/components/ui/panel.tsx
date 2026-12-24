import type { HTMLAttributes } from "react";
import { cn } from "@/lib/utils/cn";

type PanelProps = HTMLAttributes<HTMLElement>;
export function Panel({ className, ...props }: PanelProps) {
  return <section className={cn("panel", className)} {...props} />;
}
