import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { CustomerProposalCard } from "@/components/customer-chat/customer-proposal-card";

const proposal = {
  proposal_id: "proposal-opaque-1",
  status: "PENDING" as const,
  expires_at: new Date(Date.now() + 60_000).toISOString(),
};

describe("CustomerProposalCard", () => {
  it("passes only the opaque proposal ID to the preview confirmation handler", async () => {
    const user = userEvent.setup();
    const onConfirm = vi.fn();
    render(
      <CustomerProposalCard
        proposal={proposal}
        prompt={{ kind: "REATTEMPT_SLOT", text: "A reattempt is proposed for tomorrow.", allowed_values: ["afternoon"] }}
        previewOnly
        onConfirm={onConfirm}
      />,
    );

    expect(screen.getByText(/local preview only/i)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /confirm reattempt/i }));
    expect(onConfirm).toHaveBeenCalledOnce();
    expect(onConfirm).toHaveBeenCalledWith("proposal-opaque-1");
  });

  it("does not offer confirmation for an expired or invalid deadline", () => {
    render(
      <CustomerProposalCard
        proposal={{ ...proposal, expires_at: "not-a-date" }}
        onConfirm={vi.fn()}
      />,
    );

    expect(screen.getByText(/this proposal has expired/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /confirm reattempt/i })).not.toBeInTheDocument();
  });
});
