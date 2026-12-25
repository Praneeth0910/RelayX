import { describe, expect, it } from "vitest";
import {
  getConversationFixture,
  getQueueFixtures,
  getTranscriptPage,
} from "@/lib/fixtures/operator-conversation";

describe("operator conversation demo fixtures", () => {
  it("returns only the known synthetic conversation fixtures", () => {
    expect(getConversationFixture("demo-conversation-1042")?.id).toBe("demo-conversation-1042");
    expect(getConversationFixture("real-customer-123")).toBeNull();
  });

  it("keeps conversation state and action lifecycle as separate fields", () => {
    const conversation = getConversationFixture("demo-conversation-1042");
    expect(conversation?.status).toBe("HUMAN_ACTIVE");
    expect(conversation?.actions[0]?.status).toBe("ACCEPTED");
    expect(conversation?.actions[1]?.status).toBe("PENDING");
    expect(conversation?.status).not.toBe(conversation?.actions[0]?.status);
  });

  it("exposes only masked shipment and opaque owner references", () => {
    const conversation = getConversationFixture("demo-conversation-1042");
    expect(conversation?.shipment.maskedAwb).toContain("•");
    expect(conversation?.owner.reference).toMatch(/^OPS-••/);
    expect(conversation?.shipment.maskedAwb).not.toContain("123456789012");
  });

  it("filters the synthetic queue without exposing unmasked identifiers", () => {
    const all = getQueueFixtures();
    expect(all).toHaveLength(4);
    expect(getQueueFixtures({ status: "HUMAN_QUEUE" })).toHaveLength(1);
    expect(getQueueFixtures({ query: "1044" })[0]?.displayId).toBe("CASE-•••-1044");
    expect(all.every((item) => item.shipment.maskedAwb.includes("•"))).toBe(true);
  });

  it("returns a stable first transcript page and cursor for pagination", () => {
    const first = getTranscriptPage("demo-conversation-1042", null, 3);
    expect(first.kind).toBe("page");
    if (first.kind !== "page") return;

    expect(first.items.map((item) => item.id)).toEqual([
      "demo-message-01",
      "demo-message-02",
      "demo-message-03",
    ]);
    expect(first.total).toBe(6);
    expect(first.nextCursor).toBe("3");

    const second = getTranscriptPage("demo-conversation-1042", first.nextCursor, 3);
    expect(second.kind).toBe("page");
    if (second.kind !== "page") return;

    expect(second.items.map((item) => item.id)).toEqual([
      "demo-message-04",
      "demo-message-05",
      "demo-message-06",
    ]);
    expect(second.nextCursor).toBeNull();
  });

  it("returns explicit empty and error results instead of fabricating messages", () => {
    expect(getTranscriptPage("demo-empty", null).kind).toBe("empty");
    expect(getTranscriptPage("missing-demo", null).kind).toBe("error");
    expect(getTranscriptPage("demo-conversation-1042", "not-a-cursor").kind).toBe("error");
  });
});
