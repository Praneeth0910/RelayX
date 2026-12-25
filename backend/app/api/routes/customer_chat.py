"""Customer web-chat vertical-slice routes (OD-1, OD-3, OD-4)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Cookie, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1/customer", tags=["customer-chat"])

CUSTOMER_SESSION_COOKIE = "relayx_customer_session"
DEFAULT_LINK_TTL_HOURS = 24
MAX_LINK_TTL_HOURS = 72


class ExchangeLinkRequest(BaseModel):
    token: str = Field(min_length=8, max_length=256)
    ttl_hours: int = Field(default=DEFAULT_LINK_TTL_HOURS, ge=1, le=MAX_LINK_TTL_HOURS)


class ExchangeLinkResponse(BaseModel):
    conversation_id: str
    expires_at: str
    request_id: str


class SubmitCustomerMessageRequest(BaseModel):
    text: str = Field(min_length=1, max_length=2000)
    client_message_id: str = Field(min_length=1, max_length=128)


class CustomerPendingPrompt(BaseModel):
    kind: Literal["REATTEMPT_SLOT"] = "REATTEMPT_SLOT"
    text: str
    allowed_values: tuple[Literal["morning", "afternoon", "evening"], ...] = (
        "morning",
        "afternoon",
        "evening",
    )


class CustomerConversationView(BaseModel):
    id: str
    status: str
    language: str | None = "en"
    script: str | None = "LATIN"
    started_at: str
    last_message_at: str | None = None
    opted_out: bool = False
    pending_prompt: CustomerPendingPrompt | None = None


class CustomerMessageView(BaseModel):
    id: str
    direction: Literal["INBOUND", "OUTBOUND"]
    text: str
    language: str | None = "en"
    created_at: str
    processing_state: str | None = None


class CustomerConversationResponse(BaseModel):
    conversation: CustomerConversationView
    messages: list[CustomerMessageView]
    request_id: str


class SubmitCustomerMessageResult(BaseModel):
    id: str
    direction: Literal["INBOUND"] = "INBOUND"
    processing_state: Literal["ACCEPTED_FOR_PROCESSING"] = "ACCEPTED_FOR_PROCESSING"
    created_at: str


class SubmitCustomerConversationRef(BaseModel):
    id: str
    status: str


class SubmitCustomerMessageResponse(BaseModel):
    message: SubmitCustomerMessageResult
    conversation: SubmitCustomerConversationRef
    request_id: str


class CustomerChatStore:
    """In-memory synthetic store for Phase 5 customer web-chat vertical slice."""

    def __init__(self, secret: str = "relayx-dev-customer-secret") -> None:
        self._secret = secret.encode("utf-8")
        self._tokens: dict[str, dict] = {}
        self._sessions: dict[str, dict] = {}
        self._conversations: dict[str, dict] = {}
        self._idempotency: dict[tuple[str, str], SubmitCustomerMessageResponse] = {}

    def issue_one_time_link(
        self,
        conversation_id: str,
        ttl_hours: int = DEFAULT_LINK_TTL_HOURS,
    ) -> str:
        capped_hours = min(max(ttl_hours, 1), MAX_LINK_TTL_HOURS)
        token = f"otk_{secrets.token_urlsafe(24)}"
        now = datetime.now(timezone.utc)
        self._tokens[token] = {
            "conversation_id": conversation_id,
            "expires_at": now + timedelta(hours=capped_hours),
            "used": False,
        }
        self._ensure_conversation(conversation_id, now)
        return token

    def _ensure_conversation(self, conversation_id: str, now: datetime) -> dict:
        if conversation_id not in self._conversations:
            ts = now.isoformat()
            self._conversations[conversation_id] = {
                "id": conversation_id,
                "status": "ACTIVE",
                "language": "en",
                "script": "LATIN",
                "started_at": ts,
                "last_message_at": ts,
                "opted_out": False,
                "pending_prompt": CustomerPendingPrompt(
                    text="Please choose your preferred reattempt slot.",
                ),
                "messages": [
                    CustomerMessageView(
                        id=f"msg_{uuid4().hex[:12]}",
                        direction="OUTBOUND",
                        text="Hi! Your shipment delivery needs a quick reattempt slot. Reply with morning, afternoon, or evening.",
                        language="en",
                        created_at=ts,
                        processing_state="PROVIDER_ACCEPTED",
                    )
                ],
            }
        return self._conversations[conversation_id]

    def exchange_token(self, token: str, ttl_hours: int) -> tuple[str, str, datetime]:
        record = self._tokens.get(token)
        now = datetime.now(timezone.utc)
        if record is None or record["used"] or record["expires_at"] <= now:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="One-time link is invalid, expired, or already used.",
            )
        record["used"] = True
        capped_hours = min(max(ttl_hours, 1), MAX_LINK_TTL_HOURS)
        expires_at = now + timedelta(hours=capped_hours)
        raw_sid = secrets.token_urlsafe(24)
        sig = hmac.new(self._secret, raw_sid.encode("utf-8"), hashlib.sha256).hexdigest()[:16]
        session_id = f"{raw_sid}.{sig}"
        self._sessions[session_id] = {
            "conversation_id": record["conversation_id"],
            "expires_at": expires_at,
        }
        return session_id, record["conversation_id"], expires_at

    def resolve_session(self, session_id: str | None) -> str:
        if not session_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Customer session cookie is required.",
            )
        record = self._sessions.get(session_id)
        if record is None or record["expires_at"] <= datetime.now(timezone.utc):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Customer session is invalid or expired.",
            )
        return record["conversation_id"]

    def get_conversation(self, conversation_id: str, request_id: str) -> CustomerConversationResponse:
        conv = self._ensure_conversation(conversation_id, datetime.now(timezone.utc))
        return CustomerConversationResponse(
            conversation=CustomerConversationView(
                id=conv["id"],
                status=conv["status"],
                language=conv["language"],
                script=conv["script"],
                started_at=conv["started_at"],
                last_message_at=conv["last_message_at"],
                opted_out=conv["opted_out"],
                pending_prompt=conv["pending_prompt"],
            ),
            messages=list(conv["messages"]),
            request_id=request_id,
        )

    def submit_message(
        self,
        conversation_id: str,
        payload: SubmitCustomerMessageRequest,
        request_id: str,
    ) -> SubmitCustomerMessageResponse:
        idem_key = (conversation_id, payload.client_message_id)
        if idem_key in self._idempotency:
            return self._idempotency[idem_key]

        now = datetime.now(timezone.utc)
        ts = now.isoformat()
        conv = self._ensure_conversation(conversation_id, now)
        msg_id = f"msg_{uuid4().hex[:12]}"
        conv["messages"].append(
            CustomerMessageView(
                id=msg_id,
                direction="INBOUND",
                text=payload.text,
                language="en",
                created_at=ts,
                processing_state="ACCEPTED_FOR_PROCESSING",
            )
        )
        conv["last_message_at"] = ts

        normalized = payload.text.strip().lower()
        if normalized in {"morning", "afternoon", "evening"}:
            conv["status"] = "ACTION_PENDING"
            conv["pending_prompt"] = None

        response = SubmitCustomerMessageResponse(
            message=SubmitCustomerMessageResult(
                id=msg_id,
                created_at=ts,
            ),
            conversation=SubmitCustomerConversationRef(
                id=conv["id"],
                status=conv["status"],
            ),
            request_id=request_id,
        )
        self._idempotency[idem_key] = response
        return response


def _get_store(request: Request) -> CustomerChatStore:
    store = getattr(request.app.state, "customer_chat_store", None)
    if store is None:
        store = CustomerChatStore()
        request.app.state.customer_chat_store = store
    return store


@router.post("/session/exchange", response_model=ExchangeLinkResponse)
def exchange_customer_link(
    payload: ExchangeLinkRequest,
    request: Request,
    response: Response,
) -> ExchangeLinkResponse:
    """Exchange a one-time customer link for an HttpOnly session cookie (OD-1)."""

    store = _get_store(request)
    session_id, conversation_id, expires_at = store.exchange_token(
        token=payload.token,
        ttl_hours=payload.ttl_hours,
    )
    max_age = int((expires_at - datetime.now(timezone.utc)).total_seconds())
    response.set_cookie(
        key=CUSTOMER_SESSION_COOKIE,
        value=session_id,
        max_age=max(max_age, 1),
        httponly=True,
        samesite="lax",
        secure=False,
        path="/",
    )
    return ExchangeLinkResponse(
        conversation_id=conversation_id,
        expires_at=expires_at.isoformat(),
        request_id=str(getattr(request.state, "request_id", "")),
    )


@router.get("/conversation", response_model=CustomerConversationResponse)
def get_customer_conversation(
    request: Request,
    relayx_customer_session: str | None = Cookie(default=None),
) -> CustomerConversationResponse:
    """Return the authenticated customer's web-chat conversation."""

    store = _get_store(request)
    conversation_id = store.resolve_session(relayx_customer_session)
    return store.get_conversation(
        conversation_id=conversation_id,
        request_id=str(getattr(request.state, "request_id", "")),
    )


@router.post("/conversation/messages", response_model=SubmitCustomerMessageResponse)
def submit_customer_message(
    payload: SubmitCustomerMessageRequest,
    request: Request,
    relayx_customer_session: str | None = Cookie(default=None),
) -> SubmitCustomerMessageResponse:
    """Submit a customer web-chat message with client_message_id deduplication."""

    store = _get_store(request)
    conversation_id = store.resolve_session(relayx_customer_session)
    return store.submit_message(
        conversation_id=conversation_id,
        payload=payload,
        request_id=str(getattr(request.state, "request_id", "")),
    )
