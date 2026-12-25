import { describe, expect, it } from "vitest";
import { getMockCaseTimeline } from "@/lib/timeline/mock-api";

describe("operator timeline mock response", () => {
  it("uses the five canonical source families and ascending order", async () => {
    const result = await getMockCaseTimeline("demo-conversation-1042", false, null, 50);
    expect(result.progress_status).toBe("RECOVERY_SECURED");
    expect(result.progress_label).toBe("Recovery secured");
    expect(result.items.map((event) => event.source)).toEqual([
      "TMS",
      "ACTION",
      "CUSTOMER_COMMUNICATION",
      "HUMAN_INTERVENTION",
      "TMS",
    ]);
    expect(result.items[0].details).toMatchObject({ reason_code: "CUSTOMER_NOT_REACHABLE" });
    expect(result.items.map((event) => event.occurred_at)).toEqual(
      [...result.items.map((event) => event.occurred_at)].sort(),
    );
    expect(result.items.find((event) => event.source === "CUSTOMER_COMMUNICATION")).toMatchObject({
      event_type: "CUSTOMER_MESSAGE_DISPLAYED",
      details: { display_state: "DISPLAYED", evidence: "AUTHENTICATED_RENDER_ACK" },
    });
  });

  it("derives Contacted only from authenticated persisted DISPLAYED evidence", async () => {
    const result = await getMockCaseTimeline("demo-conversation-1042", false, null, 50);
    expect(result.items.find((event) => event.title === "Delivered to chat")).toBeDefined();

    const noCase = await getMockCaseTimeline("demo-empty", false);
    expect(noCase.progress_status).toBe("NOT_YET_KNOWN");
    expect(noCase.progress_label).toBe("Not yet known");
  });

  it("omits only audit rows when audit permission is absent", async () => {
    const without = await getMockCaseTimeline("demo-conversation-1042", false, null, 50);
    const withAudit = await getMockCaseTimeline("demo-conversation-1042", true, null, 50);
    expect(withAudit.items).toHaveLength(without.items.length + 1);
    expect(withAudit.items.filter((event) => event.source === "RELAYX_AUDIT")).toHaveLength(1);
    expect(withAudit.items.filter((event) => event.source !== "RELAYX_AUDIT")).toEqual(without.items);
  });

  it("supports fixture-only cursor paging and rejects malformed cursors", async () => {
    const first = await getMockCaseTimeline("demo-conversation-1042", false, null, 2);
    expect(first.items).toHaveLength(2);
    expect(first.has_more).toBe(true);
    const second = await getMockCaseTimeline("demo-conversation-1042", false, first.next_cursor, 2);
    expect(second.items[0].id).not.toBe(first.items[0].id);
    await expect(getMockCaseTimeline("demo-conversation-1042", false, "../", 2)).rejects.toThrow();
  });
});
