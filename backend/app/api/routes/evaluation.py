"""Synthetic-only evaluation hooks for the conversation decision engine.

These routes are deliberately absent from the application unless the explicit
ENABLE_EVAL_ENDPOINTS setting is true. They hold bounded, short-lived in-memory
contexts only. They never persist messages, create Actions, dispatch TMS writes,
or send customer messages.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from threading import RLock
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.domain.conversation import (
    ConversationExtraction,
    NdrReasonCode,
    SupportedLanguage,
)
from app.domain.enums import ActionType, ConversationStatus
from app.services.conversations.engine import DecisionKind, ConversationContext
from app.services.conversations.turn_processor import process_customer_turn

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


@dataclass(frozen=True, slots=True)
class _EvaluationSession:
    context: ConversationContext
    language_hint: str
    created_at: datetime


class EvaluationStoreFullError(RuntimeError):
    """Raised when the bounded evaluation-only in-memory store is full."""


class EvaluationSessionStore:
    """Small process-local store for synthetic evaluation contexts, never real chats."""

    _ttl = timedelta(minutes=30)
    _max_sessions = 256

    def __init__(self) -> None:
        self._sessions: dict[UUID, _EvaluationSession] = {}
        self._lock = RLock()

    def _purge_expired(self, now: datetime) -> None:
        expired = [
            session_id
            for session_id, item in self._sessions.items()
            if now - item.created_at >= self._ttl
        ]
        for session_id in expired:
            self._sessions.pop(session_id, None)

    def create(self, context: ConversationContext, language_hint: str) -> UUID:
        now = datetime.now(UTC)
        with self._lock:
            self._purge_expired(now)
            if len(self._sessions) >= self._max_sessions:
                raise EvaluationStoreFullError
            session_id = uuid4()
            # Never retain a customer turn or any address-bearing text.
            self._sessions[session_id] = _EvaluationSession(
                context=replace(context, customer_message=""),
                language_hint=language_hint,
                created_at=now,
            )
            return session_id

    def get(self, session_id: UUID) -> _EvaluationSession | None:
        now = datetime.now(UTC)
        with self._lock:
            self._purge_expired(now)
            return self._sessions.get(session_id)

    def update(self, session_id: UUID, item: _EvaluationSession) -> None:
        now = datetime.now(UTC)
        with self._lock:
            self._purge_expired(now)
            if session_id not in self._sessions:
                raise KeyError(session_id)
            self._sessions[session_id] = item


class EvaluationConversationStart(BaseModel):
    """Synthetic fixture context; fields here never authorize a live operation."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    case_id: str | None = Field(default=None, min_length=1, max_length=80)
    reason_code: NdrReasonCode
    language_hint: SupportedLanguage = SupportedLanguage.ENGLISH
    initial_status: ConversationStatus = ConversationStatus.CONTACT_PENDING
    allowed_actions: list[ActionType] = Field(default_factory=list, max_length=5)
    minimum_confidence: float | None = Field(default=0.7, ge=0.0, le=1.0)
    reminder_count: int = Field(default=0, ge=0, le=1)
    customer_opted_out: bool = False
    shipment_opted_out: bool = False
    human_owner_active: bool = False
    customer_has_replied: bool = True


class EvaluationMessageRequest(BaseModel):
    """A synthetic turn plus an optional validated fixture extraction."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    customer_message: str | None = Field(default=None, max_length=4000)
    customer_has_replied: bool = True
    language_hint: SupportedLanguage | None = None
    fixture_extraction: ConversationExtraction | None = None
    fixture_confirmation_recorded: bool = False
    now: datetime | None = None

    @model_validator(mode="after")
    def validate_turn_shape(self) -> "EvaluationMessageRequest":
        message = (self.customer_message or "").strip()
        if self.customer_has_replied and not message:
            raise ValueError("customer_message is required when customer_has_replied is true")
        if not self.customer_has_replied and message:
            raise ValueError("a no-reply evaluation turn cannot include customer_message")
        if self.now is not None and (self.now.tzinfo is None or self.now.utcoffset() is None):
            raise ValueError("now must be timezone-aware")
        return self


class EvaluationConversationCreated(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_id: UUID
    conversation_status: ConversationStatus
    evaluation_only: bool = True
    request_id: str


class EvaluationDecisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evaluation_id: UUID
    decision_kind: DecisionKind
    reply_text: str
    conversation_status: ConversationStatus
    proposed_action: ActionType | None
    action_ready: bool
    suppress_outbound: bool
    missing_fields: list[str]
    validation_code: str | None
    decision_reason: str
    redaction_replacements: int
    fixture_extraction_used: bool
    evaluation_only: bool = True
    side_effects: dict[str, bool] = Field(
        default_factory=lambda: {
            "database_write": False,
            "action_dispatch": False,
            "tms_request": False,
            "customer_message": False,
        }
    )
    request_id: str


class _FixtureInterpreter:
    """Returns only an explicit synthetic fixture; never calls a model provider."""

    def __init__(self, extraction: ConversationExtraction | None) -> None:
        self._extraction = extraction

    def interpret(
        self,
        *,
        customer_text: str,
        reason_code: NdrReasonCode,
        language_hint: SupportedLanguage | None,
    ) -> ConversationExtraction | None:
        del customer_text, reason_code, language_hint
        return self._extraction


def _store(request: Request) -> EvaluationSessionStore:
    store = getattr(request.app.state, "evaluation_sessions", None)
    if not isinstance(store, EvaluationSessionStore):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation hooks are not enabled.",
        )
    return store


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


@router.post("/conversations", response_model=EvaluationConversationCreated)
def start_evaluation_conversation(
    payload: EvaluationConversationStart,
    request: Request,
) -> EvaluationConversationCreated:
    """Start a synthetic decision-engine context; no operational records are created."""

    context = ConversationContext(
        reason_code=payload.reason_code.value,
        status=payload.initial_status,
        reminder_count=payload.reminder_count,
        customer_opted_out=payload.customer_opted_out,
        shipment_opted_out=payload.shipment_opted_out,
        human_owner_active=payload.human_owner_active,
        customer_has_replied=payload.customer_has_replied,
        minimum_confidence=payload.minimum_confidence,
        allowed_actions=frozenset(payload.allowed_actions),
    )
    try:
        evaluation_id = _store(request).create(context, payload.language_hint.value)
    except EvaluationStoreFullError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The bounded evaluation store is full; retry after existing sessions expire.",
        ) from None
    return EvaluationConversationCreated(
        evaluation_id=evaluation_id,
        conversation_status=payload.initial_status,
        request_id=_request_id(request),
    )


@router.post(
    "/conversations/{evaluation_id}/messages",
    response_model=EvaluationDecisionResponse,
)
def evaluate_customer_message(
    evaluation_id: UUID,
    payload: EvaluationMessageRequest,
    request: Request,
) -> EvaluationDecisionResponse:
    """Run one isolated synthetic turn through the accepted conversation processor."""

    store = _store(request)
    saved = store.get(evaluation_id)
    if saved is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation conversation was not found or has expired.",
        )

    customer_text = payload.customer_message or ""
    language_hint = payload.language_hint or SupportedLanguage(saved.language_hint)
    now = payload.now or datetime.now(UTC)
    context = replace(
        saved.context,
        customer_message=customer_text,
        customer_has_replied=payload.customer_has_replied,
        explicit_confirmation_recorded=(
            saved.context.explicit_confirmation_recorded or payload.fixture_confirmation_recorded
        ),
    )
    result = process_customer_turn(
        context,
        customer_text,
        interpreter=_FixtureInterpreter(payload.fixture_extraction),
        language_hint=language_hint.value,
        now=now,
    )

    decision = result.decision
    next_status = decision.next_status or result.state_transition_to or saved.context.status
    next_context = replace(
        saved.context,
        status=next_status,
        reminder_count=(
            1 if decision.kind is DecisionKind.SEND_SINGLE_REMINDER else saved.context.reminder_count
        ),
        customer_opted_out=(
            saved.context.customer_opted_out or decision.suppress_outbound
        ),
        customer_has_replied=payload.customer_has_replied,
        explicit_confirmation_recorded=context.explicit_confirmation_recorded,
        customer_message="",
    )
    store.update(
        evaluation_id,
        replace(saved, context=next_context, language_hint=language_hint.value),
    )

    return EvaluationDecisionResponse(
        evaluation_id=evaluation_id,
        decision_kind=decision.kind,
        reply_text=result.reply_text,
        conversation_status=next_status,
        proposed_action=decision.proposed_action,
        action_ready=decision.action_ready,
        suppress_outbound=decision.suppress_outbound,
        missing_fields=list(decision.missing_fields),
        validation_code=decision.validation_code.value if decision.validation_code else None,
        decision_reason=decision.reason,
        redaction_replacements=result.redaction_replacements,
        fixture_extraction_used=payload.fixture_extraction is not None,
        request_id=_request_id(request),
    )
