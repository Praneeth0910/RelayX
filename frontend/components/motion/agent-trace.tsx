"use client";

import { useState } from "react";
import { Check, ChevronDown, Clock, ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils/cn";

export type TraceStepStatus = "ready" | "pending" | "guarded";

export interface AgentTraceStep {
  id: string;
  label: string;
  boundary: string;
  status: TraceStepStatus;
  detail: string;
}

export interface AgentTraceProps {
  title: string;
  eyebrow?: string;
  steps: readonly AgentTraceStep[];
  className?: string;
}

/**
 * affectUI-inspired single-file agent execution trace & safety-boundary rail.
 * Displays deterministic pipeline stages with smooth expandable details and
 * zero external dependencies.
 */
export function AgentTrace({ title, eyebrow, steps, className }: Readonly<AgentTraceProps>) {
  const [openId, setOpenId] = useState<string | null>(steps[0]?.id ?? null);

  return (
    <section className={cn("rx-trace", className)} aria-label={title}>
      <header className="rx-trace__header">
        <div>
          {eyebrow ? <span className="eyebrow">{eyebrow}</span> : null}
          <h3 className="rx-trace__title">{title}</h3>
        </div>
        <span className="rx-trace__pill">
          <ShieldCheck size={12} aria-hidden="true" />
          Deterministic pipeline
        </span>
      </header>
      <ol className="rx-trace__list">
        {steps.map((step, idx) => {
          const isOpen = openId === step.id;
          return (
            <li
              key={step.id}
              className={cn(
                "rx-trace__item",
                `rx-trace__item--${step.status}`,
                isOpen && "rx-trace__item--open",
              )}
            >
              <button
                type="button"
                className="rx-trace__trigger"
                aria-expanded={isOpen}
                onClick={() => setOpenId(isOpen ? null : step.id)}
              >
                <span className="rx-trace__node" aria-hidden="true">
                  {step.status === "ready" ? (
                    <Check size={11} strokeWidth={2.5} />
                  ) : step.status === "guarded" ? (
                    <ShieldCheck size={11} strokeWidth={2.2} />
                  ) : (
                    <Clock size={11} strokeWidth={2.2} />
                  )}
                </span>
                <span className="rx-trace__meta">
                  <strong>
                    {idx + 1}. {step.label}
                  </strong>
                  <small>{step.boundary}</small>
                </span>
                <ChevronDown
                  size={14}
                  aria-hidden="true"
                  className={cn("rx-trace__chevron", isOpen && "rx-trace__chevron--open")}
                />
              </button>
              {isOpen ? (
                <div className="rx-trace__detail">
                  <p>{step.detail}</p>
                </div>
              ) : null}
            </li>
          );
        })}
      </ol>
    </section>
  );
}
