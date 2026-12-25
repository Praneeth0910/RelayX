import { describe, expect, it, vi } from "vitest";
import { CustomerProposalConfirmationCoordinator } from "@/lib/customer-chat/proposal-confirmation";

const confirmed = {
  proposal_id: "proposal-1",
  status: "CONFIRMED" as const,
  confirmed_at: "2026-12-25T08:00:00Z",
  replayed: false,
  request_id: "request-1",
};

describe("proposal confirmation idempotency", () => {
  it("reuses the same operation key after an ambiguous response", async () => {
    const coordinator = new CustomerProposalConfirmationCoordinator(() => "confirm-key-1");
    const send = vi.fn()
      .mockRejectedValueOnce(new TypeError("response lost"))
      .mockResolvedValueOnce(confirmed);

    await expect(coordinator.confirm("proposal-1", send)).rejects.toThrow("response lost");
    expect(coordinator.getPendingIdempotencyKey("proposal-1")).toBe("confirm-key-1");
    await expect(coordinator.confirm("proposal-1", send)).resolves.toEqual(confirmed);
    expect(send).toHaveBeenNthCalledWith(1, "proposal-1", "confirm-key-1");
    expect(send).toHaveBeenNthCalledWith(2, "proposal-1", "confirm-key-1");
    expect(coordinator.getPendingIdempotencyKey("proposal-1")).toBeNull();
  });

  it("sends only once after a proposal has been confirmed", async () => {
    const coordinator = new CustomerProposalConfirmationCoordinator(() => "confirm-key-2");
    const send = vi.fn().mockResolvedValue(confirmed);
    await coordinator.confirm("proposal-1", send);
    await coordinator.confirm("proposal-1", send);
    expect(send).toHaveBeenCalledOnce();
  });
});
