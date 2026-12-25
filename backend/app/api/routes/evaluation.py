"""Gated evaluation API for the approved RelayX pilot-pack contract.

The routes are disabled unless ENABLE_EVAL_ENDPOINTS is true. The supplied TMS
credential is used only by the request-scoped NDR reader during start, then that
client is closed; the credential is never retained in an evaluation session or
passed to the interpreter, Action adapter, logs, database, or response. Tenant/
brand lookup and durable action dispatch are trusted application adapters;
missing adapters fail closed.
"""

from __future__ import annotations

import hashlib
import re
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from collections.abc import Iterator
from threading import RLock
from typing import Protocol
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.core.config import Settings
from app.domain.conversation import (
    ConversationExtraction,
    NdrReasonCode,
    SupportedLanguage,
)
from app.domain.enums import ActionType, ConversationStatus
from app.integrations.tms.client import TmsClient
from app.integrations.tms.errors import TmsRequestError, TmsTransportError
from app.integrations.tms.pagination import iter_ndr_records
from app.integrations.tms.schemas import TmsNdrRecord
from app.integrations.tms.write_client import ReattemptWriteRequest, TmsWriteAcknowledgement
from app.services.conversations.engine import ConversationContext, DecisionKind, ReplyTemplate
from app.services.conversations.policy import detect_opt_out
from app.services.conversations.templates import render_reply
from app.services.conversations.turn_processor import process_customer_turn


router = APIRouter(prefix="/api/eval", tags=["evaluation"])

_EVALUATION_TTL = timedelta(minutes=30)
_MAX_EVALUATION_SESSIONS = 128
_AWB_PATTERN = re.compile(r"^[A-Za-z0-9._/-]{1,64}$")
_CONFIRMATIONS = frozenset(
    {
        "yes",
        "yes please",
        "yes, please",
        "yeah",
        "yep",
        "confirm",
        "confirmed",
        "please do",
        "go ahead",
        "proceed",
        "okay",
        "ok",
        "haan",
        "han",
        "ha",
        "haa",
        "haan ji",
        "theek hai",
        "thik hai",
        "kar do",
        "हाँ",
        "हां",
        "जी",
        "हाँ, कृपया",
        "ஆம்",
        "ஆமாம்",
        "சரி",
        "செய்யுங்கள்",
    }
)


class EvaluationStartRequest(BaseModel):
    """The exact problem-statement start contract."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    awb: str = Field(min_length=1, max_length=64)
    tms_api_key: SecretStr

    @field_validator("awb")
    @classmethod
    def validate_awb(cls, value: str) -> str:
        normalized = value.strip()
        if not _AWB_PATTERN.fullmatch(normalized):
            raise ValueError("awb format is invalid")
        return normalized

    @field_validator("tms_api_key")
    @classmethod
    def validate_api_key(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("tms_api_key must not be empty")
        return value


class EvaluationMessageRequest(BaseModel):
    """The exact problem-statement turn contract."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text")
    @classmethod
    def validate_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("text must not be blank")
        return normalized


class EvaluationMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str


class EvaluationStartResponse(BaseModel):
    """Start response intentionally contains only the two specified fields."""

    model_config = ConfigDict(extra="forbid")

    conversation_id: UUID
    messages: list[EvaluationMessage]


class EvaluationTurnResponse(BaseModel):
    """Turn response intentionally contains only the messages collection."""

    model_config = ConfigDict(extra="forbid")

    messages: list[EvaluationMessage]


@dataclass(frozen=True, slots=True)
class EvaluationTrustedContext:
    """Identity and policy data resolved by trusted server-side adapters.

    None of these fields may be accepted from the evaluation request body.
    The resolver must bind the TMS credential/AWB to one tenant and brand and
    create or retrieve the canonical conversation under the existing RLS scope.
    """

    tenant_id: UUID
    shipment_id: UUID
    conversation_id: UUID
    allowed_action_types: frozenset[ActionType]
    tenant_writes_enabled: bool
    customer_opted_out: bool = False
    shipment_opted_out: bool = False
    human_owner_active: bool = False
    minimum_confidence: float = 0.7
    language_hint: SupportedLanguage = SupportedLanguage.ENGLISH


class EvaluationInterpreter(Protocol):
    """Provider-neutral structured interpreter used by process_customer_turn."""

    def interpret(
        self,
        *,
        customer_text: str,
        reason_code: NdrReasonCode,
        language_hint: SupportedLanguage | None,
    ) -> ConversationExtraction | None:
        ...


class EvaluationActionDispatcher(Protocol):
    """Trusted adapter over the accepted durable Action/Outbox dispatcher.

    Implementations must persist proposal/confirmation state and the Action +
    Outbox intent before the worker's one-shot TMS write. This route never
    calls TmsWriteClient directly.
    """

    def record_reattempt_proposal(
        self,
        *,
        trusted_context: EvaluationTrustedContext,
    ) -> None:
        ...

    def dispatch_reattempt(
        self,
        *,
        trusted_context: EvaluationTrustedContext,
        awb: str,
        write_request: ReattemptWriteRequest,
        idempotency_key: str,
    ) -> TmsWriteAcknowledgement:
        ...


@dataclass(slots=True)
class _EvaluationSession:
    context: ConversationContext
    trusted_context: EvaluationTrustedContext
    awb: str
    language_hint: SupportedLanguage
    created_at: datetime
    pending_reattempt: ReattemptWriteRequest | None = None
    pending_extraction: ConversationExtraction | None = None
    opted_out: bool = False
    action_completed: bool = False
    last_input_hash: str | None = None
    last_response: EvaluationTurnResponse | None = None

    def __repr__(self) -> str:
        return (
            "_EvaluationSession("
            f"conversation_id={self.trusted_context.conversation_id!r}, "
            f"created_at={self.created_at!r}, opted_out={self.opted_out!r}, "
            f"action_completed={self.action_completed!r})"
        )


class EvaluationStoreFullError(RuntimeError):
    """Raised when the bounded in-memory evaluation store is full."""


class EvaluationSessionStore:
    """Short-lived process-local test/evaluation state; never a production store."""

    def __init__(self) -> None:
        self._sessions: dict[UUID, _EvaluationSession] = {}
        self._lock = RLock()

    def _purge_expired(self, now: datetime) -> None:
        expired = [
            key for key, item in self._sessions.items() if now - item.created_at >= _EVALUATION_TTL
        ]
        for key in expired:
            self._sessions.pop(key, None)

    def create(self, session: _EvaluationSession) -> None:
        now = datetime.now(UTC)
        session_key = session.trusted_context.conversation_id
        with self._lock:
            self._purge_expired(now)
            if len(self._sessions) >= _MAX_EVALUATION_SESSIONS:
                raise EvaluationStoreFullError
            if session_key in self._sessions:
                raise ValueError("evaluation conversation already exists")
            self._sessions[session_key] = session

    @contextmanager
    def locked(self, conversation_id: UUID) -> Iterator[_EvaluationSession]:
        """Serialize concurrent turns so duplicate confirmations cannot double-dispatch."""

        with self._lock:
            self._purge_expired(datetime.now(UTC))
            session = self._sessions.get(conversation_id)
            if session is None:
                raise KeyError(conversation_id)
            yield session

    def get(self, conversation_id: UUID) -> _EvaluationSession | None:
        with self._lock:
            self._purge_expired(datetime.now(UTC))
            return self._sessions.get(conversation_id)


class _UnavailableInterpreter:
    """Fail closed when no privacy-approved structured interpreter is configured."""

    def interpret(
        self,
        *,
        customer_text: str,
        reason_code: NdrReasonCode,
        language_hint: SupportedLanguage | None,
    ) -> ConversationExtraction | None:
        del customer_text, reason_code, language_hint
        return None


class _StoredExtractionInterpreter:
    """Use the already validated proposal when the customer confirms it."""

    def __init__(self, extraction: ConversationExtraction) -> None:
        self._extraction = extraction

    def interpret(
        self,
        *,
        customer_text: str,
        reason_code: NdrReasonCode,
        language_hint: SupportedLanguage | None,
    ) -> ConversationExtraction:
        del customer_text, reason_code, language_hint
        return self._extraction


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def _session_store(request: Request) -> EvaluationSessionStore:
    store = getattr(request.app.state, "evaluation_sessions", None)
    if not isinstance(store, EvaluationSessionStore):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation hooks are not enabled.",
        )
    return store


def _tms_reader(request: Request, api_key: SecretStr):
    settings: Settings = request.app.state.settings
    factory = getattr(request.app.state, "evaluation_tms_client_factory", None)
    if factory is not None:
        return factory(base_url=settings.tms_base_url, api_key=api_key)
    return TmsClient(base_url=settings.tms_base_url, api_key=api_key)


def _find_open_ndr(reader, awb: str) -> TmsNdrRecord:
    matches = [
        item
        for item in iter_ndr_records(
            reader.get_ndr_page,
            status="open",
            per_page=500,
            max_pages=20,
        )
        if item.awb == awb
    ]
    if not matches:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No matching open NDR was found.",
        )
    if len(matches) != 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="More than one open NDR matched this AWB; operator review is required.",
        )
    return matches[0]


def _trusted_context(request: Request, awb: str, record: TmsNdrRecord) -> EvaluationTrustedContext:
    resolver = getattr(request.app.state, "evaluation_context_resolver", None)
    if resolver is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trusted tenant and brand context is not configured.",
        )
    try:
        candidate_id = uuid4()
        result = resolver(
            awb=awb,
            ndr_record=record,
            conversation_id=candidate_id,
        )
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trusted evaluation context could not be resolved.",
        ) from None
    if (
        not isinstance(result, EvaluationTrustedContext)
        or result.conversation_id != candidate_id
        or result.tenant_id.int == 0
        or result.shipment_id.int == 0
        or not isinstance(result.allowed_action_types, frozenset)
        or not 0.0 <= result.minimum_confidence <= 1.0
    ):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Trusted evaluation context is invalid.",
        )
    return result


def _initial_prompt(reason_code: NdrReasonCode, language: SupportedLanguage) -> str:
    template = (
        ReplyTemplate.ASK_REATTEMPT_DATE
        if reason_code is NdrReasonCode.FUTURE_DELIVERY_REQUESTED
        else ReplyTemplate.ASK_AVAILABILITY
    )
    return render_reply(template, language)


def _is_explicit_confirmation(value: str) -> bool:
    normalized = " ".join(value.casefold().split()).strip(" .,!؟?。")
    return normalized in _CONFIRMATIONS


def _safe_text_response(value: str) -> EvaluationTurnResponse:
    return EvaluationTurnResponse(messages=[EvaluationMessage(text=value)]) if value else (
        EvaluationTurnResponse(messages=[])
    )


def _build_action_dispatcher(request: Request) -> EvaluationActionDispatcher:
    dispatcher = getattr(request.app.state, "evaluation_action_dispatcher", None)
    if dispatcher is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Durable evaluation Action/Outbox dispatch is not configured.",
        )
    return dispatcher


@router.post("/conversations", response_model=EvaluationStartResponse)
def start_evaluation_conversation(
    payload: EvaluationStartRequest,
    request: Request,
) -> EvaluationStartResponse:
    """Load one open NDR using the ephemeral key and create a bounded evaluation context."""

    reader = None
    try:
        reader = _tms_reader(request, payload.tms_api_key)
        record = _find_open_ndr(reader, payload.awb)
    except HTTPException:
        raise
    except (TmsRequestError, TmsTransportError):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The TMS NDR lookup could not be completed.",
        ) from None
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The TMS NDR lookup could not be completed.",
        ) from None
    finally:
        close = getattr(reader, "close", None)
        if callable(close):
            close()

    try:
        reason_code = NdrReasonCode(record.reason_code)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The NDR reason code is not supported by the evaluation workflow.",
        ) from None

    trusted = _trusted_context(request, payload.awb, record)
    opted_out = trusted.customer_opted_out or trusted.shipment_opted_out
    context = ConversationContext(
        reason_code=reason_code.value,
        status=ConversationStatus.CONTACT_PENDING,
        customer_opted_out=trusted.customer_opted_out,
        shipment_opted_out=trusted.shipment_opted_out,
        human_owner_active=trusted.human_owner_active,
        customer_has_replied=True,
        minimum_confidence=trusted.minimum_confidence,
        allowed_actions=trusted.allowed_action_types,
    )
    item = _EvaluationSession(
        context=context,
        trusted_context=trusted,
        awb=payload.awb,
        language_hint=trusted.language_hint,
        created_at=datetime.now(UTC),
        opted_out=opted_out,
    )
    try:
        _session_store(request).create(item)
    except EvaluationStoreFullError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The bounded evaluation store is full; retry after existing sessions expire.",
        ) from None
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The evaluation conversation already exists.",
        ) from None

    return EvaluationStartResponse(
        conversation_id=trusted.conversation_id,
        messages=[EvaluationMessage(text=_initial_prompt(reason_code, trusted.language_hint))],
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=EvaluationTurnResponse,
)
def evaluate_customer_message(
    conversation_id: UUID,
    payload: EvaluationMessageRequest,
    request: Request,
) -> EvaluationTurnResponse:
    """Run the decision engine and delegate confirmed writes to the Action/Outbox adapter."""

    store = _session_store(request)
    input_hash = hashlib.sha256(payload.text.encode("utf-8")).hexdigest()
    try:
        with store.locked(conversation_id) as saved:
            if saved.last_input_hash == input_hash and saved.last_response is not None:
                return saved.last_response

            if saved.opted_out or detect_opt_out(payload.text):
                saved.opted_out = True
                saved.context = replace(
                    saved.context,
                    status=ConversationStatus.OPTED_OUT,
                    customer_opted_out=True,
                    customer_message="",
                )
                response = EvaluationTurnResponse(messages=[])
                saved.last_input_hash = input_hash
                saved.last_response = response
                return response

            if saved.action_completed:
                response = EvaluationTurnResponse(messages=[])
                saved.last_input_hash = input_hash
                saved.last_response = response
                return response

            is_confirmation = (
                saved.pending_reattempt is not None
                and saved.pending_extraction is not None
                and _is_explicit_confirmation(payload.text)
            )
            context = replace(
                saved.context,
                customer_message=payload.text,
                explicit_confirmation_recorded=(
                    saved.context.explicit_confirmation_recorded or is_confirmation
                ),
            )
            interpreter_factory = getattr(
                request.app.state,
                "evaluation_interpreter_factory",
                None,
            )
            interpreter = (
                interpreter_factory()
                if callable(interpreter_factory) and not is_confirmation
                else (
                    _StoredExtractionInterpreter(saved.pending_extraction)
                    if is_confirmation and saved.pending_extraction is not None
                    else _UnavailableInterpreter()
                )
            )
            turn = process_customer_turn(
                context,
                payload.text,
                interpreter=interpreter,
                language_hint=saved.language_hint.value,
                sensitive_values=(saved.awb,),
                now=datetime.now(UTC),
            )

            decision = turn.decision
            next_status = (
                decision.next_status
                or turn.state_transition_to
                or saved.context.status
            )

            if decision.suppress_outbound:
                saved.opted_out = True
                saved.context = replace(
                    saved.context,
                    status=ConversationStatus.OPTED_OUT,
                    customer_opted_out=True,
                    customer_message="",
                )
                response = EvaluationTurnResponse(messages=[])
            elif decision.kind is DecisionKind.AWAIT_CUSTOMER_CONFIRMATION:
                if (
                    decision.proposed_action is ActionType.REATTEMPT
                    and turn.extraction is not None
                    and turn.extraction.fields.reattempt_date is not None
                    and turn.extraction.fields.reattempt_slot is not None
                ):
                    dispatcher = _build_action_dispatcher(request)
                    try:
                        dispatcher.record_reattempt_proposal(
                            trusted_context=saved.trusted_context,
                        )
                    except Exception:
                        raise HTTPException(
                            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="The customer proposal could not be persisted safely.",
                        ) from None
                    saved.pending_extraction = turn.extraction
                    saved.pending_reattempt = ReattemptWriteRequest(
                        date=turn.extraction.fields.reattempt_date,
                        slot=turn.extraction.fields.reattempt_slot.value,
                    )
                saved.context = replace(
                    saved.context,
                    status=next_status,
                    customer_message="",
                )
                response = _safe_text_response(turn.reply_text)
            elif decision.kind is DecisionKind.ACTION_READY:
                if decision.proposed_action is not ActionType.REATTEMPT:
                    response = _safe_text_response(
                        render_reply(ReplyTemplate.HUMAN_HANDOFF, saved.language_hint)
                    )
                elif saved.pending_reattempt is None:
                    response = _safe_text_response(
                        render_reply(ReplyTemplate.HUMAN_HANDOFF, saved.language_hint)
                    )
                else:
                    dispatcher = _build_action_dispatcher(request)
                    idempotency_key = (
                        f"evaluation:{saved.trusted_context.conversation_id}:reattempt:v1"
                    )
                    try:
                        acknowledgement = dispatcher.dispatch_reattempt(
                            trusted_context=saved.trusted_context,
                            awb=saved.awb,
                            write_request=saved.pending_reattempt,
                            idempotency_key=idempotency_key,
                        )
                    except Exception:
                        response = _safe_text_response(
                            "I could not confirm the delivery update. Our support team will review it."
                        )
                    else:
                        next_attempt = acknowledgement.next_attempt
                        if (
                            acknowledgement.status == "REATTEMPT_SCHEDULED"
                            and next_attempt is not None
                            and next_attempt.date == saved.pending_reattempt.date
                            and next_attempt.slot == saved.pending_reattempt.slot
                        ):
                            saved.action_completed = True
                            saved.context = replace(
                                saved.context,
                                status=ConversationStatus.ACTION_PENDING,
                                customer_message="",
                            )
                            response = _safe_text_response(
                                "Your reattempt has been scheduled for "
                                f"{next_attempt.date.isoformat()} ({next_attempt.slot})."
                            )
                        else:
                            response = _safe_text_response(
                                "I could not confirm the delivery update. Our support team will review it."
                            )
            else:
                saved.context = replace(
                    saved.context,
                    status=next_status,
                    customer_message="",
                )
                response = _safe_text_response(turn.reply_text)

            saved.last_input_hash = input_hash
            saved.last_response = response
            return response
    except KeyError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Evaluation conversation was not found or has expired.",
        ) from None
