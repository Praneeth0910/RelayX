import { describe, expect, it } from "vitest";
import type { CustomerMessage } from "@/lib/customer-chat/contracts";
import { customerMessageStatusLabel } from "@/lib/customer-chat/message-status";

const baseMessage: CustomerMessage = {
  id: "message-42",
  direction: "INBOUND",
  text: "Please try tomorrow.",
  language: "en",
  created_at: "2026-12-25T08:00:00Z",
  display_state: null,
  displayed_at: null,
};

describe("customer message status semantics", () => {
  it("shows Sent only after acceptance of the exact message ID", () => {
    expect(customerMessageStatusLabel(baseMessage, new Set())).toBe("Received");
    expect(customerMessageStatusLabel(baseMessage, new Set(["another-id"]))).toBe("Received");
    expect(customerMessageStatusLabel(baseMessage, new Set(["message-42"]))).toBe("Sent");
  });

  it("shows Delivered to chat only for persisted DISPLAYED", () => {
    const displayed = { ...baseMessage, direction: "OUTBOUND" as const, display_state: "DISPLAYED" as const, displayed_at: "2026-12-25T08:01:00Z" };
    expect(customerMessageStatusLabel(displayed, new Set())).toBe("Delivered to chat");
    expect(customerMessageStatusLabel({ ...displayed, display_state: "AVAILABLE" }, new Set())).toBe("Available in chat · pending render");
  });

  it("never invents a Read or external-provider receipt", () => {
    const labels = [
      customerMessageStatusLabel(baseMessage, new Set()),
      customerMessageStatusLabel(baseMessage, new Set(["message-42"])),
      customerMessageStatusLabel({ ...baseMessage, direction: "OUTBOUND", display_state: "DISPLAYED" }, new Set()),
    ];
    expect(labels.some((label) => label === "Read")).toBe(false);
    expect(labels.join(" ").toLowerCase()).not.toMatch(/whatsapp|sms|carrier/);
  });
});
