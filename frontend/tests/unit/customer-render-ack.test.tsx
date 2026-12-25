import { act, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import {
  CustomerRenderAcknowledgementScheduler,
  useCustomerRenderAcknowledgement,
  type AcknowledgeOutboundMessage,
} from "@/lib/customer-chat/render-ack";

function RenderedOutboundMessage({
  messageId,
  acknowledge,
  retryToken = 0,
  onError,
}: {
  messageId: string;
  acknowledge: AcknowledgeOutboundMessage;
  retryToken?: number;
  onError?: (messageId: string, error: unknown) => void;
}) {
  useCustomerRenderAcknowledgement({
    messageId,
    rendered: true,
    acknowledge,
    retryToken,
    onError,
  });

  return <article data-testid={`outbound-${messageId}`}>Outbound message</article>;
}

describe("CustomerRenderAcknowledgementScheduler", () => {
  it("coalesces concurrent duplicate acknowledgements and remembers successful ACKs", async () => {
    const scheduler = new CustomerRenderAcknowledgementScheduler();
    let finish!: () => void;
    const pending = new Promise<void>((resolve) => {
      finish = resolve;
    });
    const acknowledge = vi.fn(() => pending);

    const first = scheduler.acknowledge("outbound-message-duplicate", acknowledge);
    const second = scheduler.acknowledge("outbound-message-duplicate", acknowledge);

    await act(async () => {
      await Promise.resolve();
    });
    expect(acknowledge).toHaveBeenCalledTimes(1);

    finish();
    await Promise.all([first, second]);

    await scheduler.acknowledge("outbound-message-duplicate", acknowledge);
    expect(acknowledge).toHaveBeenCalledTimes(1);
    expect(scheduler.hasAcknowledged("outbound-message-duplicate")).toBe(true);
  });

  it("allows retry after an ambiguous failure using the same message ID", async () => {
    const scheduler = new CustomerRenderAcknowledgementScheduler();
    const acknowledge = vi.fn<AcknowledgeOutboundMessage>()
      .mockRejectedValueOnce(new TypeError("ack response was lost"))
      .mockResolvedValueOnce(undefined);

    await expect(
      scheduler.acknowledge("outbound-message-retry", acknowledge),
    ).rejects.toThrow("ack response was lost");

    await scheduler.acknowledge("outbound-message-retry", acknowledge);

    expect(acknowledge.mock.calls).toEqual([
      ["outbound-message-retry"],
      ["outbound-message-retry"],
    ]);
    expect(scheduler.hasAcknowledged("outbound-message-retry")).toBe(true);
  });

  it("rejects blank message IDs before making a request", async () => {
    const scheduler = new CustomerRenderAcknowledgementScheduler();
    const acknowledge = vi.fn<AcknowledgeOutboundMessage>();

    await expect(scheduler.acknowledge("  ", acknowledge)).rejects.toThrow(
      "A message ID is required",
    );
    expect(acknowledge).not.toHaveBeenCalled();
  });
});

describe("useCustomerRenderAcknowledgement", () => {
  it("acknowledges only after the outbound bubble is committed to the DOM", async () => {
    const acknowledge = vi.fn(async (messageId: string) => {
      expect(screen.getByTestId(`outbound-${messageId}`)).toBeInTheDocument();
    });

    render(
      <RenderedOutboundMessage
        messageId="outbound-message-after-commit"
        acknowledge={acknowledge}
      />,
    );

    expect(screen.getByTestId("outbound-outbound-message-after-commit")).toBeInTheDocument();
    await waitFor(() => {
      expect(acknowledge).toHaveBeenCalledWith("outbound-message-after-commit");
    });
  });

  it("does not acknowledge when the message has not been marked rendered", async () => {
    const acknowledge = vi.fn<AcknowledgeOutboundMessage>();
    function NotRendered() {
      useCustomerRenderAcknowledgement({
        messageId: "outbound-message-not-rendered",
        rendered: false,
        acknowledge,
      });
      return <div>Pending message</div>;
    }

    render(<NotRendered />);
    await act(async () => {
      await Promise.resolve();
    });

    expect(acknowledge).not.toHaveBeenCalled();
  });

  it("retries the same message ID when the caller advances the retry token", async () => {
    const acknowledge = vi.fn<AcknowledgeOutboundMessage>()
      .mockRejectedValueOnce(new TypeError("temporary failure"))
      .mockResolvedValueOnce(undefined);
    const onError = vi.fn();

    const view = render(
      <RenderedOutboundMessage
        messageId="outbound-message-retry-hook"
        acknowledge={acknowledge}
        onError={onError}
      />,
    );

    await waitFor(() => {
      expect(onError).toHaveBeenCalledWith(
        "outbound-message-retry-hook",
        expect.any(TypeError),
      );
    });

    view.rerender(
      <RenderedOutboundMessage
        messageId="outbound-message-retry-hook"
        acknowledge={acknowledge}
        retryToken={1}
        onError={onError}
      />,
    );

    await waitFor(() => {
      expect(acknowledge).toHaveBeenCalledTimes(2);
    });
    expect(acknowledge.mock.calls).toEqual([
      ["outbound-message-retry-hook"],
      ["outbound-message-retry-hook"],
    ]);
  });
});
