import { describe, expect, it } from "vitest";
import { getCustomerChatMode, isCustomerChatLiveMode } from "@/lib/customer-chat/live-mode";

describe("customer chat mode selection", () => {
  it("keeps LOCAL MOCK as the default", () => {
    expect(getCustomerChatMode(undefined)).toBe("mock");
    expect(getCustomerChatMode("")).toBe("mock");
    expect(getCustomerChatMode("preview")).toBe("mock");
  });

  it("selects live mode only for the explicit live value", () => {
    expect(getCustomerChatMode("live")).toBe("live");
    expect(getCustomerChatMode(" LIVE ")).toBe("live");
    expect(getCustomerChatMode("true")).toBe("mock");
  });
});
