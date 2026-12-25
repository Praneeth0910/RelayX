"""Tenant-scoped operator operations endpoints."""

import base64
import binascii
import json
import re
from datetime import date, datetime
from statistics import median
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import String, and_, case, cast, func, or_, select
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
from app.db.models import (
    Action,
    AuditEvent,
    Brand,
    Conversation,
    ConversationOutcome,
    HumanIntervention,
    Message,
    NdrEvent,
    Shipment,
    ShipmentTimelineEvent,
)
from app.db.session import get_operator_session
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.schemas import (
    OperatorBrandListResponse,
    OperatorBrandResponse,
    OperatorConversationDetailActionRead,
    OperatorConversationDetailConversationRead,
    OperatorConversationDetailMessagePage,
    OperatorConversationDetailMessageRead,
    OperatorConversationDetailNdrRead,
    OperatorConversationDetailOutcomeRead,
    OperatorConversationDetailResponse,
    OperatorConversationDetailShipmentRead,
    OperatorConversationListItemRead,
    OperatorConversationListResponse,
    OperatorConversationOwnershipResponse,
    OperatorConversationTimelineResponse,
    OperatorHumanOwnerRef,
    OperatorMetricsResponse,
    OperatorOwnershipConversationRead,
    OperatorOwnershipErrorResponse,
    OperatorOwnershipInterventionRead,
    OperatorReleaseRequest,
    OperatorTakeoverRequest,
    OperatorTimelineEventRead,
)
from app.services.conversations.human_ownership import (
    ActionRequiresHumanReview,
    ConversationNotFound,
    HumanClaimConflict,
    HumanOwnershipResult,
    HumanReleaseConflict,
    release_conversation,
    takeover_conversation,
)

router = APIRouter(prefix="/api/v1/ops", tags=["operations"])
_require_brand_read = require_operator_permission(OperatorPermission.BRAND_READ)
_require_conversation_read = require_operator_permission(OperatorPermission.CONVERSATION_READ)
_require_takeover = require_operator_permission(OperatorPermission.CONVERSATION_TAKEOVER)
_require_release = require_operator_permission(OperatorPermission.CONVERSATION_RELEASE)


def _request_id(request: Request) -> str:
    return str(request.state.request_id)


def _correlation_uuid(request: Request) -> UUID:
    try:
        return UUID(_request_id(request))
    except (TypeError, ValueError):
        return uuid4()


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
        operation_value
        not in {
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
    operation_updated_at = intervention.created_at if is_takeover else intervention.resolved_at
    if operation_updated_at is None:
        return _error_response(
            request,
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="IDEMPOTENCY_REPLAY_UNAVAILABLE",
            message="The saved operation timestamp is temporarily unavailable.",
            retryable=True,
        )
    released_at = None if is_takeover else intervention.resolved_at
    human_owner = (
        OperatorHumanOwnerRef(operator_ref="current_operator") if human_owned_value else None
    )

    return OperatorConversationOwnershipResponse(
        conversation=OperatorOwnershipConversationRead(
            id=UUID(conversation_id_value),
            status=status_value,
            human_owner=human_owner,
            updated_at=operation_updated_at,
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
    except OperatorIdempotencyStateError:
        return _error_response(
            request,
            http_status=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="IDEMPOTENCY_UNAVAILABLE",
            message="Operator request idempotency is temporarily unavailable.",
            retryable=True,
        )
    except OperatorIdempotencyError:
        return _error_response(
            request,
            http_status=status.HTTP_400_BAD_REQUEST,
            code="INVALID_REQUEST",
            message="The idempotency request is invalid.",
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


_DETAIL_CURSOR_MAX_LENGTH = 512
_DETAIL_MESSAGE_TEXT_MAX_LENGTH = 4_000
_DETAIL_MAX_ACTIONS = 25
_DETAIL_CODE_PATTERN = re.compile(r"^[A-Z0-9_]{1,80}$")
_DETAIL_VALIDATION_PATTERN = re.compile(r"^[A-Z0-9_]{1,40}$")
_DETAIL_REATTEMPT_SLOTS = frozenset({"morning", "afternoon", "evening"})
_DETAIL_SUPPORTED_LANGUAGES = frozenset({"en", "hi", "hinglish", "ta"})
_DETAIL_SUPPORTED_SCRIPTS = frozenset({"LATIN", "DEVANAGARI", "TAMIL", "MIXED", "UNKNOWN"})
_DETAIL_SUPPORTED_CHANNELS = frozenset({"WHATSAPP", "SMS", "WEB", "WEB_CHAT", "SYSTEM"})
_DETAIL_ACTION_REASON_CODES = frozenset(
    {
        "TmsWriteRejected",
        "ProviderOutcomeUnknown",
        "PROVIDER_CORRELATION_UNAVAILABLE",
        "MISSING_DISPATCH_EVIDENCE",
        "DISPATCH_BLOCKED_OR_PREPARATION_FAILED",
        "EXPIRED_LEASE_RESULT_UNRESOLVED",
        "EXPIRED_LEASE_WITHOUT_RESULT",
        "ACTION_VERSION_CHANGED_DURING_DISPATCH",
    }
)


def _encode_detail_message_cursor(
    tenant_id: UUID,
    conversation_id: UUID,
    created_at: datetime,
    message_id: UUID,
) -> str:
    if created_at.tzinfo is None or created_at.utcoffset() is None:
        raise ValueError("message cursor timestamps must be timezone-aware")
    payload = {
        "v": 1,
        "tenant_id": str(tenant_id),
        "conversation_id": str(conversation_id),
        "sort": "created_at_desc_id_desc",
        "created_at": created_at.isoformat(timespec="microseconds"),
        "message_id": str(message_id),
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("ascii")
    )
    return encoded.decode("ascii").rstrip("=")


def _decode_detail_message_cursor(
    cursor: str,
    tenant_id: UUID,
    conversation_id: UUID,
) -> tuple[datetime, UUID]:
    if not cursor or len(cursor) > _DETAIL_CURSOR_MAX_LENGTH:
        raise ValueError("invalid cursor length")
    if re.fullmatch(r"[A-Za-z0-9_-]+", cursor) is None:
        raise ValueError("invalid cursor encoding")
    try:
        decoded = base64.b64decode(
            cursor + ("=" * (-len(cursor) % 4)),
            altchars=b"-_",
            validate=True,
        )
        if base64.urlsafe_b64encode(decoded).decode("ascii").rstrip("=") != cursor:
            raise ValueError("non-canonical cursor encoding")
        payload = json.loads(decoded.decode("ascii"))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid cursor payload") from exc
    if not isinstance(payload, dict) or set(payload) != {
        "v",
        "tenant_id",
        "conversation_id",
        "sort",
        "created_at",
        "message_id",
    }:
        raise ValueError("invalid cursor fields")
    if (
        type(payload["v"]) is not int
        or payload["v"] != 1
        or payload["tenant_id"] != str(tenant_id)
        or payload["conversation_id"] != str(conversation_id)
        or payload["sort"] != "created_at_desc_id_desc"
    ):
        raise ValueError("cursor scope mismatch")
    if not isinstance(payload["created_at"], str) or not isinstance(payload["message_id"], str):
        raise ValueError("invalid cursor values")
    try:
        created_at = datetime.fromisoformat(payload["created_at"])
        message_id = UUID(payload["message_id"])
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid cursor values") from exc
    if created_at.tzinfo is None or created_at.utcoffset() is None:
        raise ValueError("cursor timestamp must include a timezone")
    if str(message_id) != payload["message_id"]:
        raise ValueError("cursor UUID is not canonical")
    return created_at, message_id


def _safe_detail_code(value: object, *, max_length: int = 80) -> str | None:
    if not isinstance(value, str) or len(value) > max_length:
        return None
    return value if _DETAIL_CODE_PATTERN.fullmatch(value) else None


def _safe_detail_language(value: object) -> str | None:
    return value if isinstance(value, str) and value in _DETAIL_SUPPORTED_LANGUAGES else None


def _safe_detail_script(value: object) -> str | None:
    return value if isinstance(value, str) and value in _DETAIL_SUPPORTED_SCRIPTS else None


def _safe_detail_channel(value: object) -> str:
    if not isinstance(value, str):
        return "UNAVAILABLE"
    normalized = value.upper()
    return normalized if normalized in _DETAIL_SUPPORTED_CHANNELS else "UNAVAILABLE"


def _safe_detail_outcome_fields(
    action_type: ActionType,
    outcome_date: object,
    outcome_slot: object,
) -> dict[str, str]:
    """Expose only the contract-approved, low-risk reattempt fields."""

    if action_type is not ActionType.REATTEMPT:
        return {}
    fields: dict[str, str] = {}
    if isinstance(outcome_date, str):
        try:
            parsed_date = date.fromisoformat(outcome_date)
        except ValueError:
            parsed_date = None
        if parsed_date is not None and parsed_date.isoformat() == outcome_date:
            fields["date"] = outcome_date
    if isinstance(outcome_slot, str) and outcome_slot in _DETAIL_REATTEMPT_SLOTS:
        fields["slot"] = outcome_slot
    return fields


def _detail_message_read(row: object) -> OperatorConversationDetailMessageRead:
    redacted_body = row.safe_body_redacted
    if not row.pii_scrubbed:
        text_value = None
        redaction_state = "SCRUB_NOT_CONFIRMED"
    elif redacted_body is None:
        text_value = None
        redaction_state = "BODY_UNAVAILABLE"
    else:
        text_value = redacted_body[:_DETAIL_MESSAGE_TEXT_MAX_LENGTH]
        redaction_state = "PII_SCRUBBED"
    return OperatorConversationDetailMessageRead(
        id=row.id,
        direction=row.direction,
        channel=_safe_detail_channel(row.channel),
        text=text_value,
        redaction_state=redaction_state,
        text_truncated=(
            redaction_state == "PII_SCRUBBED"
            and len(redacted_body) > _DETAIL_MESSAGE_TEXT_MAX_LENGTH
        ),
        language=_safe_detail_language(row.language),
        processing_state="UNAVAILABLE",
        created_at=row.created_at,
    )


_LIST_CURSOR_MAX_LENGTH = 512


def _escape_like_pattern(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _encode_list_cursor(
    tenant_id: UUID,
    activity_at: datetime,
    conversation_id: UUID,
) -> str:
    if activity_at.tzinfo is None or activity_at.utcoffset() is None:
        raise ValueError("list cursor timestamps must be timezone-aware")
    payload = {
        "v": 1,
        "tenant_id": str(tenant_id),
        "sort": "activity_desc_id_desc",
        "activity_at": activity_at.isoformat(timespec="microseconds"),
        "conversation_id": str(conversation_id),
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("ascii")
    )
    return encoded.decode("ascii").rstrip("=")


def _decode_list_cursor(cursor: str, tenant_id: UUID) -> tuple[datetime, UUID]:
    if not cursor or len(cursor) > _LIST_CURSOR_MAX_LENGTH:
        raise ValueError("invalid cursor length")
    if re.fullmatch(r"[A-Za-z0-9_-]+", cursor) is None:
        raise ValueError("invalid cursor encoding")
    try:
        decoded = base64.b64decode(
            cursor + ("=" * (-len(cursor) % 4)),
            altchars=b"-_",
            validate=True,
        )
        if base64.urlsafe_b64encode(decoded).decode("ascii").rstrip("=") != cursor:
            raise ValueError("non-canonical cursor encoding")
        payload = json.loads(decoded.decode("ascii"))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid cursor payload") from exc
    if not isinstance(payload, dict) or set(payload) != {
        "v",
        "tenant_id",
        "sort",
        "activity_at",
        "conversation_id",
    }:
        raise ValueError("invalid cursor fields")
    if (
        type(payload["v"]) is not int
        or payload["v"] != 1
        or payload["tenant_id"] != str(tenant_id)
        or payload["sort"] != "activity_desc_id_desc"
    ):
        raise ValueError("cursor scope mismatch")
    if not isinstance(payload["activity_at"], str) or not isinstance(
        payload["conversation_id"], str
    ):
        raise ValueError("invalid cursor values")
    try:
        activity_at = datetime.fromisoformat(payload["activity_at"])
        conversation_id = UUID(payload["conversation_id"])
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid cursor values") from exc
    if activity_at.tzinfo is None or activity_at.utcoffset() is None:
        raise ValueError("cursor timestamp must include a timezone")
    if str(conversation_id) != payload["conversation_id"]:
        raise ValueError("cursor UUID is not canonical")
    return activity_at, conversation_id


@router.get(
    "/conversations",
    response_model=OperatorConversationListResponse,
    responses={
        400: {"description": "Malformed pagination cursor or parameters"},
        403: {"description": "Operator lacks conversation:read"},
    },
)
def list_operator_conversations(
    request: Request,
    status_filter: ConversationStatus | None = Query(default=None, alias="status"),
    owner: Literal["ALL", "ASSIGNED", "UNASSIGNED"] = Query(default="ALL"),
    query: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=_LIST_CURSOR_MAX_LENGTH),
    offset: int = Query(default=0, ge=0, le=10_000),
    principal: OperatorPrincipal = Depends(_require_conversation_read),
    session: Session = Depends(get_operator_session),
) -> OperatorConversationListResponse:
    """List tenant-scoped conversations with filtering and cursor/offset pagination."""

    if cursor is not None and offset > 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either cursor or offset, not both.",
        )

    cursor_values: tuple[datetime, UUID] | None = None
    if cursor is not None:
        try:
            cursor_values = _decode_list_cursor(cursor, principal.tenant_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid pagination cursor.",
            ) from exc

    activity_expr = func.coalesce(Conversation.last_message_at, Conversation.started_at)
    statement = (
        select(
            Conversation.id,
            Conversation.status,
            Conversation.language,
            Conversation.script,
            Conversation.started_at,
            Conversation.last_message_at,
            Conversation.updated_at,
            NdrEvent.reason_code,
            Shipment.tms_status,
            Shipment.last_tms_sync_at,
            Shipment.payment_mode,
            activity_expr.label("activity_at"),
            case(
                (Conversation.human_owner_id.is_(None), None),
                (Conversation.human_owner_id == principal.subject, "current_operator"),
                else_="assigned_operator",
            ).label("operator_ref"),
        )
        .join(
            Shipment,
            and_(
                Shipment.id == Conversation.shipment_id,
                Shipment.tenant_id == principal.tenant_id,
            ),
        )
        .join(
            NdrEvent,
            and_(
                NdrEvent.id == Conversation.ndr_event_id,
                NdrEvent.tenant_id == principal.tenant_id,
            ),
        )
        .where(Conversation.tenant_id == principal.tenant_id)
    )

    if status_filter is not None:
        statement = statement.where(Conversation.status == status_filter.value)
    if owner == "ASSIGNED":
        statement = statement.where(Conversation.human_owner_id.is_not(None))
    elif owner == "UNASSIGNED":
        statement = statement.where(Conversation.human_owner_id.is_(None))

    if query is not None:
        cleaned = query.strip()
        if cleaned:
            pattern = f"%{_escape_like_pattern(cleaned)}%"
            statement = statement.where(
                or_(
                    cast(Conversation.id, String).ilike(pattern, escape="\\"),
                    NdrEvent.reason_code.ilike(pattern, escape="\\"),
                    and_(
                        Shipment.last_tms_sync_at.is_not(None),
                        Shipment.tms_status.ilike(pattern, escape="\\"),
                    ),
                    Shipment.payment_mode.ilike(pattern, escape="\\"),
                )
            )

    if cursor_values is not None:
        cursor_activity_at, cursor_id = cursor_values
        statement = statement.where(
            or_(
                activity_expr < cursor_activity_at,
                and_(
                    activity_expr == cursor_activity_at,
                    Conversation.id < cursor_id,
                ),
            )
        )

    statement = statement.order_by(activity_expr.desc(), Conversation.id.desc())
    if offset > 0:
        statement = statement.offset(offset)
    rows = session.execute(statement.limit(limit + 1)).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    next_cursor = (
        _encode_list_cursor(
            principal.tenant_id,
            page_rows[-1].activity_at,
            page_rows[-1].id,
        )
        if has_more and page_rows and offset == 0
        else None
    )

    items = [
        OperatorConversationListItemRead(
            id=row.id,
            status=ConversationStatus(row.status),
            language=_safe_detail_language(row.language),
            script=_safe_detail_script(row.script),
            ndr_reason_code=_safe_detail_code(row.reason_code) or "UNAVAILABLE",
            tms_status=(
                _safe_detail_code(row.tms_status) if row.last_tms_sync_at is not None else None
            ),
            payment_mode=(
                row.payment_mode
                if row.payment_mode in {"COD", "PREPAID", "PREPAID_PENDING"}
                else None
            ),
            human_owner=(
                OperatorHumanOwnerRef(operator_ref=row.operator_ref)
                if row.operator_ref in {"current_operator", "assigned_operator"}
                else None
            ),
            started_at=row.started_at,
            last_message_at=row.last_message_at,
            updated_at=row.updated_at,
        )
        for row in page_rows
    ]
    return OperatorConversationListResponse(
        items=items,
        limit=limit,
        next_cursor=next_cursor,
        has_more=has_more,
        request_id=_request_id(request),
    )


@router.get(
    "/metrics",
    response_model=OperatorMetricsResponse,
    responses={
        403: {"description": "Operator lacks conversation:read"},
    },
)
def get_operator_metrics(
    request: Request,
    principal: OperatorPrincipal = Depends(_require_conversation_read),
    session: Session = Depends(get_operator_session),
) -> OperatorMetricsResponse:
    """Return real tenant-scoped operational counts without inventing unavailable metrics."""

    tenant_id = principal.tenant_id
    total_conversations = (
        session.scalar(
            select(func.count(Conversation.id)).where(Conversation.tenant_id == tenant_id)
        )
        or 0
    )

    displayed_message_ids = select(Message.conversation_id).where(
        Message.tenant_id == tenant_id,
        Message.direction == "OUTBOUND",
        Message.display_state == "DISPLAYED",
    )
    contacted_event_ids = select(ShipmentTimelineEvent.conversation_id).where(
        ShipmentTimelineEvent.tenant_id == tenant_id,
        ShipmentTimelineEvent.conversation_id.is_not(None),
        ShipmentTimelineEvent.source == "RELAYX",
        ShipmentTimelineEvent.event_type.in_(
            ("CUSTOMER_MESSAGE_DELIVERED", "OUTBOUND_MESSAGE_DELIVERED")
        ),
    )
    contacted = (
        session.scalar(
            select(func.count(Conversation.id)).where(
                Conversation.tenant_id == tenant_id,
                or_(
                    Conversation.id.in_(displayed_message_ids),
                    Conversation.id.in_(contacted_event_ids),
                ),
            )
        )
        or 0
    )

    resolved_event_ids = select(ShipmentTimelineEvent.conversation_id).where(
        ShipmentTimelineEvent.tenant_id == tenant_id,
        ShipmentTimelineEvent.conversation_id.is_not(None),
        ShipmentTimelineEvent.source == "TMS",
        ShipmentTimelineEvent.event_type == "FINAL_OUTCOME_CONFIRMED",
    )
    resolved = (
        session.scalar(
            select(func.count(Conversation.id)).where(
                Conversation.tenant_id == tenant_id,
                or_(
                    Conversation.status == ConversationStatus.RESOLVED.value,
                    Conversation.id.in_(resolved_event_ids),
                ),
            )
        )
        or 0
    )

    rescued_event_ids = select(ShipmentTimelineEvent.conversation_id).where(
        ShipmentTimelineEvent.tenant_id == tenant_id,
        ShipmentTimelineEvent.conversation_id.is_not(None),
        ShipmentTimelineEvent.source == "TMS",
        ShipmentTimelineEvent.event_type.in_(("SHIPMENT_DELIVERED", "DELIVERY_CONFIRMED")),
    )
    rescued = (
        session.scalar(
            select(func.count(Conversation.id)).where(
                Conversation.tenant_id == tenant_id,
                Conversation.id.in_(rescued_event_ids),
            )
        )
        or 0
    )

    resolved_times = session.execute(
        select(Conversation.started_at, Conversation.closed_at).where(
            Conversation.tenant_id == tenant_id,
            Conversation.status == ConversationStatus.RESOLVED.value,
            Conversation.closed_at.is_not(None),
        )
    ).all()
    durations = [
        (closed_at - started_at).total_seconds()
        for started_at, closed_at in resolved_times
        if closed_at is not None and closed_at >= started_at
    ]
    median_time_to_resolve_seconds = float(median(durations)) if durations else None

    return OperatorMetricsResponse(
        total_conversations=int(total_conversations),
        contacted=int(contacted),
        resolved=int(resolved),
        rescued=int(rescued),
        median_time_to_resolve_seconds=median_time_to_resolve_seconds,
        cost_per_rescued_inr=None,
        request_id=_request_id(request),
    )


@router.get(
    "/conversations/{conversation_id}",
    response_model=OperatorConversationDetailResponse,
    responses={
        400: {"description": "Malformed message cursor"},
        403: {"description": "Operator lacks conversation:read"},
        404: {"description": "Conversation not found"},
    },
)
def get_operator_conversation_detail(
    conversation_id: UUID,
    request: Request,
    message_limit: int = Query(default=50, ge=1, le=100),
    message_cursor: str | None = Query(default=None, max_length=_DETAIL_CURSOR_MAX_LENGTH),
    principal: OperatorPrincipal = Depends(_require_conversation_read),
    session: Session = Depends(get_operator_session),
) -> OperatorConversationDetailResponse:
    """Return a bounded, redacted operator detail view within the verified tenant."""

    cursor_values: tuple[datetime, UUID] | None = None
    if message_cursor is not None:
        try:
            cursor_values = _decode_detail_message_cursor(
                message_cursor, principal.tenant_id, conversation_id
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid message cursor.",
            ) from exc

    conversation_row = session.execute(
        select(
            Conversation.id,
            Conversation.shipment_id,
            Conversation.ndr_event_id,
            Conversation.status,
            Conversation.language,
            Conversation.script,
            Conversation.started_at,
            Conversation.last_message_at,
            Conversation.closed_at,
            Conversation.reminder_count,
            Conversation.updated_at,
            case(
                (Conversation.human_owner_id.is_(None), None),
                (Conversation.human_owner_id == principal.subject, "current_operator"),
                else_="assigned_operator",
            ).label("operator_ref"),
        ).where(
            Conversation.id == conversation_id,
            Conversation.tenant_id == principal.tenant_id,
        )
    ).one_or_none()
    if conversation_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    shipment_row = session.execute(
        select(
            Shipment.tms_status,
            Shipment.last_tms_sync_at,
            Shipment.payment_mode,
        ).where(
            Shipment.id == conversation_row.shipment_id,
            Shipment.tenant_id == principal.tenant_id,
        )
    ).one_or_none()
    ndr_row = session.execute(
        select(
            NdrEvent.reason_code,
            NdrEvent.attempt_no,
            NdrEvent.attempted_at,
            NdrEvent.occurred_at,
        ).where(
            NdrEvent.id == conversation_row.ndr_event_id,
            NdrEvent.tenant_id == principal.tenant_id,
        )
    ).one_or_none()
    if shipment_row is None or ndr_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    intervention_status = session.scalar(
        select(HumanIntervention.status)
        .where(
            HumanIntervention.tenant_id == principal.tenant_id,
            HumanIntervention.conversation_id == conversation_id,
        )
        .order_by(HumanIntervention.created_at.desc(), HumanIntervention.id.desc())
        .limit(1)
    )
    if intervention_status not in {"ACTIVE", "RELEASED"}:
        intervention_status = None

    outcome_row = session.execute(
        select(
            ConversationOutcome.action_type,
            ConversationOutcome.validation_status,
            ConversationOutcome.confidence,
            ConversationOutcome.structured_payload_redacted["date"]
            .as_string()
            .label("outcome_date"),
            ConversationOutcome.structured_payload_redacted["slot"]
            .as_string()
            .label("outcome_slot"),
        )
        .where(
            ConversationOutcome.tenant_id == principal.tenant_id,
            ConversationOutcome.conversation_id == conversation_id,
        )
        .order_by(ConversationOutcome.created_at.desc(), ConversationOutcome.id.desc())
        .limit(1)
    ).one_or_none()

    action_rows = session.execute(
        select(
            Action.id,
            Action.action_type,
            Action.status,
            Action.confirmed_at,
            case(
                (Action.last_error_class.in_(_DETAIL_ACTION_REASON_CODES), Action.last_error_class),
                else_=None,
            ).label("safe_reason_code"),
        )
        .where(
            Action.tenant_id == principal.tenant_id,
            Action.conversation_id == conversation_id,
        )
        .order_by(Action.created_at.desc(), Action.id.desc())
        .limit(_DETAIL_MAX_ACTIONS + 1)
    ).all()
    actions_truncated = len(action_rows) > _DETAIL_MAX_ACTIONS
    action_reads = [
        OperatorConversationDetailActionRead(
            id=row.id,
            type=ActionType(row.action_type),
            status=ActionStatus(row.status),
            accepted_at=(
                row.confirmed_at
                if row.status == ActionStatus.ACCEPTED.value and row.confirmed_at is not None
                else None
            ),
            reason_code=row.safe_reason_code,
        )
        for row in action_rows[:_DETAIL_MAX_ACTIONS]
    ]

    message_statement = select(
        Message.id,
        Message.direction,
        Message.channel,
        case(
            (Message.pii_scrubbed.is_(True), Message.body_redacted),
            else_=None,
        ).label("safe_body_redacted"),
        Message.pii_scrubbed,
        Message.language,
        Message.created_at,
    ).where(
        Message.tenant_id == principal.tenant_id,
        Message.conversation_id == conversation_id,
    )
    if cursor_values is not None:
        cursor_created_at, cursor_message_id = cursor_values
        message_statement = message_statement.where(
            or_(
                Message.created_at < cursor_created_at,
                and_(
                    Message.created_at == cursor_created_at,
                    Message.id < cursor_message_id,
                ),
            )
        )
    message_rows = session.execute(
        message_statement.order_by(Message.created_at.desc(), Message.id.desc()).limit(
            message_limit + 1
        )
    ).all()
    has_more_messages = len(message_rows) > message_limit
    page_rows = message_rows[:message_limit]
    next_cursor = (
        _encode_detail_message_cursor(
            principal.tenant_id,
            conversation_id,
            page_rows[-1].created_at,
            page_rows[-1].id,
        )
        if has_more_messages and page_rows
        else None
    )
    message_page = OperatorConversationDetailMessagePage(
        items=[_detail_message_read(row) for row in reversed(page_rows)],
        limit=message_limit,
        next_cursor=next_cursor,
        has_more=has_more_messages,
    )

    latest_outcome = None
    if outcome_row is not None:
        try:
            action_type = ActionType(outcome_row.action_type)
        except ValueError:
            action_type = None
        if action_type is not None:
            validation_status = (
                _safe_detail_code(
                    outcome_row.validation_status,
                    max_length=40,
                )
                or "UNAVAILABLE"
            )
            latest_outcome = OperatorConversationDetailOutcomeRead(
                action_type=action_type,
                validation_status=validation_status,
                confidence=(
                    float(outcome_row.confidence) if outcome_row.confidence is not None else None
                ),
                fields=_safe_detail_outcome_fields(
                    action_type,
                    outcome_row.outcome_date,
                    outcome_row.outcome_slot,
                ),
            )

    tms_status_as_of = shipment_row.last_tms_sync_at
    tms_status = (
        _safe_detail_code(shipment_row.tms_status) if tms_status_as_of is not None else None
    )
    payment_mode = (
        shipment_row.payment_mode
        if shipment_row.payment_mode in {"COD", "PREPAID", "PREPAID_PENDING"}
        else None
    )
    ndr_reason_code = _safe_detail_code(ndr_row.reason_code) or "UNAVAILABLE"
    human_owner = (
        OperatorHumanOwnerRef(operator_ref=conversation_row.operator_ref)
        if conversation_row.operator_ref in {"current_operator", "assigned_operator"}
        else None
    )

    return OperatorConversationDetailResponse(
        conversation=OperatorConversationDetailConversationRead(
            id=conversation_row.id,
            status=ConversationStatus(conversation_row.status),
            language=_safe_detail_language(conversation_row.language),
            script=_safe_detail_script(conversation_row.script),
            started_at=conversation_row.started_at,
            last_message_at=conversation_row.last_message_at,
            closed_at=conversation_row.closed_at,
            reminder_count=conversation_row.reminder_count,
            updated_at=conversation_row.updated_at,
            human_owner=human_owner,
            intervention_status=intervention_status,
        ),
        shipment=OperatorConversationDetailShipmentRead(
            masked_awb=None,
            awb_display_state="UNAVAILABLE",
            tms_status=tms_status,
            tms_status_state=(
                "LAST_RECORDED_SNAPSHOT" if tms_status is not None else "UNAVAILABLE"
            ),
            tms_status_as_of=tms_status_as_of if tms_status is not None else None,
            payment_mode=payment_mode,
        ),
        ndr=OperatorConversationDetailNdrRead(
            reason_code=ndr_reason_code,
            attempt_no=ndr_row.attempt_no,
            attempted_at=ndr_row.attempted_at,
            occurred_at=ndr_row.occurred_at,
            courier_remark_redacted=None,
        ),
        messages=message_page,
        latest_outcome=latest_outcome,
        actions=action_reads,
        actions_truncated=actions_truncated,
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
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    principal: OperatorPrincipal = Depends(_require_takeover),
    session: Session = Depends(get_operator_session),
) -> OperatorConversationOwnershipResponse | JSONResponse:
    """Atomically claim a conversation and persist its complete replay result."""

    reason = body.reason.value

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
    idempotency_key: str = Header(..., alias="Idempotency-Key"),
    principal: OperatorPrincipal = Depends(_require_release),
    session: Session = Depends(get_operator_session),
) -> OperatorConversationOwnershipResponse | JSONResponse:
    """Explicitly return an owned conversation to automation with durable replay."""

    reason = body.reason.value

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


_TIMELINE_CURSOR_MAX_LENGTH = 512
_TIMELINE_PROGRESS_LABELS = {
    "CONTACTED": "Contacted",
    "RECOVERY_SECURED": "Recovery secured",
    "RESOLVED": "Resolved",
    "RESCUED": "Rescued",
    "NOT_YET_KNOWN": "Not yet known",
}
_TIMELINE_DETAIL_KEYS = frozenset(
    {
        "action_type",
        "action_status",
        "attempt_no",
        "provider_status",
        "next_attempt_date",
        "next_attempt_slot",
        "reason_code",
        "delivery_status",
        "shipment_status",
    }
)


def _encode_timeline_cursor(
    tenant_id: UUID,
    conversation_id: UUID,
    occurred_at: datetime,
    event_id: UUID,
) -> str:
    if occurred_at.tzinfo is None or occurred_at.utcoffset() is None:
        raise ValueError("timeline cursor timestamps must be timezone-aware")
    payload = {
        "v": 1,
        "tenant_id": str(tenant_id),
        "conversation_id": str(conversation_id),
        "sort": "occurred_at_desc_id_desc",
        "occurred_at": occurred_at.isoformat(timespec="microseconds"),
        "event_id": str(event_id),
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("ascii")
    )
    return encoded.decode("ascii").rstrip("=")


def _decode_timeline_cursor(
    cursor: str,
    tenant_id: UUID,
    conversation_id: UUID,
) -> tuple[datetime, UUID]:
    if not cursor or len(cursor) > _TIMELINE_CURSOR_MAX_LENGTH:
        raise ValueError("invalid cursor length")
    if re.fullmatch(r"[A-Za-z0-9_-]+", cursor) is None:
        raise ValueError("invalid cursor encoding")
    try:
        decoded = base64.b64decode(
            cursor + ("=" * (-len(cursor) % 4)),
            altchars=b"-_",
            validate=True,
        )
        if base64.urlsafe_b64encode(decoded).decode("ascii").rstrip("=") != cursor:
            raise ValueError("non-canonical cursor encoding")
        payload = json.loads(decoded.decode("ascii"))
    except (binascii.Error, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("invalid cursor payload") from exc
    if not isinstance(payload, dict) or set(payload) != {
        "v",
        "tenant_id",
        "conversation_id",
        "sort",
        "occurred_at",
        "event_id",
    }:
        raise ValueError("invalid cursor fields")
    if (
        type(payload["v"]) is not int
        or payload["v"] != 1
        or payload["tenant_id"] != str(tenant_id)
        or payload["conversation_id"] != str(conversation_id)
        or payload["sort"] != "occurred_at_desc_id_desc"
    ):
        raise ValueError("cursor scope mismatch")
    if not isinstance(payload["occurred_at"], str) or not isinstance(payload["event_id"], str):
        raise ValueError("invalid cursor values")
    try:
        occurred_at = datetime.fromisoformat(payload["occurred_at"])
        event_id = UUID(payload["event_id"])
    except (TypeError, ValueError) as exc:
        raise ValueError("invalid cursor values") from exc
    if occurred_at.tzinfo is None or occurred_at.utcoffset() is None:
        raise ValueError("cursor timestamp must include a timezone")
    if str(event_id) != payload["event_id"]:
        raise ValueError("cursor UUID is not canonical")
    return occurred_at, event_id


def _safe_timeline_details(value: object) -> dict[str, str | int]:
    if not isinstance(value, dict):
        return {}
    safe: dict[str, str | int] = {}
    for key, item in value.items():
        if key not in _TIMELINE_DETAIL_KEYS:
            continue
        if key == "attempt_no":
            if isinstance(item, int) and not isinstance(item, bool) and 0 <= item <= 1000:
                safe[key] = item
            continue
        if key == "next_attempt_slot":
            if isinstance(item, str) and item in _DETAIL_REATTEMPT_SLOTS:
                safe[key] = item
            continue
        if key == "next_attempt_date":
            if isinstance(item, str):
                try:
                    parsed = date.fromisoformat(item)
                except ValueError:
                    continue
                if parsed.isoformat() == item:
                    safe[key] = item
            continue
        if isinstance(item, str) and _DETAIL_CODE_PATTERN.fullmatch(item):
            safe[key] = item
    return safe


def _timeline_title(event_type: str, details: dict[str, str | int]) -> str:
    if event_type == "ACTION_ENQUEUED" and details.get("action_type") == "REATTEMPT":
        return "Reattempt requested"
    titles = {
        "REATTEMPT_ACCEPTED": "Recovery secured",
        "REATTEMPT_REJECTED": "Reattempt not accepted",
        "REATTEMPT_OUTCOME_UNKNOWN": "Reattempt status not yet known",
        "REATTEMPT_HUMAN_REVIEW": "Reattempt needs review",
        "CUSTOMER_MESSAGE_DELIVERED": "Contacted",
        "OUTBOUND_MESSAGE_DELIVERED": "Contacted",
        "FINAL_OUTCOME_CONFIRMED": "Resolved",
        "SHIPMENT_DELIVERED": "Rescued",
        "DELIVERY_CONFIRMED": "Rescued",
    }
    return titles.get(event_type, "Activity recorded")


def _audit_timeline_details(before: object, after: object) -> dict[str, str | int]:
    safe: dict[str, str | int] = {}
    for source, key in ((before, "before_status"), (after, "after_status")):
        if not isinstance(source, dict):
            continue
        value = source.get("status")
        if isinstance(value, str) and _DETAIL_CODE_PATTERN.fullmatch(value):
            safe[key] = value
    return safe


@router.get(
    "/conversations/{conversation_id}/timeline",
    response_model=OperatorConversationTimelineResponse,
    responses={
        400: {"description": "Malformed timeline cursor"},
        403: {"description": "Operator lacks conversation:read"},
        404: {"description": "Conversation not found"},
    },
)
def get_operator_conversation_timeline(
    conversation_id: UUID,
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    cursor: str | None = Query(default=None, max_length=_TIMELINE_CURSOR_MAX_LENGTH),
    principal: OperatorPrincipal = Depends(_require_conversation_read),
    session: Session = Depends(get_operator_session),
) -> OperatorConversationTimelineResponse:
    """Return a tenant-scoped event timeline; audit rows require audit:read."""

    cursor_values: tuple[datetime, UUID] | None = None
    if cursor is not None:
        try:
            cursor_values = _decode_timeline_cursor(cursor, principal.tenant_id, conversation_id)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid timeline cursor.",
            ) from exc

    conversation = session.execute(
        select(Conversation.id, Conversation.shipment_id, Conversation.status).where(
            Conversation.id == conversation_id,
            Conversation.tenant_id == principal.tenant_id,
        )
    ).one_or_none()
    if conversation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )

    timeline_statement = select(
        ShipmentTimelineEvent.id,
        ShipmentTimelineEvent.source,
        ShipmentTimelineEvent.event_type,
        ShipmentTimelineEvent.action_id,
        ShipmentTimelineEvent.occurred_at,
        ShipmentTimelineEvent.created_at.label("observed_at"),
        ShipmentTimelineEvent.detail_redacted,
    ).where(
        ShipmentTimelineEvent.tenant_id == principal.tenant_id,
        ShipmentTimelineEvent.shipment_id == conversation.shipment_id,
        ShipmentTimelineEvent.conversation_id == conversation_id,
    )
    if cursor_values is not None:
        cursor_time, cursor_id = cursor_values
        timeline_statement = timeline_statement.where(
            or_(
                ShipmentTimelineEvent.occurred_at < cursor_time,
                and_(
                    ShipmentTimelineEvent.occurred_at == cursor_time,
                    ShipmentTimelineEvent.id < cursor_id,
                ),
            )
        )
    timeline_rows = session.execute(
        timeline_statement.order_by(
            ShipmentTimelineEvent.occurred_at.desc(),
            ShipmentTimelineEvent.id.desc(),
        ).limit(limit + 1)
    ).all()

    audit_rows = []
    if OperatorPermission.AUDIT_READ in principal.permissions:
        action_ids = select(Action.id).where(
            Action.tenant_id == principal.tenant_id,
            Action.conversation_id == conversation_id,
        )
        audit_statement = select(
            AuditEvent.id,
            AuditEvent.event_type,
            AuditEvent.entity_type,
            AuditEvent.entity_id,
            AuditEvent.created_at.label("occurred_at"),
            AuditEvent.created_at.label("observed_at"),
            AuditEvent.before_redacted,
            AuditEvent.after_redacted,
        ).where(
            AuditEvent.tenant_id == principal.tenant_id,
            or_(
                and_(
                    AuditEvent.entity_type == "CONVERSATION",
                    AuditEvent.entity_id == conversation_id,
                ),
                and_(
                    AuditEvent.entity_type == "ACTION",
                    AuditEvent.entity_id.in_(action_ids),
                ),
            ),
        )
        if cursor_values is not None:
            cursor_time, cursor_id = cursor_values
            audit_statement = audit_statement.where(
                or_(
                    AuditEvent.created_at < cursor_time,
                    and_(
                        AuditEvent.created_at == cursor_time,
                        AuditEvent.id < cursor_id,
                    ),
                )
            )
        audit_rows = list(
            session.execute(
                audit_statement.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(
                    limit + 1
                )
            ).all()
        )

    combined: list[dict[str, object]] = []
    for row in timeline_rows:
        event_type = _safe_detail_code(row.event_type, max_length=100) or "UNAVAILABLE"
        details = _safe_timeline_details(row.detail_redacted)
        source = row.source if row.source in {"TMS", "RELAYX"} else "RELAYX"
        combined.append(
            {
                "id": row.id,
                "source": source,
                "event_type": event_type,
                "title": _timeline_title(event_type, details),
                "action_id": row.action_id,
                "occurred_at": row.occurred_at,
                "observed_at": row.observed_at,
                "details": details,
            }
        )
    for row in audit_rows:
        event_type = _safe_detail_code(row.event_type, max_length=100) or "UNAVAILABLE"
        details = _audit_timeline_details(row.before_redacted, row.after_redacted)
        combined.append(
            {
                "id": row.id,
                "source": "AUDIT",
                "event_type": event_type,
                "title": "Operator activity",
                "action_id": row.entity_id if row.entity_type == "ACTION" else None,
                "occurred_at": row.occurred_at,
                "observed_at": row.observed_at,
                "details": details,
            }
        )
    combined.sort(key=lambda item: (item["occurred_at"], str(item["id"])), reverse=True)
    has_more = len(combined) > limit
    page = combined[:limit]
    next_cursor = (
        _encode_timeline_cursor(
            principal.tenant_id,
            conversation_id,
            page[-1]["occurred_at"],
            page[-1]["id"],
        )
        if has_more and page
        else None
    )
    items = [OperatorTimelineEventRead.model_validate(item) for item in page]

    progress_events = session.execute(
        select(ShipmentTimelineEvent.source, ShipmentTimelineEvent.event_type).where(
            ShipmentTimelineEvent.tenant_id == principal.tenant_id,
            ShipmentTimelineEvent.shipment_id == conversation.shipment_id,
            ShipmentTimelineEvent.conversation_id == conversation_id,
            ShipmentTimelineEvent.event_type.in_(
                (
                    "CUSTOMER_MESSAGE_DELIVERED",
                    "OUTBOUND_MESSAGE_DELIVERED",
                    "REATTEMPT_ACCEPTED",
                    "FINAL_OUTCOME_CONFIRMED",
                    "SHIPMENT_DELIVERED",
                    "DELIVERY_CONFIRMED",
                )
            ),
        )
    ).all()
    delivered = any(
        source == "TMS" and event_type in {"SHIPMENT_DELIVERED", "DELIVERY_CONFIRMED"}
        for source, event_type in progress_events
    )
    resolved = any(
        source == "TMS" and event_type == "FINAL_OUTCOME_CONFIRMED"
        for source, event_type in progress_events
    )
    recovery_secured = any(
        source == "TMS" and event_type == "REATTEMPT_ACCEPTED"
        for source, event_type in progress_events
    )
    contacted = any(
        source == "RELAYX"
        and event_type in {"CUSTOMER_MESSAGE_DELIVERED", "OUTBOUND_MESSAGE_DELIVERED"}
        for source, event_type in progress_events
    )
    if delivered:
        progress_status = "RESCUED"
    elif resolved:
        progress_status = "RESOLVED"
    elif recovery_secured:
        progress_status = "RECOVERY_SECURED"
    elif contacted:
        progress_status = "CONTACTED"
    else:
        progress_status = "NOT_YET_KNOWN"

    return OperatorConversationTimelineResponse(
        conversation_id=conversation_id,
        progress_status=progress_status,
        progress_label=_TIMELINE_PROGRESS_LABELS[progress_status],
        items=items,
        limit=limit,
        next_cursor=next_cursor,
        has_more=has_more,
        request_id=_request_id(request),
    )
