import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils/cn";

export interface ShimmerButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary";
  size?: "sm" | "md" | "lg";
}

/**
 * beUI / Originkit-inspired tactile button with spring press physics and a
 * restrained specular hover sheen. Zero external dependencies.
 */
export function ShimmerButton({
  className,
  variant = "primary",
  size = "md",
  type = "button",
  ...props
}: Readonly<ShimmerButtonProps>) {
  return (
    <button
      type={type}
      className={cn("button", `button--${variant}`, `button--${size}`, "rx-shimmer-btn", className)}
      {...props}
    />
  );
}
