import { ListFilter } from "lucide-react";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";

export default function QueuePage() {
  return (
    <div className="page-stack">
      <PageHeading eyebrow="WORKSPACE / NDR QUEUE" title="The queue." description="A scan-first workspace for prioritizing delivery exceptions and keeping each case moving." />
      <Panel className="empty-panel empty-panel--large">
        <EmptyState
          icon={<ListFilter size={20} strokeWidth={1.7} />}
          eyebrow="QUEUE CONTRACT PENDING"
          title="The queue is not connected."
          description="Filters, pagination, masked shipment identifiers and ownership will be implemented against FORGE's documented API shape once the routes and access contracts are accepted. No example cases are being shown."
        />
      </Panel>
    </div>
  );
}
