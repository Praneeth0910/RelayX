import { MessageCircle } from "lucide-react";
import { EmptyState } from "@/components/ui/empty-state";
import { Panel } from "@/components/ui/panel";

export default function CustomerChatPage() {
  return (
    <main className="customer-page" id="customer-main" tabIndex={-1}>
      <div className="customer-page__intro">
        <span className="eyebrow">DELIVERY SUPPORT</span>
        <h1>A clearer way forward.</h1>
        <p>When the conversation channel is connected, customers will be able to clarify delivery details in their preferred language and review each proposed next step.</p>
      </div>
      <Panel className="customer-preview-card">
        <EmptyState
          icon={<MessageCircle size={20} strokeWidth={1.7} />}
          eyebrow="CONVERSATION CHANNEL PENDING"
          title="This conversation is not connected."
          description="No message has been sent and no shipment has been looked up. The customer access and conversation APIs must be approved before this surface becomes interactive."
          align="center"
        />
      </Panel>
      <p className="customer-page__footnote">RelayX will never report a delivery change before the service confirms it.</p>
    </main>
  );
}
