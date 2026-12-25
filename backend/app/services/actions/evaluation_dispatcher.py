"""Evaluation adapter that reuses the accepted durable Action/Outbox worker.

This is intentionally dependency-injected. The host must supply a reviewed
tenant-scoped payload encryptor/decryptor, AWB resolver and tenant-secret-backed
TMS writer factory. No evaluation request credential is accepted or retained
here. Missing custody dependencies fail closed in the caller.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Action, AuditEvent, Conversation
from app.db.session import set_tenant_context
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.integrations.tms.schemas import TmsNextAttempt
from app.integrations.tms.write_client import ReattemptWriteRequest, TmsWriteAcknowledgement
from app.services.actions.dispatcher import ActionIntentError, enqueue_action_intent
from app.services.actions.executor import (
    AwbResolver,
    ControlsResolver,
    PayloadDecryptor,
    TmsActionExecutor,
    WriterFactory,
)
from app.services.actions.write_controls import WriteControlSnapshot
from app.services.conversations.state_machine import (
    InvalidConversationTransition,
    transition_conversation,
)
from app.workers.process_outbox import dispatch_next_action


class PayloadEncryptor(Protocol):
    """Tenant-bound payload protection supplied by the approved KMS adapter."""

    def __call__(self, tenant_id: UUID, plaintext: bytes) -> tuple[bytes, str]:
        ...


class TrustedEvaluationContext(Protocol):
    tenant_id: UUID
    shipment_id: UUID
    conversation_id: UUID
    allowed_action_types: frozenset[ActionType]
    tenant_writes_enabled: bool


SessionFactory = Callable[[], Session]


class DurableEvaluationActionDispatcher:
    """Persist one confirmed reattempt then dispatch its exact Outbox row once.

    The method delegates claim/permit/execution/outcome recording to
    dispatch_next_action. It does not perform provider HTTP itself and never
    persists the request's TMS API credential.
    """

    def __init__(
        self,
        *,
        session_factory: SessionFactory,
        payload_encryptor: PayloadEncryptor,
        payload_decryptor: PayloadDecryptor,
        awb_resolver: AwbResolver,
        writer_factory: WriterFactory,
        controls_resolver: ControlsResolver,
        global_writes_enabled: bool,
        dry_run: bool,
        worker_id: str = "evaluation-api",
    ) -> None:
        self._session_factory = session_factory
        self._payload_encryptor = payload_encryptor
        self._payload_decryptor = payload_decryptor
        self._awb_resolver = awb_resolver
        self._writer_factory = writer_factory
        self._controls_resolver = controls_resolver
        self._global_writes_enabled = global_writes_enabled
        self._dry_run = dry_run
        self._worker_id = worker_id

    def record_reattempt_proposal(
        self,
        *,
        trusted_context: TrustedEvaluationContext,
    ) -> None:
        """Persist the validated proposal state before asking for confirmation."""

        if ActionType.REATTEMPT not in trusted_context.allowed_action_types:
            raise ActionIntentError("reattempt is not in the trusted brand allowlist")
        if not trusted_context.tenant_writes_enabled:
            raise ActionIntentError("tenant TMS writes are disabled")

        current_time = datetime.now(UTC)
        with self._session_factory() as session, session.begin():
            set_tenant_context(session, trusted_context.tenant_id)
            conversation = session.scalar(
                select(Conversation)
                .where(
                    Conversation.tenant_id == trusted_context.tenant_id,
                    Conversation.id == trusted_context.conversation_id,
                    Conversation.shipment_id == trusted_context.shipment_id,
                )
                .with_for_update()
            )
            if conversation is None:
                raise ActionIntentError("trusted evaluation conversation was not found")
            if (
                conversation.human_owner_id is not None
                or conversation.status
                in {
                    ConversationStatus.HUMAN_QUEUE.value,
                    ConversationStatus.HUMAN_ACTIVE.value,
                    ConversationStatus.OPTED_OUT.value,
                    ConversationStatus.RESOLVED.value,
                    ConversationStatus.CLOSED_REFUSED.value,
                    ConversationStatus.ACTION_PENDING.value,
                }
            ):
                raise ActionIntentError("conversation is not eligible for automated reattempt")

            if conversation.status == ConversationStatus.AWAITING_CONFIRMATION.value:
                return

            # The first customer turn may arrive while the persisted NDR is
            # NDR_RECEIVED, CONTACT_PENDING, REMINDER_SENT or NEEDS_CLARIFICATION.
            # Follow only the canonical graph; never jump a terminal/human state.
            transition_path = {
                ConversationStatus.NDR_RECEIVED: (
                    ConversationStatus.CONTACT_PENDING,
                    ConversationStatus.ACTIVE,
                    ConversationStatus.AWAITING_CONFIRMATION,
                ),
                ConversationStatus.CONTACT_PENDING: (
                    ConversationStatus.ACTIVE,
                    ConversationStatus.AWAITING_CONFIRMATION,
                ),
                ConversationStatus.REMINDER_SENT: (
                    ConversationStatus.ACTIVE,
                    ConversationStatus.AWAITING_CONFIRMATION,
                ),
                ConversationStatus.NEEDS_CLARIFICATION: (
                    ConversationStatus.ACTIVE,
                    ConversationStatus.AWAITING_CONFIRMATION,
                ),
                ConversationStatus.ACTIVE: (ConversationStatus.AWAITING_CONFIRMATION,),
            }
            try:
                source = ConversationStatus(conversation.status)
                targets = transition_path[source]
            except (KeyError, ValueError):
                raise ActionIntentError(
                    "conversation cannot enter customer confirmation from its current state"
                ) from None

            for target in targets:
                try:
                    validated = transition_conversation(source, target)
                except InvalidConversationTransition:
                    raise ActionIntentError("customer proposal transition is invalid") from None
                session.add(
                    AuditEvent(
                        tenant_id=trusted_context.tenant_id,
                        actor_type="SYSTEM",
                        actor_id="EVALUATION_PIPELINE",
                        entity_type="CONVERSATION",
                        entity_id=conversation.id,
                        event_type="CONVERSATION_STATUS_CHANGED",
                        before_redacted={"status": source.value},
                        after_redacted={"status": validated.value},
                    )
                )
                source = validated
            conversation.status = source.value

    def dispatch_reattempt(
        self,
        *,
        trusted_context: TrustedEvaluationContext,
        awb: str,
        write_request: ReattemptWriteRequest,
        idempotency_key: str,
    ) -> TmsWriteAcknowledgement:
        """Commit the Action/Outbox intent before the worker's one-shot TMS call."""

        del awb  # AWB is resolved from encrypted Shipment state by TmsActionExecutor.
        if ActionType.REATTEMPT not in trusted_context.allowed_action_types:
            raise ActionIntentError("reattempt is not in the trusted brand allowlist")
        if not trusted_context.tenant_writes_enabled:
            raise ActionIntentError("tenant TMS writes are disabled")

        payload = write_request.model_dump(mode="json", exclude_none=True)
        canonical_payload = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        payload_hash = hashlib.sha256(canonical_payload).hexdigest().encode("ascii")
        try:
            payload_ciphertext, payload_key_ref = self._payload_encryptor(
                trusted_context.tenant_id,
                canonical_payload,
            )
        except Exception:
            raise ActionIntentError("action payload protection is unavailable") from None
        if (
            not isinstance(payload_ciphertext, bytes)
            or not payload_ciphertext
            or not isinstance(payload_key_ref, str)
            or not payload_key_ref.strip()
        ):
            raise ActionIntentError("action payload protection returned an invalid result")

        current_time = datetime.now(UTC)
        action = Action(
            id=uuid4(),
            tenant_id=trusted_context.tenant_id,
            shipment_id=trusted_context.shipment_id,
            conversation_id=trusted_context.conversation_id,
            action_type=ActionType.REATTEMPT.value,
            idempotency_key=idempotency_key,
            payload_hash=payload_hash,
            payload_ciphertext=payload_ciphertext,
            payload_key_ref=payload_key_ref,
            authorization_evidence_redacted={
                "confirmation_source": "CUSTOMER_EVALUATION_TURN",
                "explicit_confirmation": True,
                "policy_version": "conversation-policy-v1",
            },
            authorized_by="CUSTOMER_EXPLICIT_CONFIRMATION",
            authorized_at=current_time,
            policy_version="conversation-policy-v1",
            status=ActionStatus.PENDING.value,
            confirmed_at=current_time,
        )

        # enqueue_action_intent serializes the tenant-scoped idempotency key and
        # commits only Action + Outbox in the caller's short transaction.
        with self._session_factory() as session, session.begin():
            set_tenant_context(session, trusted_context.tenant_id)
            conversation = session.scalar(
                select(Conversation)
                .where(
                    Conversation.tenant_id == trusted_context.tenant_id,
                    Conversation.id == trusted_context.conversation_id,
                    Conversation.shipment_id == trusted_context.shipment_id,
                )
                .with_for_update()
            )
            if conversation is None:
                raise ActionIntentError("trusted evaluation conversation was not found")
            if (
                conversation.human_owner_id is not None
                or conversation.status
                in {
                    ConversationStatus.HUMAN_QUEUE.value,
                    ConversationStatus.HUMAN_ACTIVE.value,
                    ConversationStatus.OPTED_OUT.value,
                    ConversationStatus.RESOLVED.value,
                    ConversationStatus.CLOSED_REFUSED.value,
                }
            ):
                raise ActionIntentError("conversation is not eligible for automated reattempt")

            # The proposal must already have been persisted before confirmation.
            # ACTION_PENDING is permitted only for an idempotent replay.
            if conversation.status == ConversationStatus.AWAITING_CONFIRMATION.value:
                try:
                    conversation.status = transition_conversation(
                        conversation.status,
                        ConversationStatus.ACTION_PENDING,
                    ).value
                except InvalidConversationTransition:
                    raise ActionIntentError("confirmation transition is invalid") from None
            elif conversation.status != ConversationStatus.ACTION_PENDING.value:
                raise ActionIntentError(
                    "conversation must be awaiting customer confirmation before action creation"
                )

            intent = enqueue_action_intent(session, action, now=current_time)

        if intent.outbox_id is None:
            raise ActionIntentError("durable Action has no dispatch outbox row")

        executor = TmsActionExecutor(
            payload_decryptor=self._payload_decryptor,
            awb_resolver=self._awb_resolver,
            writer_factory=self._writer_factory,
            controls_resolver=self._controls_resolver,
        )
        controls = self._controls_resolver(
            trusted_context.tenant_id,
            ActionType.REATTEMPT,
        )
        dispatch_next_action(
            self._session_factory,
            trusted_context.tenant_id,
            worker_id=self._worker_id,
            controls=controls,
            executor=executor,
            global_writes_enabled=self._global_writes_enabled,
            dry_run=self._dry_run,
            outbox_id=intent.outbox_id,
        )

        with self._session_factory() as session, session.begin():
            set_tenant_context(session, trusted_context.tenant_id)
            stored_action = session.scalar(
                select(Action)
                .where(
                    Action.tenant_id == trusted_context.tenant_id,
                    Action.id == intent.action_id,
                    Action.shipment_id == trusted_context.shipment_id,
                    Action.conversation_id == trusted_context.conversation_id,
                )
                .with_for_update()
            )
            if stored_action is None:
                raise ActionIntentError("durable Action could not be reloaded")
            evidence = dict(stored_action.tms_response_redacted or {})
            action_status = stored_action.status

        if action_status != ActionStatus.ACCEPTED.value:
            raise ActionIntentError("TMS reattempt is not authoritatively accepted")

        provider_status = evidence.get("provider_status")
        next_attempt_date = evidence.get("next_attempt_date")
        next_attempt_slot = evidence.get("next_attempt_slot")
        response_hash = evidence.get("response_sha256")
        if (
            provider_status != "REATTEMPT_SCHEDULED"
            or next_attempt_date != write_request.date.isoformat()
            or next_attempt_slot != write_request.slot
            or not isinstance(response_hash, str)
            or re.fullmatch(r"[0-9a-f]{64}", response_hash) is None
        ):
            raise ActionIntentError("stored TMS acknowledgement does not match the intended reattempt")

        return TmsWriteAcknowledgement(
            action_type=ActionType.REATTEMPT,
            status="REATTEMPT_SCHEDULED",
            next_attempt=TmsNextAttempt(
                date=write_request.date,
                slot=write_request.slot,
            ),
            payment_mode=None,
            payment_link=None,
            opted_out=None,
            address_update_acknowledged=False,
            response_sha256=response_hash,
        )
