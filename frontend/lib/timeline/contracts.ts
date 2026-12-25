export type OperatorTimelineSource =
  | "TMS"
  | "CUSTOMER_COMMUNICATION"
  | "ACTION"
  | "HUMAN_INTERVENTION"
  | "RELAYX_AUDIT";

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

/**
 * Mock view model aligned to ORCHER's frozen source vocabulary. The production
 * DTO's exact cursor and additional ordering fields will be consumed only after
 * FORGE publishes the accepted OpenAPI contract.
 */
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
