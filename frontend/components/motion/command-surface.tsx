"use client";

import { useRef, type PointerEvent, type ReactNode } from "react";
import { cn } from "@/lib/utils/cn";

export interface CommandSurfaceProps {
  children: ReactNode;
  className?: string;
  spotlight?: boolean;
}

/**
 * Originkit / beUI-inspired elevated surface with subtle hairline specular
 * top border and pointer-tracking ambient glow. Degrades gracefully when
 * JavaScript or motion is disabled.
 */
export function CommandSurface({
  children,
  className,
  spotlight = true,
}: Readonly<CommandSurfaceProps>) {
  const ref = useRef<HTMLDivElement>(null);

  function handlePointerMove(event: PointerEvent<HTMLDivElement>) {
    if (!spotlight || !ref.current) return;
    const rect = ref.current.getBoundingClientRect();
    const x = ((event.clientX - rect.left) / rect.width) * 100;
    const y = ((event.clientY - rect.top) / rect.height) * 100;
    ref.current.style.setProperty("--rx-spot-x", `${x.toFixed(1)}%`);
    ref.current.style.setProperty("--rx-spot-y", `${y.toFixed(1)}%`);
  }

  return (
    <div
      ref={ref}
      onPointerMove={handlePointerMove}
      className={cn("panel rx-surface", spotlight && "rx-surface--spotlight", className)}
    >
      {children}
    </div>
  );
}
