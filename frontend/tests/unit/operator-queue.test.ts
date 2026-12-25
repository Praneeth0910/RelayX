import { describe, expect, it } from "vitest";
import { getQueueFixtures } from "@/lib/fixtures/operator-conversation";

describe("synthetic operations queue fixtures", () => {
  it("returns a bounded set of synthetic cases with masked shipment identifiers", () => {
    const cases = getQueueFixtures();
    expect(cases).toHaveLength(4);
    expect(cases.every((item) => item.id.startsWith("demo-"))).toBe(true);
    expect(cases.every((item) => item.shipment.maskedAwb.includes("•"))).toBe(true);
  });

  it("filters by conversation state and ownership", () => {
    expect(getQueueFixtures({ status: "HUMAN_QUEUE" }).map((item) => item.id)).toEqual(["demo-conversation-1043"]);
    expect(getQueueFixtures({ owner: "ASSIGNED" }).every((item) => item.owner.state === "ACTIVE")).toBe(true);
    expect(getQueueFixtures({ owner: "UNASSIGNED" }).every((item) => item.owner.state !== "ACTIVE")).toBe(true);
  });

  it("searches masked case fields", () => {
    expect(getQueueFixtures({ query: "1044" })[0]?.displayId).toBe("CASE-•••-1044");
    expect(getQueueFixtures({ query: "customer unavailable" }).length).toBeGreaterThan(0);
    expect(getQueueFixtures({ query: "not-a-case" })).toHaveLength(0);
  });
});


describe("synthetic queue ordering", () => {
  it("sorts fixture cases newest first using their sample activity timestamps", () => {
    expect(getQueueFixtures().map((item) => item.id)).toEqual([
      "demo-conversation-1045",
      "demo-conversation-1044",
      "demo-conversation-1043",
      "demo-conversation-1042",
    ]);
  });
});
