/** Exact source vocabulary returned by GET /api/v1/ops/conversations/{id}/timeline. */
export type OperatorTimelineSource = "TMS" | "RELAYX" | "AUDIT";

export type OperatorTimelineProgressStatus =
  | "CONTACTED"
  | "RECOVERY_SECURED"
  | "RESOLVED"
  | "RESCUED"
  | "NOT_YET_KNOWN";

export type OperatorTimelineProgressLabel =
  | "Contacted"
  | "Recovery secured"
  | "Resolved"
  | "Rescued"
  | "Not yet known";

/** Timeline DTO shared by the source-backed API adapter and labelled preview fixtures. */
export interface OperatorTimelineEvent {
  id: string;
  source: OperatorTimelineSource;
  source_entity_id?: string;
  source_rank?: number;
  event_type: string;
  title: string;
  action_id: string | null;
  occurred_at: string;
  observed_at: string;
  details: Record<string, string | number>;
}

export interface OperatorConversationTimelineResponse {
  conversation_id: string;
  progress_status: OperatorTimelineProgressStatus;
  progress_label: OperatorTimelineProgressLabel;
  items: OperatorTimelineEvent[];
  limit: number;
  next_cursor: string | null;
  has_more: boolean;
  request_id: string;
}
