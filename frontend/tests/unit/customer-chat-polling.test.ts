import { describe, expect, it } from "vitest";
import type { CustomerMessage } from "@/lib/customer-chat/contracts";
import {
  getCustomerConversationPollDelayMs,
  hasPendingCustomerDisplay,
} from "@/lib/customer-chat/polling";

const message = (display_state: CustomerMessage["display_state"]): CustomerMessage => ({
  id: "message-1",
  direction: "OUTBOUND",
  text: "A reply is ready.",
  language: "en",
  created_at: "2026-12-25T08:00:00Z",
  display_state,
  displayed_at: display_state === "DISPLAYED" ? "2026-12-25T08:00:01Z" : null,
});

describe("customer conversation polling", () => {
  it("uses two-second polling while outbound messages are queued or awaiting render", () => {
    expect(hasPendingCustomerDisplay([message("QUEUED")])).toBe(true);
    expect(hasPendingCustomerDisplay([message("AVAILABLE")])).toBe(true);
    expect(getCustomerConversationPollDelayMs(true, 4)).toBe(2_000);
  });

  it("backs off when no outbound display is pending", () => {
    expect(hasPendingCustomerDisplay([message("DISPLAYED")])).toBe(false);
    expect(getCustomerConversationPollDelayMs(false, 0)).toBe(5_000);
    expect(getCustomerConversationPollDelayMs(false, 1)).toBe(10_000);
    expect(getCustomerConversationPollDelayMs(false, 2)).toBe(20_000);
    expect(getCustomerConversationPollDelayMs(false, 3)).toBe(30_000);
    expect(getCustomerConversationPollDelayMs(false, 9)).toBe(30_000);
  });

  it("does not treat inbound messages as pending outbound rendering", () => {
    expect(hasPendingCustomerDisplay([{ ...message("QUEUED"), direction: "INBOUND" }])).toBe(false);
  });
});
