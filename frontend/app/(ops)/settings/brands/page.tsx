import { SlidersHorizontal } from "lucide-react";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";

export default function BrandSettingsPage() {
  return (
    <div className="page-stack">
      <PageHeading eyebrow="WORKSPACE / CONFIGURATION" title="Brand settings." description="A controlled place for brand voice and operational policy configuration." />
      <Panel className="empty-panel empty-panel--large">
        <EmptyState
          icon={<SlidersHorizontal size={20} strokeWidth={1.7} />}
          eyebrow="SETTINGS CONTRACT PENDING"
          title="Configuration is not editable yet."
          description="Only fields that the backend can persist and enforce will become controls. This foundation does not expose local-only settings or imply that any policy has been saved."
        />
      </Panel>
    </div>
  );
}
