import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ErrorState, LoadingState, StaleState } from "@/components/ui/status-state";

describe("status feedback primitives", () => {
  it("announces loading feedback politely", () => {
    render(<LoadingState title="Loading queue" description="The queue is being requested." />);
    expect(screen.getByRole("status")).toHaveAttribute("aria-live", "polite");
    expect(screen.getByText("Loading queue")).toBeVisible();
  });

  it("exposes an error as an alert without needing color to convey meaning", () => {
    render(<ErrorState title="Queue unavailable" description="The service did not respond." />);
    expect(screen.getByRole("alert")).toHaveTextContent("Queue unavailable");
    expect(screen.getByRole("alert")).toHaveTextContent("The service did not respond.");
  });

  it("announces stale information as a status message", () => {
    render(<StaleState title="Data may be stale" />);
    expect(screen.getByRole("status")).toHaveTextContent("Data may be stale");
  });
});
