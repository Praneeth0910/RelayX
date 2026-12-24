import { AlertCircle, Clock3, LoaderCircle } from "lucide-react";
import type { ReactNode } from "react";

type StateMessageProps = {
  title: string;
  description?: string;
};

function StateMessage({
  title,
  description,
  tone,
  icon,
  role,
}: StateMessageProps & {
  tone: "loading" | "error" | "stale";
  icon: ReactNode;
  role: "status" | "alert";
}) {
  return (
    <div className={`state-message state-message--${tone}`} role={role} aria-live={role === "status" ? "polite" : undefined}>
      <span className="state-message__icon" aria-hidden="true">{icon}</span>
      <div className="state-message__copy">
        <strong className="state-message__title">{title}</strong>
        {description ? <p className="state-message__description">{description}</p> : null}
      </div>
    </div>
  );
}

export function LoadingState({
  title = "Loading",
  description,
}: Partial<StateMessageProps>) {
  return (
    <StateMessage
      tone="loading"
      role="status"
      title={title}
      description={description}
      icon={<LoaderCircle className="state-message__spinner" size={16} />}
    />
  );
}

export function ErrorState({
  title = "Something went wrong",
  description,
}: Partial<StateMessageProps>) {
  return (
    <StateMessage
      tone="error"
      role="alert"
      title={title}
      description={description}
      icon={<AlertCircle size={16} />}
    />
  );
}

export function StaleState({
  title = "This information may be out of date",
  description,
}: Partial<StateMessageProps>) {
  return (
    <StateMessage
      tone="stale"
      role="status"
      title={title}
      description={description}
      icon={<Clock3 size={16} />}
    />
  );
}
