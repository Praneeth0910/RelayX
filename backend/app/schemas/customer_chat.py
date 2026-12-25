"""Strict public schemas for the session-scoped customer web-chat API."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.conversation import SupportedLanguage, TextScript
from app.domain.enums import ConversationStatus


class CustomerSessionExchangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    token: str = Field(min_length=32, max_length=256)


class CustomerSessionExchangeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    conversation_id: UUID
    expires_at: datetime
    idle_expires_at: datetime
    absolute_expires_at: datetime
    request_id: str


class CustomerSessionResponse(BaseModel):
    """A repeatable, session-bound CSRF token; GET does not rotate it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    conversation_id: UUID
    expires_at: datetime
    idle_expires_at: datetime
    absolute_expires_at: datetime
    csrf_token: str = Field(min_length=32, max_length=256)
    csrf_expires_at: datetime
    request_id: str


class CustomerMessageSubmitRequest(BaseModel):
    """The customer message body; authority is always derived from the session."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    text: str = Field(min_length=1, max_length=2000)
    language_hint: SupportedLanguage | None = None

    @field_validator("text")
    @classmethod
    def reject_blank_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        return value


class CustomerMessageQueuedResponse(BaseModel):
    """Immutable acceptance projection; QUEUED does not mean displayed/delivered."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    message_id: UUID
    status: Literal["QUEUED"]
    request_id: str


class CustomerRenderAckResponse(BaseModel):
    """Authenticated evidence that an outbound chat bubble actually rendered."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    message_id: UUID
    status: Literal["DISPLAYED"]
    displayed_at: datetime
    request_id: str


class CustomerMessageView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    direction: Literal["INBOUND", "OUTBOUND", "SYSTEM"]
    text: str | None
    language: SupportedLanguage | None
    created_at: datetime
    display_state: (
        Literal[
            "NOT_APPLICABLE",
            "QUEUED",
            "AVAILABLE",
            "DISPLAYED",
            "SUPPRESSED",
            "UNKNOWN_OUTCOME",
            "FAILED",
        ]
        | None
    ) = None
    displayed_at: datetime | None = None

    @model_validator(mode="after")
    def validate_display_timestamp(self) -> CustomerMessageView:
        is_displayed = self.display_state == "DISPLAYED"
        if is_displayed != (self.displayed_at is not None):
            raise ValueError(
                "displayed_at must be non-null if and only if display_state is DISPLAYED"
            )
        return self


class CustomerPendingPrompt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["REATTEMPT_SLOT"]
    text: str
    allowed_values: list[Literal["morning", "afternoon", "evening"]]


class CustomerPendingProposal(BaseModel):
    """Opaque, session-scoped projection of one currently confirmable proposal."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal_id: UUID
    status: Literal["PENDING"]
    expires_at: datetime

    @field_validator("expires_at")
    @classmethod
    def require_aware_expiry(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("proposal expiry must be timezone-aware")
        return value


class CustomerConversationView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    status: ConversationStatus
    language: SupportedLanguage | None
    script: TextScript | None
    started_at: datetime
    last_message_at: datetime | None
    opted_out: bool
    pending_prompt: CustomerPendingPrompt | None
    pending_proposal: CustomerPendingProposal | None = None


class CustomerConversationResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    conversation: CustomerConversationView
    messages: list[CustomerMessageView]
    request_id: str


class CustomerChatErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str
    message: str
    retryable: bool = False
    request_id: str
    field_errors: list[dict[str, str]] = Field(default_factory=list)


class CustomerChatErrorResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    error: CustomerChatErrorDetail


class CustomerProposalConfirmationResponse(BaseModel):
    """Persisted explicit confirmation; this is not a carrier execution receipt."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    proposal_id: UUID
    status: Literal["CONFIRMED"]
    confirmed_at: datetime
    replayed: bool
    request_id: str
