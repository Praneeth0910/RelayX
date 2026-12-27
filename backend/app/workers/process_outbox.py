"""One-shot action outbox worker.

The claim transaction is committed before executor invocation. There is no
network retry loop in this worker. Every provider call is made through the
separate guarded TmsWriteClient executor.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from app.db.models import Action
from app.db.session import set_tenant_context
from app.domain.enums import ActionStatus
from app.integrations.tms.errors import TmsWriteOutcomeUnknown, TmsWriteRejected
from app.services.actions.dispatcher import (
    ActionDispatchLease,
    ActionDispatchRun,
    ActionExecutionResult,
    ActionPreparationError,
    claim_next_action,
    record_action_outcome,
    validate_action_dispatch_lease,
)
from app.services.actions.write_controls import (
    WriteControlSnapshot,
    WriteDispatchBlocked,
)
from sqlalchemy import select
from sqlalchemy.orm import Session


class ActionExecutor(Protocol):
    def __call__(self, lease: ActionDispatchLease) -> ActionExecutionResult: ...


SessionFactory = Callable[[], Session]


def _is_verified_tms_executor(executor: ActionExecutor) -> bool:
    """Accept provider provenance only from the concrete, reviewed TMS adapter."""
    from app.services.actions.executor import TmsActionExecutor

    # Exact type comparison intentionally fails closed for mocks, wrappers and
    # alternate callables until they have their own reviewed receipt contract.
    return type(executor) is TmsActionExecutor


def dispatch_next_action(
    session_factory: SessionFactory,
    tenant_id: UUID,
    *,
    worker_id: str,
    controls: WriteControlSnapshot,
    executor: ActionExecutor,
    global_writes_enabled: bool,
    dry_run: bool,
    lease_ttl: timedelta = timedelta(seconds=30),
    outbox_id: UUID | None = None,
    now: datetime | None = None,
) -> ActionDispatchRun:
    """Claim, commit, execute once, then append and conditionally project result."""
    with session_factory() as session:
        with session.begin():
            set_tenant_context(session, tenant_id)
            claim = claim_next_action(
                session,
                tenant_id,
                worker_id=worker_id,
                controls=controls,
                global_writes_enabled=global_writes_enabled,
                dry_run=dry_run,
                lease_ttl=lease_ttl,
                outbox_id=outbox_id,
                now=now,
            )

    if claim.lease is None:
        return ActionDispatchRun(
            status=claim.status.value,
            reason=claim.reason,
        )

    lease = claim.lease
    provider_receipt_verified = _is_verified_tms_executor(executor)
    with session_factory() as session:
        with session.begin():
            set_tenant_context(session, tenant_id)
            permit_is_current = validate_action_dispatch_lease(
                session,
                tenant_id,
                lease,
                controls=controls,
                global_writes_enabled=global_writes_enabled,
                dry_run=dry_run,
                now=now,
            )
    if not permit_is_current:
        return ActionDispatchRun(
            status="STALE_PERMIT",
            action_id=lease.action_id,
            reason="lease, action version or live write controls changed before executor invocation",
        )

    try:
        result = executor(lease)
        if not isinstance(result, ActionExecutionResult):
            raise TypeError("executor returned an unsupported result")
    except TmsWriteRejected as exc:
        result = ActionExecutionResult(
            status=ActionStatus.REJECTED,
            definitive_rejection=True,
            http_status=exc.status_code,
            error_class="TmsWriteRejected",
            evidence_redacted={"reason_code": "PROVIDER_DEFINITIVE_REJECTION"},
        )
    except TmsWriteOutcomeUnknown as exc:
        result = ActionExecutionResult(
            status=ActionStatus.UNKNOWN_OUTCOME,
            error_class=exc.failure_class,
            evidence_redacted={"reason_code": "PROVIDER_OUTCOME_UNKNOWN"},
        )
    except (ActionPreparationError, WriteDispatchBlocked) as exc:
        result = ActionExecutionResult(
            status=ActionStatus.HUMAN_REVIEW,
            error_class=type(exc).__name__,
            evidence_redacted={"reason_code": "ACTION_NOT_SENT_OR_PREPARATION_BLOCKED"},
        )
    except Exception as exc:
        # Once the executor has been entered, an unexpected failure is
        # conservatively ambiguous. Never retry it inside this worker.
        result = ActionExecutionResult(
            status=ActionStatus.UNKNOWN_OUTCOME,
            error_class=type(exc).__name__,
            evidence_redacted={"reason_code": "UNEXPECTED_EXECUTOR_FAILURE"},
        )

    with session_factory() as session:
        with session.begin():
            set_tenant_context(session, tenant_id)
            record_status = record_action_outcome(
                session,
                tenant_id,
                lease,
                result,
                provider_receipt_verified=provider_receipt_verified,
                now=now,
            )
            action_status_value = session.scalar(
                select(Action.status).where(
                    Action.tenant_id == tenant_id,
                    Action.id == lease.action_id,
                )
            )

    return ActionDispatchRun(
        status=record_status.value,
        action_id=lease.action_id,
        action_status=ActionStatus(action_status_value) if action_status_value else None,
    )
