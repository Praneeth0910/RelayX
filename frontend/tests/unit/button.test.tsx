import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Button } from "@/components/ui/button";

describe("Button", () => {
  it("exposes its accessible name and forwards click events", () => {
    const onClick = vi.fn();
    render(<Button onClick={onClick}>Open queue</Button>);
    fireEvent.click(screen.getByRole("button", { name: "Open queue" }));
    expect(onClick).toHaveBeenCalledOnce();
  });

  it("supports disabled state without losing its label", () => {
    render(<Button disabled>Save changes</Button>);
    expect(screen.getByRole("button", { name: "Save changes" })).toBeDisabled();
  });

  it("applies the requested visual variant", () => {
    render(<Button variant="secondary">Cancel</Button>);
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveClass("button--secondary");
  });
});
