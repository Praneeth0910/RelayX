"use client";

import { cn } from "@/lib/utils/cn";

export type AiOrbState = "idle" | "listening" | "thinking" | "resolved" | "escalated";

export interface AiOrbProps {
  state?: AiOrbState;
  size?: "sm" | "md" | "lg";
  label?: string;
  className?: string;
}

const SIZE_PX: Record<NonNullable<AiOrbProps["size"]>, number> = {
  sm: 36,
  md: 72,
  lg: 148,
};

/**
 * OrbUI-inspired multi-layer luminous AI state orb.
 * Pure CSS conic/radial motion with zero external dependencies and full
 * prefers-reduced-motion support.
 */
export function AiOrb({ state = "idle", size = "md", label, className }: Readonly<AiOrbProps>) {
  const px = SIZE_PX[size];

  return (
    <div
      className={cn("rx-orb", `rx-orb--${state}`, `rx-orb--${size}`, className)}
      style={{ width: px, height: px }}
      role={label ? "img" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    >
      <span className="rx-orb__halo" />
      <span className="rx-orb__ring rx-orb__ring--outer" />
      <span className="rx-orb__ring rx-orb__ring--inner" />
      <span className="rx-orb__core">
        <span className="rx-orb__specular" />
      </span>
    </div>
  );
}
