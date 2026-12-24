import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TextField } from "@/components/ui/text-field";

describe("TextField", () => {
  it("associates its label and hint with the input", () => {
    render(<TextField label="Pincode" hint="Enter the delivery pincode." />);
    const input = screen.getByRole("textbox", { name: "Pincode" });
    expect(input).toHaveAccessibleDescription("Enter the delivery pincode.");
  });

  it("announces validation errors and marks the field invalid", () => {
    render(<TextField label="Pincode" error="Enter a valid pincode." />);
    const input = screen.getByRole("textbox", { name: "Pincode" });
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription("Enter a valid pincode.");
  });
});
