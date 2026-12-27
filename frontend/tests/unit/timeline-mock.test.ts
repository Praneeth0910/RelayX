import { describe, expect, it } from "vitest";
import { derivePreviewTimelineProgress, getMockCaseTimeline } from "@/lib/timeline/mock-api";
import type { OperatorTimelineEvent } from "@/lib/timeline/contracts";

function event(
  source: OperatorTimelineEvent["source"],
  eventType: string,
  details: Record<string, string | number> = {},
): OperatorTimelineEvent {
  return {
    id: source + "-" + eventType,
    source,
    event_type: eventType,
    title: eventType,
    action_id: null,
    occurred_at: "2026-12-27T12:00:00Z",
    observed_at: "2026-12-27T12:00:01Z",
    details,
  };
}

describe("operator timeline mock response", () => {
  it("uses the three canonical source families and ascending order", async () => {
    const result = await getMockCaseTimeline("demo-conversation-1042", false, null, 50);
    expect(result.progress_status).toBe("RECOVERY_SECURED");
    expect(result.progress_label).toBe("Recovery secured");
    expect(result.items.map((item) => item.source)).toEqual([
      "TMS",
      "RELAYX",
      "RELAYX",
      "RELAYX",
      "TMS",
    ]);
    expect(result.items[0].details).toMatchObject({ reason_code: "CUSTOMER_NOT_REACHABLE" });
    expect(result.items.map((item) => item.occurred_at)).toEqual(
      [...result.items.map((item) => item.occurred_at)].sort(),
    );
    expect(result.items.find((item) =>
      item.source === "RELAYX" && item.event_type === "CUSTOMER_MESSAGE_DISPLAYED"
    )).toMatchObject({
      event_type: "CUSTOMER_MESSAGE_DISPLAYED",
      details: { display_state: "DISPLAYED", evidence: "AUTHENTICATED_RENDER_ACK" },
    });
  });

  it("derives Contacted only from the authenticated persisted render-ack tuple", async () => {
    const result = await getMockCaseTimeline("demo-conversation-1042", false, null, 50);
    expect(result.items.find((item) => item.title === "Delivered to chat")).toBeDefined();

    const actionOnly = derivePreviewTimelineProgress([
      event("RELAYX", "ACTION_ENQUEUED", { action_type: "REATTEMPT" }),
    ]);
    expect(actionOnly.status).toBe("NOT_YET_KNOWN");

    const renderAck = derivePreviewTimelineProgress([
      event("RELAYX", "CUSTOMER_MESSAGE_DISPLAYED", {
        display_state: "DISPLAYED",
        evidence: "AUTHENTICATED_RENDER_ACK",
      }),
    ]);
    expect(renderAck).toEqual({ status: "CONTACTED", label: "Contacted" });

    const provenanceOnly = derivePreviewTimelineProgress([
      event("RELAYX", "HUMAN_INTERVENTION_CREATED", { state: "ACTIVE" }),
    ]);
    expect(provenanceOnly.status).toBe("NOT_YET_KNOWN");

    const untrustedRecoveryEvent = derivePreviewTimelineProgress([
      event("RELAYX", "REATTEMPT_ACCEPTED"),
    ]);
    expect(untrustedRecoveryEvent.status).toBe("NOT_YET_KNOWN");

    const contactPlusTmsReattempt = derivePreviewTimelineProgress([
      event("RELAYX", "CUSTOMER_MESSAGE_DISPLAYED", {
        display_state: "DISPLAYED",
        evidence: "AUTHENTICATED_RENDER_ACK",
      }),
      event("TMS", "REATTEMPT_ACCEPTED"),
    ]);
    expect(contactPlusTmsReattempt).toEqual({
      status: "RECOVERY_SECURED",
      label: "Recovery secured",
    });

    expect(derivePreviewTimelineProgress([
      event("TMS", "FINAL_OUTCOME_CONFIRMED"),
    ]).status).toBe("RESOLVED");
    expect(derivePreviewTimelineProgress([
      event("TMS", "SHIPMENT_DELIVERED"),
    ]).status).toBe("RESCUED");

    const noCase = await getMockCaseTimeline("demo-empty", false);
    expect(noCase.progress_status).toBe("NOT_YET_KNOWN");
    expect(noCase.progress_label).toBe("Not yet known");
  });

  it("omits only audit rows when audit permission is absent", async () => {
    const without = await getMockCaseTimeline("demo-conversation-1042", false, null, 50);
    const withAudit = await getMockCaseTimeline("demo-conversation-1042", true, null, 50);
    expect(withAudit.items).toHaveLength(without.items.length + 1);
    expect(withAudit.items.filter((item) => item.source === "AUDIT")).toHaveLength(1);
    expect(withAudit.items.filter((item) => item.source !== "AUDIT")).toEqual(without.items);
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
