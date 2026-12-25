import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import ConversationPage from "@/app/(ops)/conversations/[id]/page";

describe("ConversationPage (M2 synthetic workspace)", () => {
  it("renders synthetic demo disclosure, masked AWB, transcript, and dual-source timeline without action controls", async () => {
    const ui = await ConversationPage({
      params: Promise.resolve({ id: "conv-demo-001" }),
    });
    render(ui);

    expect(
      screen.getByText("DEMO / SYNTHETIC DATA — NOT CONNECTED TO LIVE RELAYX"),
    ).toBeInTheDocument();
    expect(screen.getByText("Conversation conv-demo-001")).toBeInTheDocument();
    expect(screen.getByText("AWB-****-9042")).toBeInTheDocument();
    expect(screen.getByText("Synthetic Message Transcript")).toBeInTheDocument();
    expect(
      screen.getByText("Dual-Source Timeline (TMS vs. RelayX Audit)"),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
