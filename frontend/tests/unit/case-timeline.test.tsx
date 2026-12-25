import { act, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { OperatorConversationTimelineResponse } from "@/lib/timeline/contracts";
import { CaseTimeline, type TimelineLoader } from "@/components/timeline/case-timeline";

const { getMockCaseTimeline } = vi.hoisted(() => ({
  getMockCaseTimeline: vi.fn(),
}));

vi.mock("@/lib/timeline/mock-api", () => ({ getMockCaseTimeline }));

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((complete) => {
    resolve = complete;
  });
  return { promise, resolve };
}

function timelineResponse(
  conversationId: string,
  title: string,
  nextCursor: string | null = null,
): OperatorConversationTimelineResponse {
  return {
    conversation_id: conversationId,
    progress_status: "NOT_YET_KNOWN",
    progress_label: "Not yet known",
    items: [
      {
        id: `event-${conversationId}-${title}`,
        source: "TMS",
        event_type: "SAMPLE_EVENT",
        title,
        action_id: null,
        occurred_at: "2026-12-25T10:00:00Z",
        observed_at: "2026-12-25T10:00:01Z",
        details: {},
      },
    ],
    limit: 3,
    next_cursor: nextCursor,
    has_more: nextCursor !== null,
    request_id: `request-${conversationId}`,
  };
}

describe("CaseTimeline conversation lifecycle", () => {
  beforeEach(() => {
    getMockCaseTimeline.mockReset();
  });

  it("hides the previous conversation while the new key loads and ignores its late response", async () => {
    const firstRequest = deferred<OperatorConversationTimelineResponse>();
    const secondRequest = deferred<OperatorConversationTimelineResponse>();
    getMockCaseTimeline
      .mockReturnValueOnce(firstRequest.promise)
      .mockReturnValueOnce(secondRequest.promise);

    const view = render(<CaseTimeline conversationId="conversation-a" />);
    expect(screen.getByText("Loading sample timeline")).toBeInTheDocument();

    view.rerender(<CaseTimeline conversationId="conversation-b" />);
    expect(screen.getByText("Loading sample timeline")).toBeInTheDocument();
    expect(screen.queryByText("Conversation A event")).not.toBeInTheDocument();

    await act(async () => {
      firstRequest.resolve(timelineResponse("conversation-a", "Conversation A event"));
    });
    expect(screen.getByText("Loading sample timeline")).toBeInTheDocument();
    expect(screen.queryByText("Conversation A event")).not.toBeInTheDocument();

    await act(async () => {
      secondRequest.resolve(timelineResponse("conversation-b", "Conversation B event"));
    });
    expect(await screen.findByText("Conversation B event")).toBeInTheDocument();
    expect(screen.queryByText("Conversation A event")).not.toBeInTheDocument();
  });

  it("does not append an older page from a previous conversation after navigation", async () => {
    const olderPage = deferred<OperatorConversationTimelineResponse>();
    getMockCaseTimeline
      .mockResolvedValueOnce(
        timelineResponse("conversation-a", "Conversation A newest", "cursor-a"),
      )
      .mockReturnValueOnce(olderPage.promise)
      .mockResolvedValueOnce(
        timelineResponse("conversation-b", "Conversation B newest"),
      );

    const view = render(<CaseTimeline conversationId="conversation-a" />);
    expect(await screen.findByText("Conversation A newest")).toBeInTheDocument();

    await act(async () => {
      screen.getByRole("button", { name: "Load older activity" }).click();
    });

    view.rerender(<CaseTimeline conversationId="conversation-b" />);
    expect(await screen.findByText("Conversation B newest")).toBeInTheDocument();
    expect(screen.queryByText("Conversation A newest")).not.toBeInTheDocument();

    await act(async () => {
      olderPage.resolve(
        timelineResponse("conversation-a", "Conversation A older"),
      );
    });

    expect(screen.getByText("Conversation B newest")).toBeInTheDocument();
    expect(screen.queryByText("Conversation A older")).not.toBeInTheDocument();
  });
  it("uses an injected loader and removes preview-only disclosure only when explicitly disabled", async () => {
    const response = timelineResponse(
      "conversation-live",
      "Authoritative timeline event",
    );
    const loader = vi.fn<TimelineLoader>().mockResolvedValue(response);

    render(
      <CaseTimeline
        conversationId="conversation-live"
        loadTimeline={loader}
        preview={false}
      />,
    );

    expect(
      await screen.findByText("Authoritative timeline event"),
    ).toBeInTheDocument();
    expect(loader).toHaveBeenCalledWith("conversation-live", null, 3);
    expect(screen.getByText("Operational timeline")).toBeInTheDocument();
    expect(screen.queryByText(/Local fixture only/)).not.toBeInTheDocument();
    expect(
      screen.getByText(/connected service filters them for the authenticated operator/),
    ).toBeInTheDocument();
  });

  it("keeps the synthetic disclosure and badge when using the default mock loader", async () => {
    getMockCaseTimeline.mockResolvedValueOnce(
      timelineResponse("demo-conversation-1042", "Sample timeline event"),
    );

    render(<CaseTimeline conversationId="demo-conversation-1042" />);

    expect(await screen.findByText("Sample timeline event")).toBeInTheDocument();
    expect(screen.getByText("Synthetic preview")).toBeInTheDocument();
    expect(screen.getByText(/Local fixture only/)).toBeInTheDocument();
  });

});
