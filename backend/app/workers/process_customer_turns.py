"""Lease-fenced orchestration for durable customer inbound turns.

SENTINEL's persistence adapter owns all claim and completion transactions. The
worker runs the pure processor only after a committed, tenant-bound, redacted
claim has been returned. It never creates Actions or performs TMS writes.
"""

from __future__ import annotations

import math
from datetime import datetime
from uuid import UUID

from app.domain.conversation import NdrReasonCode, SupportedLanguage
from app.domain.customer_chat_contracts import (
    CustomerMessageSafetyClassification,
    CustomerTurnCompletion,
    CustomerTurnPersistence,
    CustomerTurnWorkClaim,
)
from app.domain.enums import ActionType, ConversationStatus
from app.integrations.llm.client import ConversationInterpreter
from app.services.conversations.address_safety import ADDRESS_CONTENT_PLACEHOLDER
from app.services.conversations.engine import (
    ConversationContext,
    ConversationDecision,
    DecisionKind,
    ReplyTemplate,
)
from app.services.conversations.templates import render_reply
from app.services.conversations.turn_processor import (
    ConversationTurnResult,
    process_customer_turn,
)


class CustomerTurnWorkerError(RuntimeError):
    """Sanitized failure raised when a committed DB claim is not trustworthy."""


class CustomerTurnWorker:
    """Claim one inbound message, evaluate outside DB locks, then complete once."""

    def __init__(
        self,
        *,
        persistence: CustomerTurnPersistence,
        interpreter: ConversationInterpreter,
        lease_seconds: int = 60,
        deterministic_first: bool = False,
    ) -> None:
        if isinstance(lease_seconds, bool) or not isinstance(lease_seconds, int):
            raise ValueError("lease_seconds must be an integer")
        if not 5 <= lease_seconds <= 300:
            raise ValueError("lease_seconds must be between 5 and 300 seconds")
        if not isinstance(deterministic_first, bool):
            raise ValueError("deterministic_first must be a boolean")
        if interpreter is None:
            raise ValueError("customer turn worker requires an explicitly injected interpreter")
        self._persistence = persistence
        self._interpreter = interpreter
        self._lease_seconds = lease_seconds
        self._deterministic_first = deterministic_first

    @staticmethod
    def _validate_claim(
        claim: CustomerTurnWorkClaim,
        *,
        tenant_id: UUID,
        worker_id: str,
        now: datetime,
    ) -> None:
        if not isinstance(claim, CustomerTurnWorkClaim):
            raise CustomerTurnWorkerError("customer turn claim has an invalid shape")
        if (
            claim.tenant_id != tenant_id
            or claim.worker_id != worker_id
            or not all(
                isinstance(value, UUID)
                for value in (
                    claim.customer_reference_id,
                    claim.conversation_id,
                    claim.shipment_id,
                    claim.ndr_event_id,
                    claim.message_id,
                    claim.outbox_id,
                )
            )
        ):
            raise CustomerTurnWorkerError("customer turn claim scope does not match worker")
        if (
            isinstance(claim.fencing_token, bool)
            or not isinstance(claim.fencing_token, int)
            or claim.fencing_token < 1
        ):
            raise CustomerTurnWorkerError("customer turn claim fencing token is invalid")
        if (
            not isinstance(claim.lease_expires_at, datetime)
            or claim.lease_expires_at.tzinfo is None
            or claim.lease_expires_at.utcoffset() is None
            or claim.lease_expires_at <= now
        ):
            raise CustomerTurnWorkerError("customer turn claim lease is missing or expired")
        if (
            not isinstance(claim.customer_text_redacted, str)
            or not claim.customer_text_redacted.strip()
        ):
            raise CustomerTurnWorkerError("customer turn claim has no redacted inbound text")
        try:
            NdrReasonCode(claim.reason_code)
            ConversationStatus(claim.conversation_status)
        except (TypeError, ValueError):
            raise CustomerTurnWorkerError("customer turn policy snapshot is invalid") from None
        if not isinstance(
            claim.safety_classification, CustomerMessageSafetyClassification
        ):
            raise CustomerTurnWorkerError("customer turn safety classification is invalid")
        classification = claim.safety_classification
        if (
            classification is CustomerMessageSafetyClassification.ADDRESS_BLOCKED
            and claim.customer_text_redacted != ADDRESS_CONTENT_PLACEHOLDER
        ):
            raise CustomerTurnWorkerError("blocked customer text is not the fixed safe placeholder")
        for name in ("human_owned", "customer_suppressed", "shipment_opted_out"):
            if not isinstance(getattr(claim, name), bool):
                raise CustomerTurnWorkerError("customer turn safety flags are invalid")
        if isinstance(claim.reminder_count, bool) or not isinstance(claim.reminder_count, int):
            raise CustomerTurnWorkerError("customer turn reminder count is invalid")
        if claim.reminder_count < 0:
            raise CustomerTurnWorkerError("customer turn reminder count is invalid")
        if not isinstance(claim.brand_allowed_actions, tuple) or any(
            not isinstance(item, str) for item in claim.brand_allowed_actions
        ):
            raise CustomerTurnWorkerError("customer turn action allowlist is invalid")
        if claim.minimum_confidence is not None and (
            isinstance(claim.minimum_confidence, bool)
            or not isinstance(claim.minimum_confidence, (int, float))
            or not math.isfinite(float(claim.minimum_confidence))
            or not 0.0 <= float(claim.minimum_confidence) <= 1.0
        ):
            raise CustomerTurnWorkerError("customer turn confidence threshold is invalid")
        for name in ("address_fields_ready", "pincode_valid", "pincode_serviceable"):
            value = getattr(claim, name)
            if value is not None and not isinstance(value, bool):
                raise CustomerTurnWorkerError("customer turn address readiness is invalid")

    @staticmethod
    def _conversation_context(claim: CustomerTurnWorkClaim) -> ConversationContext:
        allowed_actions: set[ActionType] = set()
        for value in claim.brand_allowed_actions:
            try:
                allowed_actions.add(ActionType(value))
            except (TypeError, ValueError):
                # Unknown server policy values are excluded, never broadened.
                continue

        return ConversationContext(
            reason_code=claim.reason_code,
            status=ConversationStatus(claim.conversation_status),
            reminder_count=claim.reminder_count,
            customer_opted_out=claim.customer_suppressed,
            shipment_opted_out=claim.shipment_opted_out,
            human_owner_active=claim.human_owned,
            customer_has_replied=True,
            # Only the separate authenticated confirmation mutation may set it.
            explicit_confirmation_recorded=False,
            minimum_confidence=(
                float(claim.minimum_confidence) if claim.minimum_confidence is not None else None
            ),
            allowed_actions=frozenset(allowed_actions),
            pincode_valid=claim.pincode_valid,
            pincode_serviceable=claim.pincode_serviceable,
            # The DTO contains only readiness flags, never raw address data.
            validated_pincode=None,
            address_fields=None,
        )

    @staticmethod
    def _address_blocked_result(claim: CustomerTurnWorkClaim) -> ConversationTurnResult:
        """Build the fixed human-handoff response without entering the interpreter."""
        try:
            language = SupportedLanguage(claim.language_hint)
        except (TypeError, ValueError):
            language = SupportedLanguage.ENGLISH
        decision = ConversationDecision(
            kind=DecisionKind.ESCALATE_TO_HUMAN,
            reply_template=ReplyTemplate.ADDRESS_BLOCKED_HANDOFF,
            next_status=ConversationStatus.HUMAN_QUEUE,
            suppress_outbound=False,
            reason="server-side address-content screening requires human review",
        )
        return ConversationTurnResult(
            extraction=None,
            decision=decision,
            reply_text=render_reply(decision.reply_template, language),
            redaction_replacements=0,
            interpreter_used=False,
            prompt_version=None,
        )

    def run_once(
        self,
        *,
        tenant_id: UUID,
        worker_id: str,
        now: datetime,
    ) -> CustomerTurnCompletion | None:
        """Claim → pure turn processor → fenced, atomic completion.

        claim_next_customer_turn returns only after committing its DB transaction.
        Provider or completion failures propagate; the lease expires and can be
        reclaimed. A stale fencing token is rejected by complete_customer_turn.
        """
        if not isinstance(tenant_id, UUID):
            raise ValueError("tenant_id must be a UUID")
        if not isinstance(worker_id, str) or not worker_id.strip() or len(worker_id) > 160:
            raise ValueError("worker_id must contain 1 to 160 characters")
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("now must be timezone-aware")

        owner = worker_id.strip()
        claim = self._persistence.claim_next_customer_turn(
            tenant_id=tenant_id,
            worker_id=owner,
            now=now,
            lease_seconds=self._lease_seconds,
        )
        if claim is None:
            return None

        self._validate_claim(claim, tenant_id=tenant_id, worker_id=owner, now=now)
        if claim.safety_classification is CustomerMessageSafetyClassification.ADDRESS_BLOCKED:
            # The persisted classification is checked before any turn processor
            # or provider call. Only a fixed safe reply and human handoff are built.
            result = self._address_blocked_result(claim)
        else:
            result = process_customer_turn(
                self._conversation_context(claim),
                claim.customer_text_redacted,
                interpreter=self._interpreter,
                language_hint=claim.language_hint,
                sensitive_values=(),
                now=now,
                deterministic_first=self._deterministic_first,
            )
        # This adapter call persists outcomes/proposals/replies and completes the
        # inbound event atomically. This worker never creates an Action.
        return self._persistence.complete_customer_turn(
            claim=claim,
            result=result,
            now=now,
        )
