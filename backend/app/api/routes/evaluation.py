"""Competition evaluation hooks matching the exact brief contract.

Routes (enabled only when ENABLE_EVAL_ENDPOINTS=true):
- POST /api/eval/conversations {"awb", "tms_api_key"} -> {"conversation_id", "messages": [{"text"}]}
- POST /api/eval/conversations/{id}/messages {"text"} -> {"messages": [{"text"}]}
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from threading import RLock
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from app.core.config import Settings
from app.domain.conversation import NdrReasonCode, SupportedLanguage
from app.domain.enums import ConversationStatus
from app.services.conversations.engine import ConversationContext

router = APIRouter(prefix="/api/eval", tags=["evaluation"])

_DATE_RE = re.compile(r"\b(\d{4}-\d{2}-\d{2})\b")


@dataclass(frozen=True, slots=True)
class _EvalSession:
    conversation_id: UUID
    awb: str
    tms_api_key: SecretStr
    context: ConversationContext
    created_at: datetime


class EvaluationStoreFullError(RuntimeError):
    """Raised when the bounded evaluation-only in-memory store is full."""


class EvaluationSessionStore:
    """Bounded in-memory store for evaluation conversations."""

    def __init__(self, max_sessions: int = 512, ttl_seconds: int = 3600) -> None:
        self._max_sessions = max_sessions
        self._ttl = timedelta(seconds=ttl_seconds)
        self._lock = RLock()
        self._sessions: dict[UUID, _EvalSession] = {}

    def create(self, session: _EvalSession) -> None:
        with self._lock:
            self._prune_expired(datetime.now(UTC))
            if len(self._sessions) >= self._max_sessions:
                raise EvaluationStoreFullError("Evaluation session store is full")
            self._sessions[session.conversation_id] = session

    def get(self, conversation_id: UUID) -> _EvalSession | None:
        with self._lock:
            self._prune_expired(datetime.now(UTC))
            return self._sessions.get(conversation_id)

    def update(self, session: _EvalSession) -> None:
        with self._lock:
            self._sessions[session.conversation_id] = session

    def _prune_expired(self, now: datetime) -> None:
        expired = [k for k, v in self._sessions.items() if now - v.created_at > self._ttl]
        for k in expired:
            del self._sessions[k]


class EvalStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    awb: str = Field(min_length=1, max_length=128)
    tms_api_key: SecretStr = Field(min_length=1)


class EvalMessageOut(BaseModel):
    text: str


class EvalStartResponse(BaseModel):
    conversation_id: str
    messages: list[EvalMessageOut]


class EvalMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4000)


class EvalMessageResponse(BaseModel):
    messages: list[EvalMessageOut]


def _get_store(request: Request) -> EvaluationSessionStore:
    store = getattr(request.app.state, "evaluation_sessions", None)
    if store is None:
        store = EvaluationSessionStore()
        request.app.state.evaluation_sessions = store
    return store


def _build_tms_client(request: Request, settings: Settings, api_key: SecretStr) -> httpx.Client:
    transport = getattr(request.app.state, "eval_tms_transport", None)
    return httpx.Client(
        base_url=settings.tms_base_url,
        headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
        timeout=10.0,
        transport=transport,
    )


def _next_valid_ist_date() -> str:
    ist = ZoneInfo("Asia/Kolkata")
    candidate = datetime.now(UTC).astimezone(ist).date() + timedelta(days=1)
    if candidate.weekday() == 6:
        candidate += timedelta(days=1)
    return candidate.isoformat()


def _extract_reattempt_date_and_slot(text: str) -> tuple[str, str]:
    lowered = text.lower()
    slot = "morning"
    if "afternoon" in lowered:
        slot = "afternoon"
    elif "evening" in lowered:
        slot = "evening"

    match = _DATE_RE.search(text)
    if match:
        parsed = date.fromisoformat(match.group(1))
        if parsed.weekday() != 6:
            return parsed.isoformat(), slot
    return _next_valid_ist_date(), slot


@router.post("/conversations", response_model=EvalStartResponse)
def start_evaluation_conversation(
    payload: EvalStartRequest,
    request: Request,
) -> EvalStartResponse:
    settings: Settings = request.app.state.settings
    store = _get_store(request)

    with _build_tms_client(request, settings, payload.tms_api_key) as client:
        ship_resp = client.get(f"/v1/shipments/{payload.awb}")
        if ship_resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to fetch shipment from TMS",
            )
        ndr_resp = client.get("/v1/ndr", params={"awb": payload.awb})
        reason_code = NdrReasonCode.CUSTOMER_NOT_REACHABLE
        if ndr_resp.status_code == 200:
            ndr_data = ndr_resp.json().get("data") or []
            if ndr_data and isinstance(ndr_data[0], dict):
                raw_reason = ndr_data[0].get("reason_code")
                if raw_reason in NdrReasonCode._value2member_map_:
                    reason_code = NdrReasonCode(raw_reason)

    conv_id = uuid4()
    context = ConversationContext(
        conversation_id=conv_id,
        status=ConversationStatus.ACTIVE,
        reason_code=reason_code,
        language=SupportedLanguage.EN,
        reminder_count=0,
        human_owned=False,
        opted_out=False,
    )
    session = _EvalSession(
        conversation_id=conv_id,
        awb=payload.awb,
        tms_api_key=payload.tms_api_key,
        context=context,
        created_at=datetime.now(UTC),
    )
    store.create(session)

    greeting = (
        f"Hello, we noticed a delivery issue ({reason_code.value}) for your shipment. "
        "Please share your preferred reattempt date and slot (morning, afternoon, or evening)."
    )
    return EvalStartResponse(
        conversation_id=str(conv_id),
        messages=[EvalMessageOut(text=greeting)],
    )


@router.post("/conversations/{conversation_id}/messages", response_model=EvalMessageResponse)
def send_evaluation_message(
    conversation_id: UUID,
    payload: EvalMessageRequest,
    request: Request,
) -> EvalMessageResponse:
    settings: Settings = request.app.state.settings
    store = _get_store(request)
    session = store.get(conversation_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    lowered = payload.text.strip().lower()
    with _build_tms_client(request, settings, session.tms_api_key) as client:
        if lowered in {"stop", "unsubscribe", "opt out", "opt-out"}:
            resp = client.post(
                f"/v1/shipments/{session.awb}/opt-out",
                headers={"Idempotency-Key": f"eval-optout-{conversation_id}"},
                json={},
            )
            if resp.status_code >= 400:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="TMS opt-out failed",
                )
            updated_ctx = replace(
                session.context, status=ConversationStatus.OPTED_OUT, opted_out=True
            )
            store.update(replace(session, context=updated_ctx))
            return EvalMessageResponse(
                messages=[EvalMessageOut(text="You have been opted out of further messages.")]
            )

        reattempt_date, slot = _extract_reattempt_date_and_slot(payload.text)
        resp = client.post(
            f"/v1/shipments/{session.awb}/reattempt",
            headers={"Idempotency-Key": f"eval-reattempt-{conversation_id}"},
            json={"date": reattempt_date, "slot": slot, "note": "Scheduled via RelayX eval"},
        )
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="TMS reattempt write failed",
            )

    updated_ctx = replace(session.context, status=ConversationStatus.RESOLVED)
    store.update(replace(session, context=updated_ctx))
    return EvalMessageResponse(
        messages=[
            EvalMessageOut(
                text=f"Your reattempt has been scheduled for {reattempt_date} ({slot})."
            )
        ]
    )
