import type { ReactNode } from "react";

type EmptyStateProps = { icon: ReactNode; eyebrow: string; title: string; description: string; align?: "left" | "center" };
export function EmptyState({ icon, eyebrow, title, description, align = "left" }: EmptyStateProps) {
  return (
    <div className={`empty-state empty-state--${align}`}>
      <span className="empty-state__icon" aria-hidden="true">{icon}</span>
      <span className="eyebrow">{eyebrow}</span><h2>{title}</h2><p>{description}</p>
    </div>
  );
}
