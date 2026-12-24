import { MessagesSquare } from "lucide-react";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";

export default function ConversationPage() {
  return (
    <div className="page-stack">
      <PageHeading eyebrow="WORKSPACE / CASE DETAIL" title="Conversation workspace." description="Transcript, shipment context, action lifecycle and audit history will share one case view." />
      <Panel className="empty-panel empty-panel--large">
        <EmptyState
          icon={<MessagesSquare size={20} strokeWidth={1.7} />}
          eyebrow="CASE DETAIL CONTRACT PENDING"
          title="No conversation was requested."
          description="This route is only a layout foundation. The UI will not infer a case from its URL or claim that an operator has access until the customer-safe and operator-authenticated contracts are in place."
        />
      </Panel>
    </div>
  );
}
