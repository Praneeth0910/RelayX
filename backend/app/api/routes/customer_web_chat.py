"""Session-scoped customer web-chat API (ADR-009).

This router is intentionally not mounted by create_app until SENTINEL's
PostgreSQL grant/session/CSRF adapter is configured and customer-chat
persistence is validated. There is no in-memory production fallback.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol

from fastapi import APIRouter, Cookie, Header, Request, Response, status
from fastapi.responses import JSONResponse

from app.schemas.customer_chat import (
    CustomerChatErrorResponse,
    CustomerConversationResponse,
    CustomerMessageQueuedResponse,
    CustomerMessageSubmitRequest,
    CustomerRenderAckResponse,
    CustomerSessionExchangeRequest,
    CustomerSessionExchangeResponse,
    CustomerSessionResponse,
)
from app.services.customer_chat import (
    CustomerChatPersistenceError,
    CustomerChatRequestError,
    CustomerChatService,
    CustomerSessionContext,
)


router = APIRouter(prefix="/api/v1/customer", tags=["customer-chat"])
CUSTOMER_SESSION_COOKIE = "relayx_customer_session"
CUSTOMER_CSRF_ROTATION_PATH = "/session/csrf/rotate"


@dataclass(frozen=True, slots=True)
class CustomerGrantExchangeResult:
    """Internal grant exchange result; raw cookie material is transient/redacted."""

    context: CustomerSessionContext
    cookie_value: str = field(repr=False)


class CustomerSessionProvider(Protocol):
    """SENTINEL-owned session/grant/CSRF boundary.

    Grant and session cookies are resolved by digest-only lookup under forced
    RLS. Implementations derive CSRF as base64url(HMAC-SHA256(versioned_key,
    session_token_digest || csrf_version || absolute_expires_at)). Only the
    version/key ID is persisted. GET returns the stable current token; rotation
    is explicit, compare-and-swap, immediately invalidates the previous token,
    and provides no per-token grace window.
    """

    def exchange_grant(
        self,
        raw_token: str,
        *,
        now: datetime,
    ) -> CustomerGrantExchangeResult | None:
        ...

    def resolve_session(
        self,
        cookie_value: str | None,
        *,
        now: datetime,
        touch_idle: bool,
    ) -> CustomerSessionContext | None:
        ...

    def current_csrf_token(self, context: CustomerSessionContext) -> str:
        ...

    def validate_csrf_token(
        self,
        context: CustomerSessionContext,
        supplied_token: str,
    ) -> bool:
        ...

    def rotate_csrf_token(
        self,
        context: CustomerSessionContext,
        *,
        supplied_token: str,
        now: datetime,
    ) -> CustomerSessionContext | None:
        ...


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def _error(
    request: Request,
    *,
    code: str,
    message: str,
    http_status: int,
    retryable: bool = False,
) -> JSONResponse:
    body = CustomerChatErrorResponse(
        error={
            "code": code,
            "message": message,
            "retryable": retryable,
            "request_id": _request_id(request),
            "field_errors": [],
        }
    )
    return JSONResponse(status_code=http_status, content=body.model_dump(mode="json"))


def _session_provider(request: Request) -> CustomerSessionProvider | None:
    return getattr(request.app.state, "customer_session_provider", None)


def _chat_service(request: Request) -> CustomerChatService | None:
    return getattr(request.app.state, "customer_chat_service", None)


def _effective_context(
    request: Request,
    cookie_value: str | None,
    *,
    touch_idle: bool = True,
) -> tuple[CustomerSessionProvider | None, CustomerSessionContext | None, bool]:
    """Return provider, trusted session context and infrastructure-failure flag."""

    provider = _session_provider(request)
    if provider is None:
        return None, None, False
    try:
        context = provider.resolve_session(
            cookie_value,
            now=datetime.now(UTC),
            touch_idle=touch_idle,
        )
    except Exception:
        return provider, None, True
    return provider, context, False


def _refresh_session_cookie(
    response: Response,
    cookie_value: str | None,
    context: CustomerSessionContext,
) -> None:
    """Slide browser-cookie expiry with idle deadline; never change its bearer value."""

    if not cookie_value:
        return
    max_age = max(1, int((context.expires_at - datetime.now(UTC)).total_seconds()))
    response.set_cookie(
        key=CUSTOMER_SESSION_COOKIE,
        value=cookie_value,
        max_age=max_age,
        expires=context.expires_at,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )


def _session_response(
    provider: CustomerSessionProvider,
    context: CustomerSessionContext,
    request: Request,
) -> CustomerSessionResponse:
    return CustomerSessionResponse(
        conversation_id=context.conversation_id,
        expires_at=context.expires_at,
        idle_expires_at=context.idle_expires_at,
        absolute_expires_at=context.absolute_expires_at,
        csrf_token=provider.current_csrf_token(context),
        csrf_expires_at=context.csrf_expires_at,
        request_id=_request_id(request),
    )


def _validate_mutation_csrf(
    request: Request,
    provider: CustomerSessionProvider,
    context: CustomerSessionContext,
    supplied_token: str | None,
) -> JSONResponse | None:
    if not supplied_token or not supplied_token.strip():
        return _error(
            request,
            code="CSRF_TOKEN_REQUIRED",
            message="X-CSRF-Token header is required.",
            http_status=status.HTTP_403_FORBIDDEN,
        )
    try:
        valid = provider.validate_csrf_token(context, supplied_token)
    except Exception:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="The CSRF token could not be validated safely.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    if not valid:
        return _error(
            request,
            code="CSRF_TOKEN_INVALID",
            message="The CSRF token is no longer valid. Refresh the session and retry with the same Idempotency-Key.",
            http_status=status.HTTP_403_FORBIDDEN,
        )
    return None


def _map_service_error(
    request: Request,
    exc: CustomerChatRequestError | CustomerChatPersistenceError,
) -> JSONResponse:
    if isinstance(exc, CustomerChatPersistenceError):
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="The customer request could not be safely persisted.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    return _error(
        request,
        code=exc.code,
        message=str(exc),
        http_status=exc.status_code,
        retryable=False,
    )


def _session_resolution_error(
    request: Request,
    *,
    provider: CustomerSessionProvider | None,
    context: CustomerSessionContext | None,
    unavailable: bool,
) -> JSONResponse | None:
    if provider is None:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="Customer sessions are not configured.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    if unavailable:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="The customer session could not be resolved safely.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    if context is None:
        return _error(
            request,
            code="CUSTOMER_SESSION_EXPIRED",
            message="The customer session is missing, revoked or expired.",
            http_status=status.HTTP_401_UNAUTHORIZED,
        )
    return None


@router.post("/session/exchange", response_model=CustomerSessionExchangeResponse)
def exchange_customer_session(
    payload: CustomerSessionExchangeRequest,
    request: Request,
    response: Response,
) -> CustomerSessionExchangeResponse | JSONResponse:
    """Exchange a one-time link only on explicit POST and set an HttpOnly cookie."""

    provider = _session_provider(request)
    if provider is None:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="Customer sessions are not configured.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    try:
        result = provider.exchange_grant(payload.token, now=datetime.now(UTC))
    except Exception:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="The customer link could not be exchanged safely.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    if result is None:
        return _error(
            request,
            code="CUSTOMER_GRANT_INVALID",
            message="The customer link is invalid, expired or already used.",
            http_status=status.HTTP_401_UNAUTHORIZED,
        )
    now = datetime.now(UTC)
    if result.context.expires_at <= now:
        return _error(
            request,
            code="CUSTOMER_SESSION_EXPIRED",
            message="The customer session has expired.",
            http_status=status.HTTP_401_UNAUTHORIZED,
        )
    max_age = max(1, int((result.context.expires_at - now).total_seconds()))
    response.set_cookie(
        key=CUSTOMER_SESSION_COOKIE,
        value=result.cookie_value,
        max_age=max_age,
        expires=result.context.expires_at,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )
    return CustomerSessionExchangeResponse(
        conversation_id=result.context.conversation_id,
        expires_at=result.context.expires_at,
        idle_expires_at=result.context.idle_expires_at,
        absolute_expires_at=result.context.absolute_expires_at,
        request_id=_request_id(request),
    )


@router.get("/session", response_model=CustomerSessionResponse)
def get_customer_session(
    request: Request,
    response: Response,
    relayx_customer_session: str | None = Cookie(default=None),
) -> CustomerSessionResponse | JSONResponse:
    """Return the stable current CSRF token and touch idle expiry only."""

    provider, context, unavailable = _effective_context(
        request,
        relayx_customer_session,
        touch_idle=True,
    )
    error = _session_resolution_error(
        request,
        provider=provider,
        context=context,
        unavailable=unavailable,
    )
    if error is not None:
        return error
    assert provider is not None and context is not None
    try:
        _refresh_session_cookie(response, relayx_customer_session, context)
        return _session_response(provider, context, request)
    except Exception:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="The CSRF token could not be derived safely.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )


@router.post("/session/csrf/rotate", response_model=CustomerSessionResponse)
def rotate_customer_csrf(
    request: Request,
    response: Response,
    relayx_customer_session: str | None = Cookie(default=None),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> CustomerSessionResponse | JSONResponse:
    """Explicit security-driven rotation; the previous token has no grace window."""

    provider, context, unavailable = _effective_context(
        request,
        relayx_customer_session,
        touch_idle=False,
    )
    error = _session_resolution_error(
        request,
        provider=provider,
        context=context,
        unavailable=unavailable,
    )
    if error is not None:
        return error
    assert provider is not None and context is not None
    csrf_error = _validate_mutation_csrf(request, provider, context, x_csrf_token)
    if csrf_error is not None:
        return csrf_error
    try:
        rotated = provider.rotate_csrf_token(
            context,
            supplied_token=x_csrf_token or "",
            now=datetime.now(UTC),
        )
    except Exception:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="The CSRF token could not be rotated safely.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    if rotated is None:
        return _error(
            request,
            code="CSRF_TOKEN_INVALID",
            message="The CSRF token was already rotated. Refresh the session.",
            http_status=status.HTTP_403_FORBIDDEN,
        )
    try:
        _refresh_session_cookie(response, relayx_customer_session, rotated)
        return _session_response(provider, rotated, request)
    except Exception:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="The new CSRF token could not be derived safely.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )


@router.get("/conversation", response_model=CustomerConversationResponse)
def get_customer_conversation(
    request: Request,
    response: Response,
    relayx_customer_session: str | None = Cookie(default=None),
) -> CustomerConversationResponse | JSONResponse:
    """Read only the session-bound conversation; no browser conversation ID."""

    _provider, context, unavailable = _effective_context(
        request,
        relayx_customer_session,
        touch_idle=True,
    )
    error = _session_resolution_error(
        request,
        provider=_provider,
        context=context,
        unavailable=unavailable,
    )
    if error is not None:
        return error
    assert context is not None
    _refresh_session_cookie(response, relayx_customer_session, context)
    service = _chat_service(request)
    if service is None:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="Customer chat persistence is not configured.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    try:
        return service.get_conversation(context=context, request_id=_request_id(request))
    except (CustomerChatRequestError, CustomerChatPersistenceError) as exc:
        return _map_service_error(request, exc)


@router.post(
    "/conversation/messages",
    response_model=CustomerMessageQueuedResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def submit_customer_message(
    payload: CustomerMessageSubmitRequest,
    request: Request,
    response: Response,
    relayx_customer_session: str | None = Cookie(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> CustomerMessageQueuedResponse | JSONResponse:
    """Accept inbound text or STOP; only the inbound request is acknowledged."""

    provider, context, unavailable = _effective_context(
        request,
        relayx_customer_session,
        touch_idle=False,
    )
    error = _session_resolution_error(
        request,
        provider=provider,
        context=context,
        unavailable=unavailable,
    )
    if error is not None:
        return error
    assert provider is not None and context is not None
    csrf_error = _validate_mutation_csrf(request, provider, context, x_csrf_token)
    if csrf_error is not None:
        return csrf_error
    # Successful CSRF validation makes this authenticated activity; slide idle only.
    try:
        context = provider.resolve_session(
            relayx_customer_session,
            now=datetime.now(UTC),
            touch_idle=True,
        )
    except Exception:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="The customer session could not be refreshed safely.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    if context is None:
        return _error(
            request,
            code="CUSTOMER_SESSION_EXPIRED",
            message="The customer session is missing, revoked or expired.",
            http_status=status.HTTP_401_UNAUTHORIZED,
        )
    _refresh_session_cookie(response, relayx_customer_session, context)
    service = _chat_service(request)
    if service is None:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="Customer chat persistence is not configured.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    try:
        result = service.submit_message(
            context=context,
            text=payload.text,
            language_hint=payload.language_hint,
            idempotency_key=idempotency_key,
            request_id=_request_id(request),
        )
    except (CustomerChatRequestError, CustomerChatPersistenceError) as exc:
        return _map_service_error(request, exc)
    response.status_code = status.HTTP_202_ACCEPTED
    return result


@router.post(
    "/conversation/messages/{message_id}/render-ack",
    response_model=CustomerRenderAckResponse,
)
def acknowledge_customer_message_render(
    message_id: UUID,
    request: Request,
    response: Response,
    relayx_customer_session: str | None = Cookie(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> CustomerRenderAckResponse | JSONResponse:
    """Record DISPLAYED only after the matching outbound bubble actually rendered."""

    provider, context, unavailable = _effective_context(
        request,
        relayx_customer_session,
        touch_idle=False,
    )
    error = _session_resolution_error(
        request,
        provider=provider,
        context=context,
        unavailable=unavailable,
    )
    if error is not None:
        return error
    assert provider is not None and context is not None
    csrf_error = _validate_mutation_csrf(request, provider, context, x_csrf_token)
    if csrf_error is not None:
        return csrf_error
    try:
        context = provider.resolve_session(
            relayx_customer_session,
            now=datetime.now(UTC),
            touch_idle=True,
        )
    except Exception:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="The customer session could not be refreshed safely.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    if context is None:
        return _error(
            request,
            code="CUSTOMER_SESSION_EXPIRED",
            message="The customer session is missing, revoked or expired.",
            http_status=status.HTTP_401_UNAUTHORIZED,
        )
    _refresh_session_cookie(response, relayx_customer_session, context)
    service = _chat_service(request)
    if service is None:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="Customer chat persistence is not configured.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    try:
        return service.acknowledge_rendered_message(
            context=context,
            message_id=message_id,
            idempotency_key=idempotency_key,
            request_id=_request_id(request),
        )
    except (CustomerChatRequestError, CustomerChatPersistenceError) as exc:
        return _map_service_error(request, exc)
