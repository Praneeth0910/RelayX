import { describe, expect, it } from "vitest";
import { customerMessageDisplayStateLabel } from "@/lib/customer-chat/display-state-label";

describe("customer web-chat display copy", () => {
  it("uses Delivered to chat only for the persisted DISPLAYED state", () => {
    expect(customerMessageDisplayStateLabel("DISPLAYED")).toBe("Delivered to chat");
    expect(customerMessageDisplayStateLabel("AVAILABLE")).toBe("Available in chat · pending render");
    expect(customerMessageDisplayStateLabel("QUEUED")).toBe("Queued");
  });

  it("does not invent a read receipt or carrier delivery label", () => {
    const labels = [
      "NOT_APPLICABLE",
      "QUEUED",
      "AVAILABLE",
      "DISPLAYED",
      "SUPPRESSED",
      "UNKNOWN_OUTCOME",
      "FAILED",
    ] as const;
    for (const state of labels) {
      const label = customerMessageDisplayStateLabel(state);
      expect(label.toLowerCase()).not.toContain("read");
      expect(label.toLowerCase()).not.toContain("whatsapp");
      expect(label.toLowerCase()).not.toContain("sms");
      expect(label.toLowerCase()).not.toContain("carrier");
    }
  });
});
