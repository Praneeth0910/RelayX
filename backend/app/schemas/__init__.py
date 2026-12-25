"""External response schemas for the RelayX API."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.services.conversations.human_ownership import HumanReleaseReason, HumanTakeoverReason


class HealthResponse(BaseModel):
    status: str
    service: str
    version: str


class ReadinessResponse(BaseModel):
    status: str
    database: str


class TenantSelfResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    created_at: datetime


class OperatorBrandRead(BaseModel):
    """Allowlisted operator-facing brand fields; never expose arbitrary config."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    tone: str | None
    supported_languages: list[str]
    allowed_actions: list[str]
    updated_at: datetime


class OperatorBrandListResponse(BaseModel):
    brands: list[OperatorBrandRead]
    request_id: str


class OperatorBrandResponse(BaseModel):
    brand: OperatorBrandRead
    request_id: str


class OperatorHumanOwnerRef(BaseModel):
    """Opaque self-reference; never expose an identity-provider subject."""

    model_config = ConfigDict(extra="forbid")

    operator_ref: str


class OperatorOwnershipConversationRead(BaseModel):
    """Safe conversation ownership state without an operator subject."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    status: ConversationStatus
    human_owner: OperatorHumanOwnerRef | None
    updated_at: datetime


class OperatorOwnershipInterventionRead(BaseModel):
    """Bounded details for the durable human intervention."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    status: Literal["ACTIVE", "RELEASED"]
    reason_code: HumanTakeoverReason | HumanReleaseReason
    released_at: datetime | None = None


class OperatorConversationOwnershipResponse(BaseModel):
    """Authoritative result of a takeover or explicit release."""

    model_config = ConfigDict(extra="forbid")

    conversation: OperatorOwnershipConversationRead
    intervention: OperatorOwnershipInterventionRead
    request_id: str


class OperatorOwnershipErrorDetail(BaseModel):
    """Sanitized, stable error details for operator mutation endpoints."""

    model_config = ConfigDict(extra="forbid")

    code: str
    message: str
    retryable: bool = False
    request_id: str
    field_errors: list[dict[str, str]] = Field(default_factory=list)


class OperatorOwnershipErrorResponse(BaseModel):
    """Common sanitized error envelope for operator mutation endpoints."""

    model_config = ConfigDict(extra="forbid")

    error: OperatorOwnershipErrorDetail


class OperatorTakeoverRequest(BaseModel):
    """Strict takeover body with the domain's closed reason vocabulary."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    reason: HumanTakeoverReason


class OperatorReleaseRequest(BaseModel):
    """Strict release body with the domain's closed reason vocabulary."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    reason: HumanReleaseReason


class OperatorConversationDetailMessageRead(BaseModel):
    """One redacted transcript item; no provider IDs or ciphertext are exposed."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    direction: Literal["INBOUND", "OUTBOUND", "SYSTEM"]
    channel: Literal["WHATSAPP", "SMS", "WEB", "WEB_CHAT", "SYSTEM", "UNAVAILABLE"]
    text: str | None
    redaction_state: Literal[
        "PII_SCRUBBED",
        "SCRUB_NOT_CONFIRMED",
        "BODY_UNAVAILABLE",
    ]
    text_truncated: bool
    language: Literal["en", "hi", "hinglish", "ta"] | None
    processing_state: Literal["UNAVAILABLE"]
    created_at: datetime


class OperatorConversationDetailMessagePage(BaseModel):
    """Bounded keyset page of the newest transcript messages."""

    model_config = ConfigDict(extra="forbid")

    items: list[OperatorConversationDetailMessageRead]
    limit: int
    next_cursor: str | None
    has_more: bool


class OperatorConversationDetailConversationRead(BaseModel):
    """Allowlisted conversation state; updated_at is informational only."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    status: ConversationStatus
    language: Literal["en", "hi", "hinglish", "ta"] | None
    script: Literal["LATIN", "DEVANAGARI", "TAMIL", "MIXED", "UNKNOWN"] | None
    started_at: datetime
    last_message_at: datetime | None
    closed_at: datetime | None
    reminder_count: int
    updated_at: datetime
    human_owner: OperatorHumanOwnerRef | None
    intervention_status: Literal["ACTIVE", "RELEASED"] | None


class OperatorConversationDetailShipmentRead(BaseModel):
    """Safe shipment snapshot; no AWB decryption/display resolver is available."""

    model_config = ConfigDict(extra="forbid")

    masked_awb: str | None
    awb_display_state: Literal["UNAVAILABLE"]
    tms_status: str | None
    tms_status_state: Literal["LAST_RECORDED_SNAPSHOT", "UNAVAILABLE"]
    tms_status_as_of: datetime | None
    payment_mode: Literal["COD", "PREPAID", "PREPAID_PENDING"] | None


class OperatorConversationDetailNdrRead(BaseModel):
    """Allowlisted normalized NDR event fields."""

    model_config = ConfigDict(extra="forbid")

    reason_code: str
    attempt_no: int | None
    attempted_at: datetime | None
    occurred_at: datetime
    courier_remark_redacted: str | None


class OperatorConversationDetailOutcomeRead(BaseModel):
    """A minimal allowlisted outcome; arbitrary JSON/model output is excluded."""

    model_config = ConfigDict(extra="forbid")

    action_type: ActionType
    validation_status: str
    confidence: float | None
    fields: dict[str, str]


class OperatorConversationDetailActionRead(BaseModel):
    """Safe Action lifecycle summary, distinct from Conversation status."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    type: ActionType
    status: ActionStatus
    accepted_at: datetime | None
    reason_code: str | None


class OperatorConversationDetailResponse(BaseModel):
    """Tenant-scoped operator detail projection with a separately paginated transcript."""

    model_config = ConfigDict(extra="forbid")

    conversation: OperatorConversationDetailConversationRead
    shipment: OperatorConversationDetailShipmentRead
    ndr: OperatorConversationDetailNdrRead
    messages: OperatorConversationDetailMessagePage
    latest_outcome: OperatorConversationDetailOutcomeRead | None
    actions: list[OperatorConversationDetailActionRead]
    actions_truncated: bool
    request_id: str


class OperatorTimelineEventRead(BaseModel):
    """Stable timeline event projection with allowlisted redacted details."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    source: Literal["TMS", "RELAYX", "AUDIT"]
    event_type: str
    title: str
    action_id: UUID | None
    occurred_at: datetime
    observed_at: datetime
    details: dict[str, str | int]


class OperatorConversationTimelineResponse(BaseModel):
    """Conversation timeline with a conservative, evidence-backed progress label."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID
    progress_status: Literal[
        "CONTACTED",
        "RECOVERY_SECURED",
        "RESOLVED",
        "RESCUED",
        "NOT_YET_KNOWN",
    ]
    progress_label: Literal[
        "Contacted",
        "Recovery secured",
        "Resolved",
        "Rescued",
        "Not yet known",
    ]
    items: list[OperatorTimelineEventRead]
    limit: int
    next_cursor: str | None
    has_more: bool
    request_id: str


class OperatorConversationListItemRead(BaseModel):
    """Allowlisted, tenant-scoped conversation summary for the operator queue."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    status: ConversationStatus
    language: Literal["en", "hi", "hinglish", "ta"] | None
    script: Literal["LATIN", "DEVANAGARI", "TAMIL", "MIXED", "UNKNOWN"] | None
    ndr_reason_code: str
    tms_status: str | None
    payment_mode: Literal["COD", "PREPAID", "PREPAID_PENDING"] | None
    human_owner: OperatorHumanOwnerRef | None
    started_at: datetime
    last_message_at: datetime | None
    updated_at: datetime


class OperatorConversationListResponse(BaseModel):
    """Paginated tenant-scoped queue projection."""

    model_config = ConfigDict(extra="forbid")

    items: list[OperatorConversationListItemRead]
    limit: int
    next_cursor: str | None
    has_more: bool
    request_id: str


class OperatorMetricsResponse(BaseModel):
    """Real tenant-scoped counts; nullable fields remain null when unavailable."""

    model_config = ConfigDict(extra="forbid")

    total_conversations: int
    contacted: int
    resolved: int
    rescued: int
    median_time_to_resolve_seconds: float | None
    cost_per_rescued_inr: float | None
    request_id: str
