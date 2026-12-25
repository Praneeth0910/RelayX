"""Tenant-scoped operator operations endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.operator_auth import (
    OperatorPermission,
    OperatorPrincipal,
    require_operator_permission,
)
from app.core.operator_idempotency import (
    InvalidIdempotencyKeyError,
    OperatorIdempotencyDecision,
    OperatorIdempotencyError,
    OperatorIdempotencyOperation,
    OperatorIdempotencyOutcome,
    OperatorIdempotencyStateError,
    begin_operator_idempotency,
    complete_operator_idempotency,
)
from app.db.models import Brand, Conversation, HumanIntervention
from app.db.session import get_operator_session
from app.domain.enums import ConversationStatus
from app.schemas import (
    OperatorBrandListResponse,
    OperatorBrandResponse,
    OperatorConversationOwnershipResponse,
    OperatorOwnershipErrorResponse,
    OperatorOwnershipInterventionRead,
    OperatorOwnershipConversationRead,
    OperatorHumanOwnerRef,
    OperatorReleaseRequest,
    OperatorTakeoverRequest,
)
from app.services.conversations.human_ownership import (
    ActionRequiresHumanReview,
    ConversationNotFound,
    HumanClaimConflict,
    HumanOwnershipResult,
    HumanReleaseConflict,
    HumanReleaseReason,
    HumanTakeoverReason,
    release_conversation,
    takeover_conversation,
)

router = APIRouter(prefix="/api/v1/ops", tags=["operations"])
_require_brand_read = require_operator_permission(OperatorPermission.BRAND_READ)
_require_takeover = require_operator_permission(OperatorPermission.CONVERSATION_TAKEOVER)
_require_release = require_operator_permission(OperatorPermission.CONVERSATION_RELEASE)


def _request_id(request: Request) -> str:
    return str(request.state.request_id)


def _correlation_uuid(request: Request) -> UUID | None:
    try:
        return UUID(_request_id(request))
    except (TypeError, ValueError):
        return None


def _error_response(
    request: Request,
    *,
    http_status: int,
    code: str,
    message: str,
    retryable: bool = False,
) -> JSONResponse:
    payload = OperatorOwnershipErrorResponse(
        error={
            "code": code,
            "message": message,
            "retryable": retryable,
            "request_id": _request_id(request),
            "field_errors": [],
        }
    )
    return JSONResponse(
        status_code=http_status,
        content=payload.model_dump(mode="json"),
    )


def _get_idempotency_secret(request: Request):
    secret = request.app.state.settings.operator_idempotency_hmac_secret
    if secret is None:
        return None
    return secret


def _ownership_projection(
    operation: OperatorIdempotencyOperation,
    result: HumanOwnershipResult,
) -> dict[str, object]:
    return {
        "operation": operation.value,
        "conversation_id": str(result.conversation_id),
        "status": result.status.value,
        "human_owned": result.human_owner_id is not None,
        "resource_id": str(result.intervention_id),
        "outcome": result.reason_code,
    }


def _conflict_projection(
    operation: OperatorIdempotencyOperation,
    conversation_id: UUID,
    *,
    outcome: str,
    human_owned: bool,
) -> dict[str, object]:
    return {
        "operation": operation.value,
        "conversation_id": str(conversation_id),
        "status": "CONFLICT",
        "human_owned": human_owned,
        "outcome": outcome,
    }


def _resolve_replay_intervention(
    session: Session,
    principal: OperatorPrincipal,
    projection: dict[str, object],
) -> HumanIntervention | None:
    raw_intervention_id = projection.get("resource_id")
    raw_conversation_id = projection.get("conversation_id")
    if not isinstance(raw_intervention_id, str) or not isinstance(raw_conversation_id, str):
        return None
    try:
        intervention_id = UUID(raw_intervention_id)
        conversation_id = UUID(raw_conversation_id)
    except ValueError:
        return None
    return session.scalar(
        select(HumanIntervention).where(
            HumanIntervention.id == intervention_id,
            HumanIntervention.tenant_id == principal.tenant_id,
            HumanIntervention.conversation_id == conversation_id,
        )
    )


def _success_response(
    request: Request,
    session: Session,
    principal: OperatorPrincipal,
    projection: dict[str, object],
) -> OperatorConversationOwnershipResponse | JSONResponse:
    operation_value = projection.get("operation")
    conversation_id_value = projection.get("conversation_id")
    status_value = projection.get("status")
    human_owned_value = projection.get("human_owned")
    if (
        operation_value not in {
            OperatorIdempotencyOperation.CONVERSATION_TAKEOVER.value,
            OperatorIdempotencyOperation.CONVERSATION_RELEASE.value,
        }
        or not isinstance(conversation_id_value, str)
        or not isinstance(status_value, str)
        or not isinstance(human_owned_value, bool)
    ):
        return _error_response(
            request,
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="IDEMPOTENCY_REPLAY_UNAVAILABLE",
            message="The saved operation result is temporarily unavailable.",
            retryable=True,
        )

    intervention = _resolve_replay_intervention(session, principal, projection)
    if intervention is None:
        return _error_response(
            request,
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="IDEMPOTENCY_REPLAY_UNAVAILABLE",
            message="The saved operation result is temporarily unavailable.",
            retryable=True,
        )

    is_takeover = operation_value == OperatorIdempotencyOperation.CONVERSATION_TAKEOVER.value
    reason_code = (
        intervention.reason
        if is_takeover
        else intervention.resolution_note_redacted or str(projection.get("outcome", ""))
    )
    intervention_status = "ACTIVE" if is_takeover else "RELEASED"
    released_at = None if is_takeover else intervention.resolved_at
    human_owner = OperatorHumanOwnerRef(operator_ref="current_operator") if human_owned_value else None

    return OperatorConversationOwnershipResponse(
        conversation=OperatorOwnershipConversationRead(
            id=UUID(conversation_id_value),
            status=status_value,
            human_owner=human_owner,
        ),
        intervention=OperatorOwnershipInterventionRead(
            id=intervention.id,
            status=intervention_status,
            reason_code=reason_code,
            released_at=released_at,
        ),
        request_id=_request_id(request),
    )


def _replayed_error(
    request: Request,
    decision: OperatorIdempotencyDecision,
) -> JSONResponse:
    outcome = (decision.response_projection or {}).get("outcome")
    code = str(outcome or "CONVERSATION_CONFLICT")
    if code == "PAYLOAD_CONFLICT":
        code = "IDEMPOTENCY_KEY_REUSED"
    messages = {
        "IDEMPOTENCY_KEY_REUSED": "This idempotency key was already used with a different request.",
        "CONVERSATION_CONFLICT": "The conversation cannot accept this ownership transition.",
        "ACTION_REQUIRES_HUMAN_REVIEW": "An unresolved action still requires human review.",
    }
    return _error_response(
        request,
        http_status=status.HTTP_409_CONFLICT,
        code=code,
        message=messages.get(code, "The conversation cannot accept this ownership transition."),
    )


def _begin_idempotent_operation(
    request: Request,
    session: Session,
    principal: OperatorPrincipal,
    *,
    operation: OperatorIdempotencyOperation,
    conversation_id: UUID,
    reason: str,
    idempotency_key: str | None,
) -> OperatorIdempotencyDecision | JSONResponse:
    if not idempotency_key:
        return _error_response(
            request,
            http_status=status.HTTP_400_BAD_REQUEST,
            code="INVALID_REQUEST",
            message="Idempotency-Key header is required.",
        )
    secret = _get_idempotency_secret(request)
    if secret is None:
        return _error_response(
            request,
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="IDEMPOTENCY_UNAVAILABLE",
            message="Operator request idempotency is not configured.",
            retryable=True,
        )

    # Confirm tenant-scoped existence before reserving a key. The insert's
    # composite FK then protects the conversation from deletion in this tx.
    exists = session.scalar(
        select(Conversation.id).where(
            Conversation.id == conversation_id,
            Conversation.tenant_id == principal.tenant_id,
        )
    )
    if exists is None:
        return _error_response(
            request,
            http_status=status.HTTP_404_NOT_FOUND,
            code="NOT_FOUND",
            message="Conversation not found.",
        )

    try:
        decision = begin_operator_idempotency(
            session,
            principal,
            operation=operation,
            idempotency_key=idempotency_key,
            request_payload={
                "conversation_id": str(conversation_id),
                "reason": reason,
            },
            hmac_secret=secret,
        )
    except InvalidIdempotencyKeyError:
        return _error_response(
            request,
            http_status=status.HTTP_400_BAD_REQUEST,
            code="INVALID_IDEMPOTENCY_KEY",
            message="Idempotency-Key must be a valid 256-bit base64url token.",
        )
    except OperatorIdempotencyError:
        return _error_response(
            request,
            http_status=status.HTTP_400_BAD_REQUEST,
            code="INVALID_REQUEST",
            message="The idempotency request is invalid.",
        )
    except OperatorIdempotencyStateError:
        return _error_response(
            request,
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="IDEMPOTENCY_UNAVAILABLE",
            message="Operator request idempotency is temporarily unavailable.",
            retryable=True,
        )
    return decision


@router.get("/brands", response_model=OperatorBrandListResponse)
def list_brands(
    request: Request,
    principal: OperatorPrincipal = Depends(_require_brand_read),
    session: Session = Depends(get_operator_session),
) -> OperatorBrandListResponse:
    """List only the authenticated operator's tenant brands."""

    statement = (
        select(Brand)
        .where(Brand.tenant_id == principal.tenant_id)
        .order_by(Brand.name.asc(), Brand.id.asc())
    )
    brands = session.scalars(statement).all()
    return OperatorBrandListResponse(
        brands=brands,
        request_id=request.state.request_id,
    )


@router.get("/brands/{brand_id}", response_model=OperatorBrandResponse)
def get_brand(
    brand_id: UUID,
    request: Request,
    principal: OperatorPrincipal = Depends(_require_brand_read),
    session: Session = Depends(get_operator_session),
) -> OperatorBrandResponse:
    """Read one brand within the authenticated operator's tenant only."""

    statement = select(Brand).where(
        Brand.id == brand_id,
        Brand.tenant_id == principal.tenant_id,
    )
    brand = session.scalar(statement)
    if brand is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Brand not found",
        )
    return OperatorBrandResponse(
        brand=brand,
        request_id=request.state.request_id,
    )


@router.post(
    "/conversations/{conversation_id}/takeover",
    response_model=OperatorConversationOwnershipResponse,
    responses={
        400: {"model": OperatorOwnershipErrorResponse},
        403: {"model": OperatorOwnershipErrorResponse},
        404: {"model": OperatorOwnershipErrorResponse},
        409: {"model": OperatorOwnershipErrorResponse},
        422: {"model": OperatorOwnershipErrorResponse},
        503: {"model": OperatorOwnershipErrorResponse},
    },
)
def takeover_operator_conversation(
    conversation_id: UUID,
    body: OperatorTakeoverRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: OperatorPrincipal = Depends(_require_takeover),
    session: Session = Depends(get_operator_session),
) -> OperatorConversationOwnershipResponse | JSONResponse:
    """Atomically claim a conversation and persist its complete replay result."""

    try:
        reason = HumanTakeoverReason(body.reason).value
    except ValueError:
        return _error_response(
            request,
            http_status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="POLICY_VALIDATION_FAILED",
            message="The takeover reason code is not supported.",
        )

    decision = _begin_idempotent_operation(
        request,
        session,
        principal,
        operation=OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
        conversation_id=conversation_id,
        reason=reason,
        idempotency_key=idempotency_key,
    )
    if isinstance(decision, JSONResponse):
        return decision
    if decision.outcome is OperatorIdempotencyOutcome.PAYLOAD_CONFLICT:
        return _replayed_error(request, decision)
    if decision.outcome is OperatorIdempotencyOutcome.REPLAY:
        if decision.response_status_code == status.HTTP_409_CONFLICT:
            return _replayed_error(request, decision)
        return _success_response(request, session, principal, decision.response_projection or {})

    try:
        result = takeover_conversation(
            session,
            principal,
            conversation_id,
            reason,
            correlation_id=_correlation_uuid(request),
        )
    except HumanClaimConflict:
        projection = _conflict_projection(
            OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
            conversation_id,
            outcome="CONVERSATION_CONFLICT",
            human_owned=False,
        )
        complete_operator_idempotency(
            session,
            decision.reservation,
            status_code=status.HTTP_409_CONFLICT,
            projection=projection,
        )
        return _replayed_error(
            request,
            OperatorIdempotencyDecision(
                outcome=OperatorIdempotencyOutcome.REPLAY,
                response_status_code=status.HTTP_409_CONFLICT,
                response_projection=projection,
            ),
        )
    except ConversationNotFound:
        # This can only occur if a concurrent delete won before the idempotency
        # insert acquired its composite FK lock; roll back the incomplete row.
        session.rollback()
        return _error_response(
            request,
            http_status=status.HTTP_404_NOT_FOUND,
            code="NOT_FOUND",
            message="Conversation not found.",
        )

    projection = _ownership_projection(
        OperatorIdempotencyOperation.CONVERSATION_TAKEOVER,
        result,
    )
    complete_operator_idempotency(
        session,
        decision.reservation,
        status_code=status.HTTP_200_OK,
        projection=projection,
    )
    return _success_response(request, session, principal, projection)


@router.post(
    "/conversations/{conversation_id}/release",
    response_model=OperatorConversationOwnershipResponse,
    responses={
        400: {"model": OperatorOwnershipErrorResponse},
        403: {"model": OperatorOwnershipErrorResponse},
        404: {"model": OperatorOwnershipErrorResponse},
        409: {"model": OperatorOwnershipErrorResponse},
        422: {"model": OperatorOwnershipErrorResponse},
        503: {"model": OperatorOwnershipErrorResponse},
    },
)
def release_operator_conversation(
    conversation_id: UUID,
    body: OperatorReleaseRequest,
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    principal: OperatorPrincipal = Depends(_require_release),
    session: Session = Depends(get_operator_session),
) -> OperatorConversationOwnershipResponse | JSONResponse:
    """Explicitly return an owned conversation to automation with durable replay."""

    try:
        reason = HumanReleaseReason(body.reason).value
    except ValueError:
        return _error_response(
            request,
            http_status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            code="POLICY_VALIDATION_FAILED",
            message="The release reason code is not supported.",
        )

    decision = _begin_idempotent_operation(
        request,
        session,
        principal,
        operation=OperatorIdempotencyOperation.CONVERSATION_RELEASE,
        conversation_id=conversation_id,
        reason=reason,
        idempotency_key=idempotency_key,
    )
    if isinstance(decision, JSONResponse):
        return decision
    if decision.outcome is OperatorIdempotencyOutcome.PAYLOAD_CONFLICT:
        return _replayed_error(request, decision)
    if decision.outcome is OperatorIdempotencyOutcome.REPLAY:
        if decision.response_status_code == status.HTTP_409_CONFLICT:
            return _replayed_error(request, decision)
        return _success_response(request, session, principal, decision.response_projection or {})

    try:
        result = release_conversation(
            session,
            principal,
            conversation_id,
            reason,
            correlation_id=_correlation_uuid(request),
        )
    except ActionRequiresHumanReview:
        projection = _conflict_projection(
            OperatorIdempotencyOperation.CONVERSATION_RELEASE,
            conversation_id,
            outcome="ACTION_REQUIRES_HUMAN_REVIEW",
            human_owned=True,
        )
        complete_operator_idempotency(
            session,
            decision.reservation,
            status_code=status.HTTP_409_CONFLICT,
            projection=projection,
        )
        return _replayed_error(
            request,
            OperatorIdempotencyDecision(
                outcome=OperatorIdempotencyOutcome.REPLAY,
                response_status_code=status.HTTP_409_CONFLICT,
                response_projection=projection,
            ),
        )
    except HumanReleaseConflict:
        projection = _conflict_projection(
            OperatorIdempotencyOperation.CONVERSATION_RELEASE,
            conversation_id,
            outcome="CONVERSATION_CONFLICT",
            human_owned=True,
        )
        complete_operator_idempotency(
            session,
            decision.reservation,
            status_code=status.HTTP_409_CONFLICT,
            projection=projection,
        )
        return _replayed_error(
            request,
            OperatorIdempotencyDecision(
                outcome=OperatorIdempotencyOutcome.REPLAY,
                response_status_code=status.HTTP_409_CONFLICT,
                response_projection=projection,
            ),
        )
    except ConversationNotFound:
        session.rollback()
        return _error_response(
            request,
            http_status=status.HTTP_404_NOT_FOUND,
            code="NOT_FOUND",
            message="Conversation not found.",
        )

    projection = _ownership_projection(
        OperatorIdempotencyOperation.CONVERSATION_RELEASE,
        result,
    )
    complete_operator_idempotency(
        session,
        decision.reservation,
        status_code=status.HTTP_200_OK,
        projection=projection,
    )
    return _success_response(request, session, principal, projection)
