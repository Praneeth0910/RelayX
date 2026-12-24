import { Activity, ArrowUpRight, Database, ShieldCheck } from "lucide-react";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";
import { Badge } from "@/components/ui/badge";

export default function DashboardPage() {
  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="WORKSPACE / OVERVIEW"
        title="Operations, in context."
        description="A focused view of the delivery-recovery workflow. Live operational data will appear when the approved service contracts are implemented and connected."
      />
      <Panel className="workspace-intro">
        <div className="workspace-intro__copy">
          <span className="eyebrow">WORKSPACE INITIALIZATION</span>
          <h2>The workbench is ready.</h2>
          <p>RelayX is prepared to bring the customer conversation, shipment context, and operator decisions into one place. This preview is intentionally not connected to live services.</p>
          <div className="workspace-intro__foot">
            <Badge tone="warning">Preview environment</Badge>
            <span className="muted-inline">No customer or shipment records are loaded.</span>
          </div>
        </div>
        <div className="workspace-intro__mark" aria-hidden="true">
          <div className="orbit orbit--outer" />
          <div className="orbit orbit--inner" />
          <div className="orbit__core"><Activity size={22} strokeWidth={1.8} /></div>
          <span className="orbit__point orbit__point--one" />
          <span className="orbit__point orbit__point--two" />
          <span className="orbit__point orbit__point--three" />
        </div>
      </Panel>
      <div className="section-heading">
        <div><span className="eyebrow">FOUNDATION STATUS</span><h2>Integration status</h2></div>
        <span className="section-heading__note">No live requests have been made</span>
      </div>
      <div className="foundation-grid">
        <Panel className="foundation-card">
          <div className="foundation-card__top"><span className="foundation-card__icon"><Database size={17} /></span><Badge tone="warning">Pending</Badge></div>
          <h3>Operations API</h3>
          <p>The API v1 shape is documented; route implementation and persistence guarantees remain pending.</p>
          <span className="foundation-card__meta">FORGE dependency</span>
        </Panel>
        <Panel className="foundation-card">
          <div className="foundation-card__top"><span className="foundation-card__icon"><ShieldCheck size={17} /></span><Badge tone="warning">Pending</Badge></div>
          <h3>Identity &amp; session</h3>
          <p>Operator principal verification is under platform review; browser session integration remains unimplemented.</p>
          <span className="foundation-card__meta">SENTINEL dependency</span>
        </Panel>
        <Panel className="foundation-card foundation-card--quiet">
          <div className="foundation-card__top"><span className="foundation-card__icon"><ArrowUpRight size={17} /></span><Badge tone="neutral">Not started</Badge></div>
          <h3>Live operations</h3>
          <p>Metrics and case activity will only be shown when backed by authoritative responses.</p>
          <span className="foundation-card__meta">No synthetic metrics</span>
        </Panel>
      </div>
      <Panel className="empty-panel">
        <EmptyState
          icon={<Activity size={20} strokeWidth={1.7} />}
          eyebrow="NO OPERATIONAL FEED"
          title="Nothing to reconcile yet."
          description="This is a real empty state, not sample activity. Once the queue and dashboard contracts are implemented, RelayX will show the work that needs attention here."
        />
      </Panel>
    </div>
  );
}
