"""Expired action permit recovery and unresolved-outcome escalation."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Action, ActionAttempt, ActionAttemptEvent, AuditEvent
from app.db.session import set_tenant_context
from app.domain.enums import ActionStatus
from app.services.actions.dispatcher import recover_expired_action_leases
from app.services.actions.state_machine import transition_action

SessionFactory = Callable[[], Session]


def recover_tenant_action_leases(
    session_factory: SessionFactory,
    tenant_id: UUID,
    *,
    batch_size: int = 50,
    now: datetime | None = None,
) -> int:
    """Reap expired permits in one short tenant-scoped transaction."""
    with session_factory() as session:
        with session.begin():
            set_tenant_context(session, tenant_id)
            return recover_expired_action_leases(
                session,
                tenant_id,
                batch_size=batch_size,
                now=now,
            )


def route_old_unknown_actions_to_human_review(
    session_factory: SessionFactory,
    tenant_id: UUID,
    *,
    minimum_age: timedelta = timedelta(minutes=2),
    batch_size: int = 50,
    now: datetime | None = None,
) -> int:
    """Move unresolved outcomes to the operator queue without inferring success/failure.

    The current read-only TMS contract has no correlated timeline lookup for
    every action type. When that evidence is unavailable, the only safe
    disposition is HUMAN_REVIEW; this function never authorizes a retry.
    """
    if minimum_age < timedelta(0):
        raise ValueError("minimum_age cannot be negative")
    if (
        isinstance(batch_size, bool)
        or not isinstance(batch_size, int)
        or not 1 <= batch_size <= 100
    ):
        raise ValueError("batch_size must be an integer between 1 and 100")
    with session_factory() as session:
        with session.begin():
            set_tenant_context(session, tenant_id)
            current_time = now or session.scalar(select(func.clock_timestamp()))
            if (
                not isinstance(current_time, datetime)
                or current_time.tzinfo is None
                or current_time.utcoffset() is None
            ):
                raise ValueError("now must be timezone-aware")
            cutoff = current_time - minimum_age
            rows = list(
                session.scalars(
                    select(Action)
                    .where(
                        Action.tenant_id == tenant_id,
                        Action.status == ActionStatus.UNKNOWN_OUTCOME.value,
                        Action.updated_at <= cutoff,
                    )
                    .order_by(Action.updated_at, Action.id)
                    .limit(batch_size)
                    .with_for_update(skip_locked=True)
                ).all()
            )
            for action in rows:
                transition_action(action.status, ActionStatus.HUMAN_REVIEW)
                action.status = ActionStatus.HUMAN_REVIEW.value
                action.last_error_class = "PROVIDER_CORRELATION_UNAVAILABLE"
                attempt_id = session.scalar(
                    select(ActionAttempt.id)
                    .where(
                        ActionAttempt.tenant_id == tenant_id,
                        ActionAttempt.action_id == action.id,
                    )
                    .order_by(ActionAttempt.attempt_no.desc())
                    .limit(1)
                )
                if attempt_id is not None:
                    session.add(
                        ActionAttemptEvent(
                            tenant_id=tenant_id,
                            attempt_id=attempt_id,
                            event_type="RECONCILIATION_RESULT",
                            evidence_redacted={
                                "result_status": ActionStatus.HUMAN_REVIEW.value,
                                "reason_code": "NO_CORRELATED_PROVIDER_READ_CONTRACT",
                            },
                        )
                    )
                session.add(
                    AuditEvent(
                        tenant_id=tenant_id,
                        actor_type="SYSTEM",
                        actor_id="action-reconciliation",
                        entity_type="ACTION",
                        entity_id=action.id,
                        event_type="ACTION_ROUTED_TO_HUMAN_REVIEW",
                        before_redacted={"status": ActionStatus.UNKNOWN_OUTCOME.value},
                        after_redacted={
                            "status": ActionStatus.HUMAN_REVIEW.value,
                            "reason_code": "NO_CORRELATED_PROVIDER_READ_CONTRACT",
                        },
                    )
                )
            session.flush()
            return len(rows)
