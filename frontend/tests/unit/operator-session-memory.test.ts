import { describe, expect, it } from "vitest";
import { InMemoryOperatorAccessTokenProvider } from "@/lib/ops/session-memory";

describe("operator access token memory", () => {
  it("stores only in memory and clears the value", async () => {
    const provider = new InMemoryOperatorAccessTokenProvider();
    provider.setAccessToken("access-token");
    await expect(provider.getAccessToken()).resolves.toBe("access-token");
    provider.clear();
    await expect(provider.getAccessToken()).resolves.toBeNull();
  });
});
