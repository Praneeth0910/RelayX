import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AgentTrace, type AgentTraceStep } from "@/components/motion/agent-trace";
import { AiOrb } from "@/components/motion/ai-orb";
import { CommandSurface } from "@/components/motion/command-surface";
import { ShimmerButton } from "@/components/motion/shimmer-button";

const SAMPLE_STEPS: readonly AgentTraceStep[] = [
  {
    id: "s1",
    label: "Redaction",
    boundary: "Privacy gate",
    status: "guarded",
    detail: "Masks PII before model invocation.",
  },
  {
    id: "s2",
    label: "Policy",
    boundary: "Deterministic check",
    status: "ready",
    detail: "Validates date and slot.",
  },
];

describe("Studio motion primitives", () => {
  it("renders AiOrb with state class and optional accessible label", () => {
    render(<AiOrb state="thinking" size="md" label="Assistant thinking" />);
    const orb = screen.getByRole("img", { name: "Assistant thinking" });
    expect(orb).toHaveClass("rx-orb", "rx-orb--thinking", "rx-orb--md");
  });

  it("expands and collapses AgentTrace steps", () => {
    render(<AgentTrace eyebrow="TRACE" title="Pipeline" steps={SAMPLE_STEPS} />);
    expect(screen.getByText("Masks PII before model invocation.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /2\. Policy/i }));
    expect(screen.getByText("Validates date and slot.")).toBeInTheDocument();
  });

  it("renders CommandSurface and ShimmerButton cleanly", () => {
    render(
      <CommandSurface>
        <ShimmerButton>Continue</ShimmerButton>
      </CommandSurface>,
    );
    expect(screen.getByRole("button", { name: "Continue" })).toHaveClass("rx-shimmer-btn");
  });
});
