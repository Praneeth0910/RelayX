import { describe, expect, it, vi } from "vitest";
import { consumeCustomerGrantFragment } from "@/lib/customer-chat/grant-fragment";

describe("customer one-time grant fragment", () => {
  it("removes the fragment before returning the token", () => {
    const replaceUrl = vi.fn();
    const token = consumeCustomerGrantFragment({
      location: { hash: "#token=single-use-token", pathname: "/chat", search: "?source=email" },
      replaceUrl,
    });
    expect(token).toBe("single-use-token");
    expect(replaceUrl).toHaveBeenCalledOnce();
    expect(replaceUrl).toHaveBeenCalledWith("/chat?source=email");
  });

  it("accepts the grant alias and removes it from history", () => {
    const replaceUrl = vi.fn();
    expect(consumeCustomerGrantFragment({
      location: { hash: "#grant=another-token", pathname: "/chat", search: "" },
      replaceUrl,
    })).toBe("another-token");
    expect(replaceUrl).toHaveBeenCalledWith("/chat");
  });

  it("does not change history when there is no supported grant field", () => {
    const replaceUrl = vi.fn();
    expect(consumeCustomerGrantFragment({
      location: { hash: "#campaign=spring", pathname: "/chat", search: "" },
      replaceUrl,
    })).toBeNull();
    expect(replaceUrl).not.toHaveBeenCalled();
  });
});
