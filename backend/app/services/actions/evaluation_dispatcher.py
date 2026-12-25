"""REATTEMPT-only evaluation adapter over trusted PostgreSQL and Action/Outbox.

The request's ephemeral TMS key is never accepted by this module. All trusted
identity and key custody are resolved by application-owned providers.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.evaluation_persistence import (
    EvaluationPersistence,
    EvaluationStopReceipt,
    TrustedEvaluationIdentity,
)
from app.db.models import Action, CustomerProposal
from app.db.session import set_tenant_context
from app.domain.enums import ActionStatus, ActionType
from app.services.actions.dispatcher import ActionIntentError
from app.services.actions.executor import (
    AwbResolver,
    ControlsResolver,
    PayloadDecryptor,
    TmsActionExecutor,
    WriterFactory,
)
from app.services.actions.write_controls import (
    WriteControlSnapshot,
    WriteMode,
    evaluate_write_controls,
)
from app.workers.process_outbox import dispatch_next_action


class EvaluationIdentityResolver(Protocol):
    def __call__(
        self, *, awb: str, ndr_record, conversation_id: UUID
    ) -> TrustedEvaluationIdentity: ...


class EvaluationPayloadDecryptor(Protocol):
    def __call__(
        self, tenant_id: UUID, key_ref: str, key_version: int | None, ciphertext: bytes
    ) -> bytes: ...


@dataclass(frozen=True, slots=True)
class EvaluationActionResult:
    action_id: UUID
    outbox_id: UUID
    status: ActionStatus
    acknowledged: bool
    replayed: bool = False


class DurableEvaluationActionDispatcher:
    """Persist a proposal, confirm it, then use only dispatch_next_action."""

    def __init__(
        self,
        *,
        persistence: EvaluationPersistence,
        session_factory: Callable[[], Session],
        payload_decryptor: PayloadDecryptor,
        awb_resolver: AwbResolver,
        writer_factory: WriterFactory,
        controls_resolver: ControlsResolver,
        global_writes_enabled: bool,
        dry_run: bool,
        worker_id: str = "evaluation-api",
        executor_factory: Callable[[], Callable] | None = None,
    ) -> None:
        self._persistence = persistence
        self._session_factory = session_factory
        self._payload_decryptor = payload_decryptor
        self._awb_resolver = awb_resolver
        self._writer_factory = writer_factory
        self._controls_resolver = controls_resolver
        self._global_writes_enabled = bool(global_writes_enabled)
        self._dry_run = bool(dry_run)
        self._worker_id = worker_id
        self._executor_factory = executor_factory
        if executor_factory is not None and worker_id != "evaluation-api-test":
            raise ValueError("fake executor can only be installed in a test-only evaluation worker")
        self._test_fake_executor = executor_factory is not None

    def record_reattempt_proposal(
        self,
        *,
        trusted_context: TrustedEvaluationIdentity,
        proposal_id: UUID,
        source_message_id: UUID,
        proposal_payload: dict[str, object],
        redacted_message: str,
        now: datetime | None = None,
    ):
        return self._persistence.record_reattempt_proposal(
            identity=trusted_context,
            proposal_id=proposal_id,
            source_message_id=source_message_id,
            payload=proposal_payload,
            message_redacted=redacted_message,
            now=now,
        )

    def record_stop(
        self,
        *,
        trusted_context: TrustedEvaluationIdentity,
        now: datetime | None = None,
    ) -> EvaluationStopReceipt:
        return self._persistence.record_stop(identity=trusted_context, now=now)

    def confirm_reattempt_proposal(
        self,
        *,
        trusted_context: TrustedEvaluationIdentity,
        proposal_id: UUID,
        request_id: str,
        now: datetime | None = None,
    ) -> EvaluationActionResult:
        current = now or datetime.now(UTC)
        # Fail closed before mutating the proposal or creating an Action/Outbox.
        # The test-only fake path has its own explicit, isolated control snapshot.
        controls = self._controls_resolver_for_reattempt(trusted_context)
        executor = self._executor()
        receipt = self._persistence.confirm_reattempt_proposal(
            identity=trusted_context,
            proposal_id=proposal_id,
            request_id=request_id,
            now=current,
        )
        dispatch_next_action(
            self._session_factory,
            trusted_context.tenant_id,
            worker_id=self._worker_id,
            controls=controls,
            executor=executor,
            global_writes_enabled=(
                True if self._test_fake_executor else self._global_writes_enabled
            ),
            dry_run=(False if self._test_fake_executor else self._dry_run),
            outbox_id=receipt.outbox_id,
            now=current,
        )
        with self._session_factory() as db, db.begin():
            set_tenant_context(db, trusted_context.tenant_id)
            proposal = db.scalar(
                select(CustomerProposal).where(
                    CustomerProposal.tenant_id == trusted_context.tenant_id,
                    CustomerProposal.id == proposal_id,
                    CustomerProposal.customer_reference_id == trusted_context.customer_reference_id,
                    CustomerProposal.conversation_id == trusted_context.conversation_id,
                )
            )
            if proposal is None or proposal.status != "CONFIRMED" or proposal.action_id is None:
                raise ActionIntentError("confirmed evaluation proposal could not be reloaded")
            expected_payload = dict(proposal.payload_redacted)
            action = db.scalar(
                select(Action).where(
                    Action.tenant_id == trusted_context.tenant_id,
                    Action.id == receipt.action_id,
                    Action.shipment_id == trusted_context.shipment_id,
                    Action.conversation_id == trusted_context.conversation_id,
                )
            )
            if action is None:
                raise ActionIntentError("confirmed evaluation Action could not be reloaded")
            final_status = ActionStatus(action.status)
            evidence = dict(action.tms_response_redacted or {})
        confirmed = (
            final_status is ActionStatus.ACCEPTED
            and evidence.get("provider_status") == "REATTEMPT_SCHEDULED"
            and evidence.get("next_attempt_date") == expected_payload.get("date")
            and evidence.get("next_attempt_slot") == expected_payload.get("slot")
            and isinstance(evidence.get("response_sha256"), str)
            and re.fullmatch(r"[0-9a-f]{64}", evidence["response_sha256"]) is not None
        )
        return EvaluationActionResult(
            action_id=receipt.action_id,
            outbox_id=receipt.outbox_id,
            status=final_status,
            acknowledged=confirmed,
            replayed=receipt.replayed,
        )

    def _controls_resolver_for_reattempt(
        self, identity: TrustedEvaluationIdentity
    ) -> WriteControlSnapshot:
        snapshot = self._controls_resolver(identity.tenant_id, ActionType.REATTEMPT)
        if not isinstance(snapshot, WriteControlSnapshot):
            raise ActionIntentError("trusted TMS write controls are unavailable")
        if ActionType.REATTEMPT not in identity.allowed_action_types:
            raise ActionIntentError("reattempt is not in the trusted action allowlist")
        if self._test_fake_executor:
            # This synthetic LIVE snapshot is used only with an injected fake
            # executor, a worker identity restricted to tests, and never with a
            # TMS writer. It exercises claim/permit/attempt/outcome transactions
            # while keeping runtime TMS_WRITES_ENABLED=false and DRY_RUN=true.
            if not self._dry_run or self._global_writes_enabled:
                raise ActionIntentError("test fake executor cannot run with live write settings")
            return WriteControlSnapshot(
                global_enabled=True,
                dry_run=False,
                tenant_enabled=True,
                allowed_action_types=frozenset({ActionType.REATTEMPT}),
            )
        if snapshot.dry_run != self._dry_run:
            raise ActionIntentError("TMS dry-run controls disagree with runtime configuration")
        if not self._global_writes_enabled or self._dry_run:
            raise ActionIntentError("TMS writes are disabled by runtime configuration")
        if not identity.tenant_writes_enabled or not snapshot.tenant_enabled:
            raise ActionIntentError("TMS writes are disabled for this tenant")
        if ActionType.REATTEMPT not in snapshot.allowed_action_types:
            raise ActionIntentError("reattempt is not in the TMS write-control allowlist")
        decision = evaluate_write_controls(ActionType.REATTEMPT, snapshot)
        if decision.mode is not WriteMode.LIVE:
            raise ActionIntentError("TMS reattempt write is blocked by runtime policy")
        return snapshot

    def _executor(self):
        if self._executor_factory is not None:
            executor = self._executor_factory()
            if not callable(executor):
                raise ActionIntentError("evaluation fake executor is invalid")
            return executor
        return TmsActionExecutor(
            payload_decryptor=self._payload_decryptor,
            awb_resolver=self._awb_resolver,
            writer_factory=self._writer_factory,
            controls_resolver=self._controls_resolver,
        )
