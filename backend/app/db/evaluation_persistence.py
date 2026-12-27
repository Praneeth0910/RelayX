"""Trusted PostgreSQL persistence for the evaluation-only customer workflow.

Evaluation never fabricates a browser session. This adapter accepts only IDs
from a server-side resolver, binds every transaction to the tenant RLS context,
and serializes customer-wide mutation on CustomerReference -> Shipments ->
Conversations -> Actions. Provider key resolution/encryption is performed
before database locks. No TMS or model I/O occurs in a transaction.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.db.models import (
    Action,
    AuditEvent,
    Brand,
    Conversation,
    CustomerCommunicationSuppression,
    CustomerProposal,
    CustomerReference,
    Message,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
)
from app.db.session import set_tenant_context
from app.domain.enums import ActionStatus, ActionType, ConversationStatus
from app.integrations.tms.write_client import AddressCorrectionWriteRequest, ReattemptWriteRequest
from app.services.actions.customer_opt_out import (
    CustomerOptOutActionError,
    CustomerOptOutActionFactory,
)
from app.services.actions.customer_proposal import (
    CustomerProposalActionError,
    CustomerProposalActionFactory,
    PreparedCustomerAction,
)
from app.services.actions.dispatcher import enqueue_action_intent
from app.services.conversations.state_machine import (
    InvalidConversationTransition,
    transition_conversation,
)

logger = logging.getLogger(__name__)


#: Each enabled proposal action type's inbound-message intent label, its
#: ShipmentTimelineEvent event_type at proposal time, and its AuditEvent
#: event_type at confirmation time. Proposal capture currently supports
#: REATTEMPT and ADDRESS_CORRECTION. CustomerProposalActionFactory still builds
#: confirmed Actions only for REATTEMPT; the evaluation dry-run controls reject
#: non-test confirmation before that factory is reached.
_PROPOSAL_INTENTS: dict[ActionType, tuple[str, str, str]] = {
    ActionType.REATTEMPT: (
        "REATTEMPT_REQUEST",
        "CUSTOMER_REATTEMPT_PROPOSED",
        "CUSTOMER_REATTEMPT_CONFIRMED",
    ),
    ActionType.ADDRESS_CORRECTION: (
        "ADDRESS_CORRECTION_REQUEST",
        "CUSTOMER_ADDRESS_CORRECTION_PROPOSED",
        "CUSTOMER_ADDRESS_CORRECTION_CONFIRMED",
    ),
}

# line1/landmark/city/pincode is the full allowlisted field set for an address
# correction proposal; AddressCorrectionWriteRequest's own Field() constraints
# (a strict 6-digit pincode pattern, length caps) are the only validity check
# performed here — this is syntactic/shape validation, not a serviceability
# or geocoding lookup against the carrier network.
_ADDRESS_CORRECTION_PROPOSAL_FIELDS = frozenset({"line1", "landmark", "city", "pincode"})


def _canonical_proposal_payload(
    action_type: ActionType, payload: Mapping[str, object]
) -> dict[str, object]:
    """Validate and canonicalize a proposal payload for one enabled action type."""
    if action_type is ActionType.REATTEMPT:
        request = ReattemptWriteRequest.model_validate(dict(payload))
        canonical = request.model_dump(mode="json", exclude_none=True)
        if set(canonical) != {"date", "slot"}:
            raise EvaluationPersistenceError("reattempt proposal payload is invalid")
        return canonical
    if action_type is ActionType.ADDRESS_CORRECTION:
        if not isinstance(payload, Mapping) or set(payload) != _ADDRESS_CORRECTION_PROPOSAL_FIELDS:
            raise EvaluationPersistenceError("address-correction proposal payload is invalid")
        request = AddressCorrectionWriteRequest.model_validate(dict(payload))
        canonical = request.model_dump(mode="json", exclude_none=True)
        if set(canonical) != _ADDRESS_CORRECTION_PROPOSAL_FIELDS:
            raise EvaluationPersistenceError("address-correction proposal payload is invalid")
        return canonical
    raise EvaluationPersistenceError(
        "only REATTEMPT or ADDRESS_CORRECTION proposals are enabled in this pilot"
    )


class EvaluationPersistenceError(RuntimeError):
    """Sanitized failure at the trusted evaluation persistence boundary."""


@dataclass(frozen=True, slots=True)
class TrustedEvaluationIdentity:
    tenant_id: UUID
    customer_reference_id: UUID
    brand_id: UUID
    shipment_id: UUID
    conversation_id: UUID
    allowed_action_types: frozenset[ActionType]
    tenant_writes_enabled: bool

    def __post_init__(self) -> None:
        values = (
            self.tenant_id,
            self.customer_reference_id,
            self.brand_id,
            self.shipment_id,
            self.conversation_id,
        )
        if any(not isinstance(v, UUID) or v.int == 0 for v in values):
            raise ValueError("trusted evaluation identity is invalid")
        if not isinstance(self.allowed_action_types, frozenset):
            raise ValueError("trusted evaluation action allowlist is invalid")
        if not isinstance(self.tenant_writes_enabled, bool):
            raise ValueError("trusted evaluation tenant write control is invalid")


@dataclass(frozen=True, slots=True)
class EvaluationProposalReceipt:
    proposal_id: UUID
    status: str
    expires_at: datetime
    replayed: bool


@dataclass(frozen=True, slots=True)
class EvaluationConfirmationReceipt:
    proposal_id: UUID
    action_id: UUID
    outbox_id: UUID
    status: str
    replayed: bool
    #: Defaults to REATTEMPT so existing callers/test fakes that construct this
    #: by keyword without the field keep working unchanged.
    action_type: ActionType = ActionType.REATTEMPT


@dataclass(frozen=True, slots=True)
class EvaluationStopReceipt:
    suppressed: bool
    replayed: bool
    cancelled_action_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class EvaluationPersistence:
    engine: Engine
    proposal_action_factory: CustomerProposalActionFactory
    opt_out_action_factory: CustomerOptOutActionFactory
    proposal_ttl: timedelta = timedelta(minutes=15)

    def __post_init__(self) -> None:
        if not isinstance(self.engine, Engine) or self.engine.dialect.name != "postgresql":
            raise ValueError("evaluation persistence requires PostgreSQL")
        if not isinstance(self.proposal_action_factory, CustomerProposalActionFactory):
            raise ValueError("evaluation proposal factory is required")
        if not isinstance(self.opt_out_action_factory, CustomerOptOutActionFactory):
            raise ValueError("evaluation STOP factory is required")
        if self.proposal_ttl <= timedelta(0) or self.proposal_ttl > timedelta(hours=1):
            raise ValueError("evaluation proposal lifetime is invalid")

    @staticmethod
    def _validate_time(now: datetime | None) -> datetime:
        value = now or datetime.now(UTC)
        if value.tzinfo is None or value.utcoffset() is None:
            raise EvaluationPersistenceError("evaluation timestamp must be timezone-aware")
        return value.astimezone(UTC)

    @staticmethod
    def _tenant(db: Session, tenant_id: UUID) -> None:
        try:
            set_tenant_context(db, tenant_id)
        except Exception:
            raise EvaluationPersistenceError("tenant persistence context is unavailable") from None

    @staticmethod
    def _identity(identity: TrustedEvaluationIdentity) -> None:
        if not isinstance(identity, TrustedEvaluationIdentity):
            raise EvaluationPersistenceError("trusted evaluation identity is required")

    def _lock_scope(
        self, db: Session, identity: TrustedEvaluationIdentity
    ) -> tuple[
        CustomerReference, list[Shipment], list[Conversation], Shipment, Conversation, Brand
    ]:
        self._tenant(db, identity.tenant_id)
        customer = db.scalar(
            select(CustomerReference)
            .where(
                CustomerReference.tenant_id == identity.tenant_id,
                CustomerReference.id == identity.customer_reference_id,
            )
            .with_for_update()
        )
        if customer is None:
            raise EvaluationPersistenceError("trusted customer scope was not found")
        shipments = list(
            db.scalars(
                select(Shipment)
                .where(
                    Shipment.tenant_id == identity.tenant_id,
                    Shipment.customer_reference_id == customer.id,
                )
                .order_by(Shipment.id)
                .with_for_update()
            ).all()
        )
        shipment = next((s for s in shipments if s.id == identity.shipment_id), None)
        if shipment is None or shipment.brand_id != identity.brand_id:
            raise EvaluationPersistenceError("trusted shipment/brand mapping changed")
        brand = db.scalar(
            select(Brand).where(
                Brand.tenant_id == identity.tenant_id,
                Brand.id == shipment.brand_id,
            )
        )
        if brand is None:
            raise EvaluationPersistenceError("trusted brand scope was not found")
        conversations = (
            list(
                db.scalars(
                    select(Conversation)
                    .where(
                        Conversation.tenant_id == identity.tenant_id,
                        Conversation.shipment_id.in_([s.id for s in shipments]),
                    )
                    .order_by(Conversation.id)
                    .with_for_update()
                ).all()
            )
            if shipments
            else []
        )
        conversation = next((c for c in conversations if c.id == identity.conversation_id), None)
        if conversation is None or conversation.shipment_id != shipment.id:
            raise EvaluationPersistenceError("trusted evaluation conversation was not found")
        return customer, shipments, conversations, shipment, conversation, brand

    @staticmethod
    def _require_action_policy(
        action_type: ActionType, identity: TrustedEvaluationIdentity, brand: Brand
    ) -> None:
        if action_type not in identity.allowed_action_types:
            raise EvaluationPersistenceError(
                f"{action_type.value.lower()} is not in the trusted runtime allowlist"
            )
        if action_type.value not in (brand.allowed_actions or []):
            raise EvaluationPersistenceError(
                f"{action_type.value.lower()} is not enabled by the persisted brand policy"
            )
        if not identity.tenant_writes_enabled:
            raise EvaluationPersistenceError("tenant TMS writes are disabled")

    @staticmethod
    def _suppressed(db: Session, identity: TrustedEvaluationIdentity) -> bool:
        return (
            db.scalar(
                select(CustomerCommunicationSuppression.id).where(
                    CustomerCommunicationSuppression.tenant_id == identity.tenant_id,
                    CustomerCommunicationSuppression.customer_reference_id
                    == identity.customer_reference_id,
                )
            )
            is not None
        )

    def record_reattempt_proposal(
        self,
        *,
        identity: TrustedEvaluationIdentity,
        proposal_id: UUID,
        source_message_id: UUID,
        payload: Mapping[str, object],
        message_redacted: str,
        now: datetime | None = None,
    ) -> EvaluationProposalReceipt:
        """Thin REATTEMPT-only wrapper over record_proposal, kept for existing callers."""
        return self.record_proposal(
            action_type=ActionType.REATTEMPT,
            identity=identity,
            proposal_id=proposal_id,
            source_message_id=source_message_id,
            payload=payload,
            message_redacted=message_redacted,
            now=now,
        )

    def record_proposal(
        self,
        *,
        action_type: ActionType,
        identity: TrustedEvaluationIdentity,
        proposal_id: UUID,
        source_message_id: UUID,
        payload: Mapping[str, object],
        message_redacted: str,
        now: datetime | None = None,
    ) -> EvaluationProposalReceipt:
        """Record a durable customer proposal for one of the enabled action types.

        Scope matches CustomerProposalActionFactory's _ENABLED_ACTION_POLICY_VERSIONS:
        REATTEMPT and ADDRESS_CORRECTION only. Every other ActionType is rejected here,
        before any row is written.
        """
        self._identity(identity)
        current = self._validate_time(now)
        try:
            normalized_action_type = ActionType(action_type)
        except (TypeError, ValueError):
            raise EvaluationPersistenceError("proposal action type is invalid") from None
        if normalized_action_type not in _PROPOSAL_INTENTS:
            raise EvaluationPersistenceError(
                "only REATTEMPT or ADDRESS_CORRECTION proposals are enabled in this pilot"
            )
        if not isinstance(proposal_id, UUID) or proposal_id.int == 0:
            raise EvaluationPersistenceError("proposal identity is invalid")
        if not isinstance(source_message_id, UUID) or source_message_id.int == 0:
            raise EvaluationPersistenceError("proposal source identity is invalid")
        if (
            not isinstance(message_redacted, str)
            or not message_redacted.strip()
            or len(message_redacted) > 2000
        ):
            raise EvaluationPersistenceError("proposal message must be redacted text")
        try:
            canonical = _canonical_proposal_payload(normalized_action_type, payload)
        except EvaluationPersistenceError:
            raise
        except Exception:
            raise EvaluationPersistenceError("proposal payload is invalid") from None

        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            customer, shipments, _conversations, shipment, conversation, brand = self._lock_scope(
                db, identity
            )
            self._require_action_policy(normalized_action_type, identity, brand)
            if self._suppressed(db, identity):
                raise EvaluationPersistenceError("customer communication is permanently suppressed")
            if conversation.human_owner_id is not None or conversation.status in {
                ConversationStatus.HUMAN_QUEUE.value,
                ConversationStatus.HUMAN_ACTIVE.value,
                ConversationStatus.OPTED_OUT.value,
                ConversationStatus.RESOLVED.value,
                ConversationStatus.CLOSED_REFUSED.value,
                ConversationStatus.ACTION_PENDING.value,
            }:
                raise EvaluationPersistenceError("conversation is not eligible for a proposal")

            existing = db.scalar(
                select(CustomerProposal)
                .where(
                    CustomerProposal.tenant_id == identity.tenant_id,
                    CustomerProposal.id == proposal_id,
                    CustomerProposal.customer_reference_id == customer.id,
                    CustomerProposal.conversation_id == conversation.id,
                    CustomerProposal.shipment_id == shipment.id,
                )
                .with_for_update()
            )
            if existing is not None:
                if existing.status != "PENDING" or dict(existing.payload_redacted) != canonical:
                    raise EvaluationPersistenceError(
                        "proposal replay conflicts with stored proposal"
                    )
                return EvaluationProposalReceipt(
                    existing.id, existing.status, existing.expires_at, True
                )

            pending = db.scalar(
                select(CustomerProposal.id).where(
                    CustomerProposal.tenant_id == identity.tenant_id,
                    CustomerProposal.conversation_id == conversation.id,
                    CustomerProposal.status == "PENDING",
                )
            )
            if pending is not None:
                raise EvaluationPersistenceError("another pending proposal already exists")

            intent_name, timeline_event_type, _confirmed_event_type = _PROPOSAL_INTENTS[
                normalized_action_type
            ]
            message = Message(
                id=source_message_id,
                tenant_id=identity.tenant_id,
                conversation_id=conversation.id,
                direction="INBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted=message_redacted,
                body_ciphertext=None,
                language=None,
                intent=intent_name,
                pii_scrubbed=True,
                display_state="NOT_APPLICABLE",
            )
            db.add(message)
            db.flush()
            expires_at = current + self.proposal_ttl
            proposal = CustomerProposal(
                id=proposal_id,
                tenant_id=identity.tenant_id,
                customer_reference_id=customer.id,
                conversation_id=conversation.id,
                shipment_id=shipment.id,
                source_message_id=message.id,
                action_type=normalized_action_type.value,
                payload_redacted=canonical,
                status="PENDING",
                expires_at=expires_at,
            )
            db.add(proposal)
            try:
                source = ConversationStatus(conversation.status)
                path = {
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
                    ConversationStatus.AWAITING_CONFIRMATION: (),
                }[source]
            except (KeyError, ValueError):
                raise EvaluationPersistenceError("conversation cannot enter confirmation") from None
            for target in path:
                try:
                    next_status = transition_conversation(source, target)
                except InvalidConversationTransition:
                    raise EvaluationPersistenceError(
                        "proposal state transition is invalid"
                    ) from None
                db.add(
                    AuditEvent(
                        tenant_id=identity.tenant_id,
                        actor_type="SYSTEM",
                        actor_id="EVALUATION_PIPELINE",
                        entity_type="CONVERSATION",
                        entity_id=conversation.id,
                        event_type="CONVERSATION_STATUS_CHANGED",
                        before_redacted={"status": source.value},
                        after_redacted={"status": next_status.value},
                    )
                )
                source = next_status
            conversation.status = source.value
            conversation.last_message_at = current
            db.add(
                ShipmentTimelineEvent(
                    tenant_id=identity.tenant_id,
                    shipment_id=shipment.id,
                    ndr_event_id=conversation.ndr_event_id,
                    conversation_id=conversation.id,
                    source="RELAYX",
                    event_type=timeline_event_type,
                    detail_redacted={
                        "proposal_id": str(proposal.id),
                        "action_type": normalized_action_type.value,
                        "status": "PENDING",
                    },
                    occurred_at=current,
                )
            )
            db.flush()
            return EvaluationProposalReceipt(
                proposal.id, proposal.status, proposal.expires_at, False
            )

    def confirm_reattempt_proposal(
        self,
        *,
        identity: TrustedEvaluationIdentity,
        proposal_id: UUID,
        request_id: str,
        expected_action_type: ActionType = ActionType.REATTEMPT,
        now: datetime | None = None,
    ) -> EvaluationConfirmationReceipt:
        """Confirm a pending proposal.

        expected_action_type defaults to REATTEMPT so every pre-existing caller
        is unaffected. A caller confirming any other enabled action type must
        pass it explicitly; it is checked against the proposal's own stored
        action_type below and confirmation fails closed on any mismatch --
        the caller cannot widen scope, and cannot confirm a different
        proposal than the one it believes it is confirming, just by naming a
        type that happens to also be enabled.
        """
        self._identity(identity)
        current = self._validate_time(now)
        try:
            normalized_expected_action_type = ActionType(expected_action_type)
        except (TypeError, ValueError):
            raise EvaluationPersistenceError("expected proposal action type is invalid") from None
        if normalized_expected_action_type not in _PROPOSAL_INTENTS:
            raise EvaluationPersistenceError(
                "only REATTEMPT or ADDRESS_CORRECTION proposals are enabled in this pilot"
            )
        if not isinstance(proposal_id, UUID) or proposal_id.int == 0:
            raise EvaluationPersistenceError("proposal identity is invalid")
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 160:
            raise EvaluationPersistenceError("confirmation request ID is invalid")

        # Read the payload, close the transaction, then prepare KMS/HMAC material.
        with Session(self.engine) as read_db, read_db.begin():
            self._tenant(read_db, identity.tenant_id)
            proposal_view = read_db.scalar(
                select(CustomerProposal).where(
                    CustomerProposal.tenant_id == identity.tenant_id,
                    CustomerProposal.id == proposal_id,
                    CustomerProposal.customer_reference_id == identity.customer_reference_id,
                    CustomerProposal.conversation_id == identity.conversation_id,
                    CustomerProposal.shipment_id == identity.shipment_id,
                )
            )
            if proposal_view is None:
                raise EvaluationPersistenceError("pending proposal was not found")
            try:
                proposal_action_type = ActionType(proposal_view.action_type)
            except ValueError:
                raise EvaluationPersistenceError("stored proposal action type is invalid") from None
            if proposal_action_type not in _PROPOSAL_INTENTS:
                raise EvaluationPersistenceError(
                    "only REATTEMPT or ADDRESS_CORRECTION proposals are enabled in this pilot"
                )
            if proposal_action_type is not normalized_expected_action_type:
                # The caller's write-controls were resolved against
                # expected_action_type before this read ever happened; if the
                # stored proposal is actually a different type, confirming it
                # would dispatch under the wrong type's write-controls
                # decision. Fail closed rather than silently proceeding.
                raise EvaluationPersistenceError(
                    "proposal action type does not match the expected confirmation type"
                )
            proposal_payload = dict(proposal_view.payload_redacted)
            proposal_status = proposal_view.status
            proposal_expiry = proposal_view.expires_at
            original_action_id = proposal_view.action_id
            original_request_hash = proposal_view.confirmation_request_hash
            original_request_id = proposal_view.confirmation_request_id

        canonical_confirmation = json.dumps(
            {
                "operation": f"CONFIRM_{proposal_action_type.value}",
                "proposal_id": str(proposal_id),
                "payload": proposal_payload,
                "schema_version": 1,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        confirmation_hash = hashlib.sha256(canonical_confirmation).digest()
        prepared: PreparedCustomerAction | None = None
        if proposal_status == "PENDING":
            if proposal_expiry <= current:
                raise EvaluationPersistenceError("proposal has expired")
            try:
                prepared = self.proposal_action_factory.prepare_confirmed_proposal(
                    tenant_id=identity.tenant_id,
                    customer_reference_id=identity.customer_reference_id,
                    proposal_id=proposal_id,
                    action_type=proposal_action_type,
                    proposal_payload=proposal_payload,
                )
            except CustomerProposalActionError:
                raise EvaluationPersistenceError("proposal key custody is unavailable") from None
        elif proposal_status == "CONFIRMED":
            if (
                original_action_id is None
                or original_request_hash != confirmation_hash
                or not original_request_id
            ):
                raise EvaluationPersistenceError("proposal confirmation replay conflicts")
        else:
            raise EvaluationPersistenceError("proposal is no longer pending")

        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            customer, _shipments, _conversations, shipment, conversation, brand = self._lock_scope(
                db, identity
            )
            self._require_action_policy(proposal_action_type, identity, brand)
            if self._suppressed(db, identity):
                raise EvaluationPersistenceError("customer communication is permanently suppressed")
            if conversation.human_owner_id is not None or conversation.status in {
                ConversationStatus.HUMAN_QUEUE.value,
                ConversationStatus.HUMAN_ACTIVE.value,
                ConversationStatus.OPTED_OUT.value,
                ConversationStatus.RESOLVED.value,
                ConversationStatus.CLOSED_REFUSED.value,
            }:
                raise EvaluationPersistenceError("conversation is not eligible for confirmation")
            proposal = db.scalar(
                select(CustomerProposal)
                .where(
                    CustomerProposal.tenant_id == identity.tenant_id,
                    CustomerProposal.id == proposal_id,
                    CustomerProposal.customer_reference_id == customer.id,
                    CustomerProposal.conversation_id == conversation.id,
                    CustomerProposal.shipment_id == shipment.id,
                )
                .with_for_update()
            )
            if proposal is None:
                raise EvaluationPersistenceError("pending proposal was not found")
            if proposal.status == "PENDING":
                # STOP shares the CustomerReference lock and suppression row.
                # Check the irreversible suppression record immediately before
                # authorizing the state transition and Action insert.
                if self._suppressed(db, identity):
                    raise EvaluationPersistenceError(
                        "customer communication is permanently suppressed"
                    )
                if prepared is None or proposal.expires_at <= current:
                    raise EvaluationPersistenceError("proposal expired before confirmation")
                if conversation.status != ConversationStatus.AWAITING_CONFIRMATION.value:
                    raise EvaluationPersistenceError("conversation is not awaiting confirmation")
                digest_text = prepared.idempotency_key.rsplit(":", 1)[-1]
                try:
                    key_digest = bytes.fromhex(digest_text)
                except ValueError:
                    raise EvaluationPersistenceError("proposal key material is invalid") from None
                if len(key_digest) != 32:
                    raise EvaluationPersistenceError("proposal key material is invalid")
                proposal.status = "CONFIRMED"
                proposal.confirmed_by = "CUSTOMER_EXPLICIT_CONFIRMATION"
                proposal.confirmation_source = "CUSTOMER_WEB_CHAT_CONFIRM_BUTTON"
                proposal.confirmed_at = current
                proposal.confirmation_key_version = prepared.key_version
                proposal.confirmation_key_digest = key_digest
                proposal.confirmation_request_hash = confirmation_hash
                proposal.confirmation_key_expires_at = current + timedelta(hours=24)
                proposal.confirmation_request_id = request_id
                try:
                    # Validation reads must not autoflush this partially populated
                    # CONFIRMED proposal. The DB trigger requires the Action FK and
                    # all confirmation evidence in the same guarded row transition.
                    with db.no_autoflush:
                        action = self.proposal_action_factory.build_confirmed_proposal_action(
                            session=db,
                            context=type(
                                "TrustedCustomerContext",
                                (),
                                {
                                    "tenant_id": identity.tenant_id,
                                    "customer_reference_id": customer.id,
                                    "conversation_id": conversation.id,
                                },
                            )(),
                            proposal=proposal,
                            now=current,
                            prepared_action=prepared,
                        )
                except CustomerProposalActionError as exc:
                    # Factory errors are fixed, sanitized reason strings; logging them
                    # preserves diagnosis while the persistence/API boundary stays generic.
                    logger.warning("Confirmed evaluation proposal Action rejected: %s", exc)
                    raise EvaluationPersistenceError(
                        "confirmed proposal Action is invalid"
                    ) from None
                # Assign the Action FK before enqueue_action_intent performs its
                # explicit flush. Its idempotency reads must not autoflush the
                # partially confirmed proposal; the explicit flush then inserts
                # the Action before updating the now-complete proposal row.
                proposal.action_id = action.id
                with db.no_autoflush:
                    action_intent = enqueue_action_intent(db, action, now=current)
                if action_intent.outbox_id is None:
                    raise EvaluationPersistenceError("confirmed Action Outbox is unavailable")
                proposal.action_id = action_intent.action_id
                try:
                    conversation.status = transition_conversation(
                        conversation.status,
                        ConversationStatus.ACTION_PENDING,
                    ).value
                except InvalidConversationTransition:
                    raise EvaluationPersistenceError("confirmation transition is invalid") from None
                _confirm_intent, _confirm_timeline, confirmed_event_type = _PROPOSAL_INTENTS[
                    proposal_action_type
                ]
                db.add(
                    AuditEvent(
                        tenant_id=identity.tenant_id,
                        actor_type="SYSTEM",
                        actor_id="EVALUATION_PIPELINE",
                        entity_type="ACTION",
                        entity_id=action_intent.action_id,
                        event_type=confirmed_event_type,
                        after_redacted={
                            "proposal_id": str(proposal.id),
                            "action_type": proposal_action_type.value,
                        },
                    )
                )
                action_id = action_intent.action_id
                outbox_id = action_intent.outbox_id
                replayed = False
            elif proposal.status == "CONFIRMED":
                if (
                    proposal.confirmation_request_hash != confirmation_hash
                    or proposal.action_id is None
                ):
                    raise EvaluationPersistenceError("proposal confirmation replay conflicts")
                action_id = proposal.action_id
                outbox_id = db.scalar(
                    select(OutboxEvent.id)
                    .where(
                        OutboxEvent.tenant_id == identity.tenant_id,
                        OutboxEvent.action_id == action_id,
                        OutboxEvent.event_type == "TMS_ACTION_DISPATCH",
                    )
                    .order_by(OutboxEvent.created_at.desc(), OutboxEvent.id.desc())
                    .limit(1)
                )
                if outbox_id is None:
                    raise EvaluationPersistenceError("confirmed proposal Outbox is missing")
                replayed = True
            else:
                raise EvaluationPersistenceError("proposal is no longer pending")
            db.flush()
            return EvaluationConfirmationReceipt(
                proposal_id=proposal.id,
                action_id=action_id,
                outbox_id=outbox_id,
                status="PENDING",
                replayed=replayed,
                action_type=proposal_action_type,
            )

    def dispatch_confirmed_reattempt(
        self,
        *,
        identity: TrustedEvaluationIdentity,
        receipt: EvaluationConfirmationReceipt,
        session_factory,
        controls,
        executor,
        global_writes_enabled: bool,
        dry_run: bool,
        worker_id: str,
        now: datetime | None = None,
    ):
        """Execute the exact committed Outbox via the accepted one-shot worker."""
        from app.workers.process_outbox import dispatch_next_action

        current = self._validate_time(now)
        return dispatch_next_action(
            session_factory,
            identity.tenant_id,
            worker_id=worker_id,
            controls=controls,
            executor=executor,
            global_writes_enabled=global_writes_enabled,
            dry_run=dry_run,
            outbox_id=receipt.outbox_id,
            now=current,
        )

    def record_stop(
        self,
        *,
        identity: TrustedEvaluationIdentity,
        now: datetime | None = None,
    ) -> EvaluationStopReceipt:
        """Commit permanent local suppression; never create a claimable TMS Action."""
        self._identity(identity)
        current = self._validate_time(now)
        try:
            prepared = self.opt_out_action_factory.prepare_opt_out_action(
                tenant_id=identity.tenant_id,
                customer_reference_id=identity.customer_reference_id,
            )
        except CustomerOptOutActionError:
            raise EvaluationPersistenceError("customer STOP key custody is unavailable") from None

        with Session(self.engine, expire_on_commit=False) as db, db.begin():
            customer, shipments, conversations, shipment, conversation, _brand = self._lock_scope(
                db, identity
            )
            if self._suppressed(db, identity):
                return EvaluationStopReceipt(suppressed=True, replayed=True)

            # Required race contract: CustomerReference -> Shipments -> Conversations
            # -> Actions. Do not lock Outbox here: the action worker locks Outbox first.
            action_rows = list(
                db.scalars(
                    select(Action)
                    .where(
                        Action.tenant_id == identity.tenant_id,
                        Action.shipment_id.in_([s.id for s in shipments]),
                        # STOP must cancel any pending/retry-scheduled Action
                        # regardless of action type -- a customer opting out
                        # via STOP is not opting out of REATTEMPT specifically.
                        Action.action_type.in_(
                            [action_type.value for action_type in _PROPOSAL_INTENTS]
                        ),
                        Action.status.in_(
                            [
                                ActionStatus.PENDING.value,
                                ActionStatus.RETRY_SCHEDULED.value,
                            ]
                        ),
                    )
                    .order_by(Action.shipment_id, Action.id)
                    .with_for_update()
                ).all()
            )
            stop_message = Message(
                id=uuid4(),
                tenant_id=identity.tenant_id,
                conversation_id=conversation.id,
                direction="INBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted="STOP",
                body_ciphertext=None,
                language=None,
                intent="CUSTOMER_STOP",
                pii_scrubbed=True,
                display_state="NOT_APPLICABLE",
            )
            db.add(stop_message)
            db.flush()
            # Suppress queued customer-chat outbound messages under the
            # existing customer-wide lock. Lock only message Outbox rows here;
            # the action worker owns the separate Outbox -> Shipment -> Action
            # order and STOP must not introduce the inverse row-lock edge.
            customer_conversation_ids = [row.id for row in conversations]
            pending_outbound = db.execute(
                select(OutboxEvent, Message, Conversation, Shipment)
                .join(
                    Message,
                    (Message.tenant_id == OutboxEvent.tenant_id)
                    & (Message.id == OutboxEvent.message_id),
                )
                .join(
                    Conversation,
                    (Conversation.tenant_id == Message.tenant_id)
                    & (Conversation.id == Message.conversation_id),
                )
                .join(
                    Shipment,
                    (Shipment.tenant_id == Conversation.tenant_id)
                    & (Shipment.id == Conversation.shipment_id),
                )
                .where(
                    OutboxEvent.tenant_id == identity.tenant_id,
                    OutboxEvent.message_id.is_not(None),
                    OutboxEvent.status == "PENDING",
                    OutboxEvent.event_type == "CUSTOMER_CHAT_OUTBOUND_READY",
                    Message.direction == "OUTBOUND",
                    Message.display_state == "QUEUED",
                    Shipment.customer_reference_id == customer.id,
                    Conversation.id.in_(customer_conversation_ids),
                )
                .order_by(OutboxEvent.id)
                .with_for_update(of=OutboxEvent)
            ).all()
            pending_message_ids = [
                message.id for _event, message, _conversation, _shipment in pending_outbound
            ]
            locked_messages = (
                {
                    row.id: row
                    for row in db.scalars(
                        select(Message)
                        .where(
                            Message.tenant_id == identity.tenant_id,
                            Message.id.in_(pending_message_ids),
                        )
                        .order_by(Message.id)
                        .with_for_update()
                    ).all()
                }
                if pending_message_ids
                else {}
            )
            for outbox_row, message_row, conversation_row, shipment_row in pending_outbound:
                outbox_row.status = "CANCELLED"
                outbox_row.lease_owner = None
                outbox_row.lease_expires_at = None
                locked_messages[message_row.id].display_state = "SUPPRESSED"
                db.add(
                    ShipmentTimelineEvent(
                        tenant_id=identity.tenant_id,
                        shipment_id=shipment_row.id,
                        ndr_event_id=conversation_row.ndr_event_id,
                        conversation_id=conversation_row.id,
                        source="RELAYX",
                        event_type="CUSTOMER_MESSAGE_SUPPRESSED",
                        detail_redacted={
                            "reason_code": "CUSTOMER_STOP",
                            "channel": "RELAYX_WEB_CHAT",
                        },
                        occurred_at=current,
                    )
                )

            db.add(
                CustomerCommunicationSuppression(
                    id=uuid4(),
                    tenant_id=identity.tenant_id,
                    customer_reference_id=customer.id,
                    source_message_id=stop_message.id,
                    reason_code="CUSTOMER_STOP",
                    channel="RELAYX_WEB_CHAT",
                    created_at=current,
                )
            )

            for event in db.scalars(
                select(CustomerProposal)
                .where(
                    CustomerProposal.tenant_id == identity.tenant_id,
                    CustomerProposal.customer_reference_id == customer.id,
                    CustomerProposal.status == "PENDING",
                )
                .order_by(CustomerProposal.id)
                .with_for_update()
            ).all():
                event.status = "CANCELLED"

            cancelled_actions: list[UUID] = []
            for action in action_rows:
                # A leased action has moved out of PENDING/RETRY_SCHEDULED and is
                # deliberately left to the already-permitted in-flight worker.
                previous_status = action.status
                action.status = ActionStatus.CANCELLED.value
                action.last_error_class = "CUSTOMER_STOP_SUPPRESSION"
                cancelled_actions.append(action.id)
                db.add(
                    AuditEvent(
                        tenant_id=identity.tenant_id,
                        actor_type="SYSTEM",
                        actor_id="EVALUATION_STOP",
                        entity_type="ACTION",
                        entity_id=action.id,
                        event_type="ACTION_CANCELLED_BY_CUSTOMER_STOP",
                        before_redacted={"status": previous_status},
                        after_redacted={"status": ActionStatus.CANCELLED.value},
                    )
                )

            # Local-only audit Action: it is intentionally not enqueued through
            # enqueue_action_intent(), has no TMS_ACTION_DISPATCH row, and cannot
            # be claimed by claim_next_action().
            digest = hashlib.sha256(b"{}").hexdigest().encode("ascii")
            local_action = Action(
                id=uuid4(),
                tenant_id=identity.tenant_id,
                shipment_id=shipment.id,
                conversation_id=conversation.id,
                action_type=ActionType.OPT_OUT.value,
                idempotency_key=prepared.idempotency_key,
                idempotency_key_version=prepared.idempotency_key_version,
                payload_hash=digest,
                payload_ciphertext=prepared.payload_ciphertext,
                payload_key_ref=prepared.payload_key_ref,
                payload_key_version=prepared.payload_key_version,
                authorization_evidence_redacted={
                    "confirmation_source": "CUSTOMER_EVALUATION_STOP",
                    "local_suppression_only": True,
                    "policy_version": "customer-chat-stop-v1",
                },
                authorized_by="CUSTOMER_EXPLICIT_STOP",
                authorized_at=current,
                policy_version="customer-chat-stop-v1",
                status=ActionStatus.CANCELLED.value,
            )
            db.add(local_action)
            db.flush()
            local_event = OutboxEvent(
                id=uuid4(),
                tenant_id=identity.tenant_id,
                action_id=local_action.id,
                message_id=None,
                event_type="CUSTOMER_STOP_SUPPRESSION_RECORDED",
                dedupe_key=f"customer-stop-suppression:{prepared.idempotency_key}",
                payload_reference={
                    "action_id": str(local_action.id),
                    "kind": "LOCAL_CUSTOMER_SUPPRESSION",
                },
                status="PUBLISHED",
                attempts=0,
                available_at=current,
                published_at=current,
                fencing_token=0,
            )
            db.add(local_event)
            db.flush()
            for row in conversations:
                if row.status not in {
                    ConversationStatus.RESOLVED.value,
                    ConversationStatus.CLOSED_REFUSED.value,
                    ConversationStatus.OPTED_OUT.value,
                }:
                    row.status = ConversationStatus.OPTED_OUT.value
                    row.closed_at = current
            db.add(
                ShipmentTimelineEvent(
                    tenant_id=identity.tenant_id,
                    shipment_id=shipment.id,
                    ndr_event_id=conversation.ndr_event_id,
                    conversation_id=conversation.id,
                    action_id=local_action.id,
                    source="RELAYX",
                    event_type="CUSTOMER_COMMUNICATION_SUPPRESSED",
                    detail_redacted={
                        "reason_code": "CUSTOMER_STOP",
                        "channel": "RELAYX_WEB_CHAT",
                        "scope": "CUSTOMER_REFERENCE",
                        "action_status": ActionStatus.CANCELLED.value,
                    },
                    occurred_at=current,
                )
            )
            db.add(
                AuditEvent(
                    tenant_id=identity.tenant_id,
                    actor_type="SYSTEM",
                    actor_id="EVALUATION_STOP",
                    entity_type="ACTION",
                    entity_id=local_action.id,
                    event_type="CUSTOMER_STOP_SUPPRESSION_RECORDED",
                    after_redacted={
                        "action_type": ActionType.OPT_OUT.value,
                        "action_status": ActionStatus.CANCELLED.value,
                        "outbox_event": local_event.event_type,
                        "tms_dispatch": False,
                    },
                )
            )
            db.flush()
            return EvaluationStopReceipt(
                suppressed=True,
                replayed=False,
                cancelled_action_ids=tuple(cancelled_actions),
            )
