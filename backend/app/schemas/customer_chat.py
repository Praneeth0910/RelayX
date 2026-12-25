"""Strict public schemas for the session-scoped customer web-chat API.

These are the production contract types. The legacy CustomerChatStore schemas
remain isolated in the test-only fixture router.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.conversation import SupportedLanguage


class CustomerSessionExchangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, frozen=True)

    token: str = Field(min_length=32, max_length=256)


class CustomerSessionExchangeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    conversation_id: UUID
    expires_at: datetime
    request_id: str


class CustomerSessionResponse(BaseModel):
    """Session-bound CSRF token is returned only to the authenticated browser."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    conversation_id: UUID
    expires_at: datetime
    csrf_token: str = Field(min_length=32, max_length=256)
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
        # Preserve the exact user text; canonical hashing belongs to the
        # persistence layer and must not silently change message meaning.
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
    processing_state: Literal[
        "QUEUED",
        "CLAIMED",
        "DISPLAYED",
        "SUPPRESSED",
        "UNKNOWN_OUTCOME",
        "FAILED",
    ] | None = None


class CustomerConversationView(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    status: str
    language: SupportedLanguage | None
    started_at: datetime
    last_message_at: datetime | None
    opted_out: bool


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
