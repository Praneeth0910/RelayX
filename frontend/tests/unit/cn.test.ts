import { describe, expect, it } from "vitest";
import { cn } from "@/lib/utils/cn";

describe("cn", () => {
  it("joins defined classes and ignores false values", () => {
    expect(cn("button", false, undefined, "button--primary")).toBe("button button--primary");
  });
});
