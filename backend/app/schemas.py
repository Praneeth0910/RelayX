"""External response schemas for the RelayX API."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.domain.enums import ConversationStatus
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
