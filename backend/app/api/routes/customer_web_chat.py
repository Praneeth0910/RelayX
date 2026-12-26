"""Session-scoped customer web-chat API (ADR-009).

The router is intentionally not mounted by create_app until SENTINEL's
PostgreSQL grant/session/CSRF adapter is configured and customer-chat
persistence is validated. There is no in-memory production fallback.

CSRF canonical serialization is provider-owned: a domain-separated HMAC uses
NUL-delimited inputs, the canonical UTC absolute-expiry representation and the
versioned key. This route only calls the provider's current/validate/rotate
methods; it never constructs token bytes itself.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.core.customer_origin import CustomerOriginError
from app.domain.customer_chat_contracts import CustomerSessionProvider
from app.schemas.customer_chat import (
    CustomerChatErrorDetail,
    CustomerChatErrorResponse,
    CustomerConversationResponse,
    CustomerMessageQueuedResponse,
    CustomerMessageSubmitRequest,
    CustomerProposalConfirmationResponse,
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


class PinServiceabilityResponse(BaseModel):
    """Serviceability status and human-readable message for a 6-digit pincode."""

    model_config = ConfigDict(frozen=True)
    serviceable: bool = Field(description="True when the pincode passes the policy validator")
    message: str = Field(description="Human-readable status message")


router = APIRouter(prefix="/api/v1/customer", tags=["customer-chat"])
CUSTOMER_SESSION_COOKIE = "relayx_customer_session"
CUSTOMER_ORIGIN_REJECTED_DETAIL = "Customer request Origin is not allowed."


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", ""))


def require_customer_origin(request: Request) -> None:
    """Require one allowlisted raw Origin before any unsafe customer mutation."""

    policy = getattr(request.app.state, "customer_origin_policy", None)
    origin_values = request.headers.getlist("origin")
    try:
        if policy is None:
            raise CustomerOriginError("customer Origin policy is unavailable")
        policy.require_allowed(origin_values[0] if len(origin_values) == 1 else None)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=CUSTOMER_ORIGIN_REJECTED_DETAIL,
        ) from None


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


def _session_resolution_error(
    request: Request,
    *,
    provider: CustomerSessionProvider | None,
    context: CustomerSessionContext | None,
    unavailable: bool,
) -> JSONResponse | None:
    if provider is None or unavailable:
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


def _refresh_session_cookie(
    response: Response,
    cookie_value: str | None,
    context: CustomerSessionContext,
) -> None:
    """Slide browser-cookie expiry with the idle deadline; never change its bearer value."""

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


@router.post(
    "/session/exchange",
    response_model=CustomerSessionExchangeResponse,
    dependencies=[Depends(require_customer_origin)],
)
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
    response.set_cookie(
        key=CUSTOMER_SESSION_COOKIE,
        value=result.cookie_value,
        max_age=max(1, int((result.context.expires_at - now).total_seconds())),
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


@router.post(
    "/session/csrf/rotate",
    response_model=CustomerSessionResponse,
    dependencies=[Depends(require_customer_origin)],
)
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


def _refresh_after_valid_csrf(
    request: Request,
    response: Response,
    provider: CustomerSessionProvider,
    cookie_value: str | None,
) -> tuple[CustomerSessionContext | None, JSONResponse | None]:
    """Touch idle only after a valid CSRF token and keep cookie/session state aligned."""

    try:
        context = provider.resolve_session(
            cookie_value,
            now=datetime.now(UTC),
            touch_idle=True,
        )
    except Exception:
        return None, _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="The customer session could not be refreshed safely.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    if context is None:
        return None, _error(
            request,
            code="CUSTOMER_SESSION_EXPIRED",
            message="The customer session is missing, revoked or expired.",
            http_status=status.HTTP_401_UNAUTHORIZED,
        )
    _refresh_session_cookie(response, cookie_value, context)
    return context, None


@router.post(
    "/conversation/messages",
    response_model=CustomerMessageQueuedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_customer_origin)],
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
    context, refresh_error = _refresh_after_valid_csrf(
        request,
        response,
        provider,
        relayx_customer_session,
    )
    if refresh_error is not None:
        return refresh_error
    assert context is not None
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
    dependencies=[Depends(require_customer_origin)],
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
    context, refresh_error = _refresh_after_valid_csrf(
        request,
        response,
        provider,
        relayx_customer_session,
    )
    if refresh_error is not None:
        return refresh_error
    assert context is not None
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


@router.post(
    "/conversation/proposals/{proposal_id}/confirm",
    response_model=CustomerProposalConfirmationResponse,
    dependencies=[Depends(require_customer_origin)],
)
def confirm_customer_proposal(
    proposal_id: UUID,
    request: Request,
    response: Response,
    relayx_customer_session: str | None = Cookie(default=None),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    x_csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> CustomerProposalConfirmationResponse | JSONResponse:
    """Record an explicit, authenticated customer confirmation; never dispatch TMS here."""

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
    context, refresh_error = _refresh_after_valid_csrf(
        request,
        response,
        provider,
        relayx_customer_session,
    )
    if refresh_error is not None:
        return refresh_error
    assert context is not None
    service = _chat_service(request)
    if service is None:
        return _error(
            request,
            code="PERSISTENCE_UNAVAILABLE",
            message="Customer proposal confirmation is not configured.",
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            retryable=True,
        )
    try:
        result = service.confirm_proposal(
            context=context,
            proposal_id=proposal_id,
            idempotency_key=idempotency_key,
            request_id=_request_id(request),
        )
    except (CustomerChatRequestError, CustomerChatPersistenceError) as exc:
        return _map_service_error(request, exc)
    return CustomerProposalConfirmationResponse(
        proposal_id=result.proposal_id,
        status="CONFIRMED",
        confirmed_at=result.confirmed_at,
        replayed=result.replayed,
        request_id=result.request_id,
    )


@router.get(
    "/pincodes/{pin}",
    responses={
        200: {"model": PinServiceabilityResponse},
        400: {"model": CustomerChatErrorResponse},
    },
)
def pin_serviceability(
    pin: str,
    request: Request,
) -> PinServiceabilityResponse:
    """Return whether the given pincode is serviceable and a localized message.

    The pincode must be exactly six decimal digits; serviceability is determined
    by the existing policy validator (see `validate_pincode_result` in
    ``app.services.conversations.policy``).
    """
    from app.services.conversations.policy import validate_pincode_result

    pin_stripped = pin.strip()
    if not re.fullmatch(r"\d{6}", pin_stripped):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=CustomerChatErrorResponse(
                error=CustomerChatErrorDetail(
                    code="INVALID_PINCODE",
                    message="Pincode must be exactly six decimal digits",
                    retryable=False,
                    request_id=_request_id(request),
                    field_errors=[
                        {
                            "code": "INVALID_PINCODE",
                            "message": "Pincode must be exactly six decimal digits",
                        }
                    ],
                ),
            ).model_dump(),
        )
    validation = validate_pincode_result(  # type: ignore[assignment]
        target_date=None,  # not used for pure format check
        slot=None,
        now=datetime.now(UTC),
    )
    serviceable = validation.valid
    message = "Pincode is serviceable" if serviceable else "Pincode is not serviceable"
    return PinServiceabilityResponse(serviceable=serviceable, message=message)
