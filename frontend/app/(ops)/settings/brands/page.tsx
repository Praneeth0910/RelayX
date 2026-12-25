"use client";

import { useEffect, useState } from "react";
import { AlertCircle, RefreshCw, SlidersHorizontal } from "lucide-react";
import { useOperatorSession } from "@/components/ops/operator-session-provider";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { PageHeading } from "@/components/ui/page-heading";
import { Panel } from "@/components/ui/panel";
import { OperatorApiError, type OperatorBrand } from "@/lib/ops/api-client";

interface BrandListState {
  requestKey: string;
  brands: OperatorBrand[];
  error: string | null;
}

function formatError(error: unknown, fallback: string): string {
  if (error instanceof OperatorApiError) return error.message;
  if (error instanceof Error && error.message.trim()) return error.message;
  return fallback;
}

function formatTimestamp(value: string): string {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString();
}

export default function BrandSettingsPage() {
  const { isConnected, client } = useOperatorSession();
  const [reloadNonce, setReloadNonce] = useState(0);
  const [state, setState] = useState<BrandListState>({
    requestKey: "",
    brands: [],
    error: null,
  });

  const requestKey = `brands|${reloadNonce}`;

  useEffect(() => {
    if (!isConnected) return;
    let active = true;
    void client
      .listBrands()
      .then((res) => {
        if (active) {
          setState({ requestKey, brands: res.brands, error: null });
        }
      })
      .catch((error: unknown) => {
        if (active) {
          setState({
            requestKey,
            brands: [],
            error: formatError(error, "Could not load brands from /api/v1/ops/brands."),
          });
        }
      });
    return () => {
      active = false;
    };
  }, [isConnected, client, reloadNonce, requestKey]);

  const loading = isConnected && state.requestKey !== requestKey;
  const error = isConnected && state.requestKey === requestKey ? state.error : null;
  const brands = isConnected && state.requestKey === requestKey && !error ? state.brands : [];

  return (
    <div className="page-stack">
      <PageHeading
        eyebrow="WORKSPACE / CONFIGURATION"
        title="Brand settings."
        description={
          isConnected
            ? "Live read-only brand policies returned by GET /api/v1/ops/brands for your active tenant."
            : "A controlled place for brand voice and operational policy configuration."
        }
      />

      {!isConnected ? (
        <Panel className="empty-panel empty-panel--large">
          <EmptyState
            icon={<SlidersHorizontal size={20} strokeWidth={1.7} />}
            eyebrow="SETTINGS CONTRACT PENDING"
            title="Configuration is not editable yet."
            description="Only fields that the backend can persist and enforce will become controls. Connect an operator session to inspect live read-only brand records."
          />
        </Panel>
      ) : error ? (
        <Panel className="queue-empty" role="alert" data-testid="brands-error">
          <div className="queue-empty__icon"><AlertCircle size={18} aria-hidden="true" /></div>
          <h2>Could not load tenant brands.</h2>
          <p>{error} No synthetic fixtures were substituted.</p>
          <Button size="sm" variant="secondary" onClick={() => setReloadNonce((n) => n + 1)}>
            <RefreshCw size={14} aria-hidden="true" /> Retry
          </Button>
        </Panel>
      ) : loading ? (
        <Panel className="queue-empty" data-testid="brands-loading">
          <h2>Loading tenant brands…</h2>
          <p>Querying GET /api/v1/ops/brands for the active operator session.</p>
        </Panel>
      ) : brands.length === 0 ? (
        <Panel className="empty-panel empty-panel--large">
          <EmptyState
            icon={<SlidersHorizontal size={20} strokeWidth={1.7} />}
            eyebrow="LIVE API"
            title="No brands configured for this tenant."
            description="GET /api/v1/ops/brands returned an empty list. Configuration editing will be enabled once backend write endpoints are available."
          />
        </Panel>
      ) : (
        <>
          <div className="queue-results-heading">
            <div><span className="eyebrow">LIVE TENANT BRANDS</span><h2>Read-only brand profiles</h2></div>
            <span role="status">{brands.length} brand{brands.length === 1 ? "" : "s"}</span>
          </div>
          <div className="queue-case-list">
            {brands.map((brand) => (
              <Panel className="queue-case" key={brand.id}>
                <div className="queue-case__main">
                  <div className="queue-case__identity">
                    <div><span className="eyebrow">BRAND</span><h3>{brand.name}</h3></div>
                    <Badge tone="success">Live</Badge>
                  </div>
                  <div className="queue-case__facts">
                    <div><span>Tone</span><strong>{brand.tone ?? "Default"}</strong></div>
                    <div><span>Languages</span><strong>{brand.supported_languages.length ? brand.supported_languages.join(", ") : "None"}</strong></div>
                    <div><span>Allowed actions</span><strong>{brand.allowed_actions.length ? brand.allowed_actions.join(", ") : "None"}</strong></div>
                    <div><span>Updated</span><strong>{formatTimestamp(brand.updated_at)}</strong></div>
                  </div>
                </div>
                <div className="queue-case__side">
                  <Badge tone="neutral">Read-only</Badge>
                </div>
              </Panel>
            ))}
          </div>
          <p className="muted-note">Brand profiles are loaded live from GET /api/v1/ops/brands. Editing remains disabled until backend write contracts are published.</p>
        </>
      )}
    </div>
  );
}
