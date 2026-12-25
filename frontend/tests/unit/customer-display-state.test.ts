import { describe, expect, it } from "vitest";
import { customerMessageDisplayStateLabel } from "@/lib/customer-chat/display-state-label";

describe("customer message display-state labels", () => {
  it("shows AVAILABLE as eligible in chat but still pending render", () => {
    expect(customerMessageDisplayStateLabel("AVAILABLE")).toBe(
      "Available in chat · pending render",
    );
    expect(customerMessageDisplayStateLabel("AVAILABLE")).not.toMatch(/displayed|contacted|delivered/i);
  });

  it("reserves the displayed label for authenticated render acknowledgement", () => {
    expect(customerMessageDisplayStateLabel("DISPLAYED")).toBe("Displayed in chat");
  });

  it("keeps queue acceptance distinct from availability and display", () => {
    expect(customerMessageDisplayStateLabel("QUEUED")).toBe("Queued");
    expect(customerMessageDisplayStateLabel("QUEUED")).not.toBe(
      customerMessageDisplayStateLabel("AVAILABLE"),
    );
  });

  it("retains terminal and non-applicable safety labels", () => {
    expect(customerMessageDisplayStateLabel("SUPPRESSED")).toBe("Suppressed");
    expect(customerMessageDisplayStateLabel("UNKNOWN_OUTCOME")).toBe("Status not yet known");
    expect(customerMessageDisplayStateLabel("FAILED")).toBe("Not sent");
    expect(customerMessageDisplayStateLabel("NOT_APPLICABLE")).toBe("Not applicable");
  });
});
