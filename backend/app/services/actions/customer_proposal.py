"""Prepared customer-confirmed Action construction for Phase 5.

Secret resolution and tenant payload encryption happen in prepare_confirmed_proposal,
before the caller opens the proposal-confirmation transaction. The builder is
transaction-local and performs no external I/O.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from types import MappingProxyType
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import Action, Shipment
from app.domain.enums import ActionStatus, ActionType
from app.integrations.tms.write_client import ReattemptWriteRequest
from app.services.customer_chat import CustomerSessionContext
from app.services.actions.customer_payload_encryption import EncryptedCustomerPayload


@dataclass(frozen=True, slots=True)
class CustomerProposalHmacKeyMaterial:
    """Dedicated versioned customer-proposal HMAC material."""

    key_version: int
    secret: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.key_version, bool) or self.key_version < 1:
            raise ValueError("customer proposal HMAC key version must be positive")
        if not isinstance(self.secret, bytes) or len(self.secret) < 32:
            raise ValueError("customer proposal HMAC secret must contain at least 32 bytes")


class CustomerProposalHmacKeyResolver(Protocol):
    """Resolve active and retained proposal HMAC keys, separate from other purposes."""

    def current_key(self) -> CustomerProposalHmacKeyMaterial: ...

    def key_for(self, key_version: int) -> CustomerProposalHmacKeyMaterial: ...

    def key_versions(self) -> tuple[int, ...]: ...


class CustomerProposalPayloadEncryptor(Protocol):
    """Tenant-bound KMS adapter for the canonical TMS action payload."""

    def __call__(self, tenant_id: UUID, plaintext: bytes) -> EncryptedCustomerPayload: ...


class CustomerProposalActionError(RuntimeError):
    """Sanitized failure raised before proposal confirmation can create an Action."""


@dataclass(frozen=True, slots=True)
class PreparedCustomerAction:
    """Immutable, scope-bound, encrypted REATTEMPT data prepared outside DB locks."""

    tenant_id: UUID
    customer_reference_id: UUID
    proposal_id: UUID
    action_type: ActionType
    key_version: int
    idempotency_key: str
    payload_hash: bytes
    payload_ciphertext: bytes = field(repr=False)
    payload_key_ref: str
    payload_key_version: int
    policy_version: str
    authorization_evidence_redacted: Mapping[str, object]

    def __post_init__(self) -> None:
        if not all(
            isinstance(value, UUID)
            for value in (self.tenant_id, self.customer_reference_id, self.proposal_id)
        ):
            raise ValueError("prepared customer proposal scope is invalid")
        if self.action_type is not ActionType.REATTEMPT:
            raise ValueError("only customer-confirmed REATTEMPT is enabled in this pilot")
        if isinstance(self.key_version, bool) or self.key_version < 1:
            raise ValueError("prepared customer proposal key version is invalid")
        if (
            not isinstance(self.idempotency_key, str)
            or not self.idempotency_key
            or len(self.idempotency_key) > 200
        ):
            raise ValueError("prepared customer proposal idempotency key is invalid")
        if (
            not isinstance(self.payload_hash, bytes)
            or re.fullmatch(rb"[0-9a-f]{64}", self.payload_hash) is None
        ):
            raise ValueError("prepared customer proposal payload hash is invalid")
        if not isinstance(self.payload_ciphertext, bytes) or not self.payload_ciphertext:
            raise ValueError("prepared customer proposal ciphertext is invalid")
        if (
            not isinstance(self.payload_key_ref, str)
            or not self.payload_key_ref.strip()
            or len(self.payload_key_ref) > 512
        ):
            raise ValueError("prepared customer proposal key reference is invalid")
        if isinstance(self.payload_key_version, bool) or self.payload_key_version < 1:
            raise ValueError("prepared customer proposal encryption key version is invalid")
        if self.policy_version != "customer-chat-reattempt-v1":
            raise ValueError("prepared customer proposal policy version is invalid")

        evidence = dict(self.authorization_evidence_redacted)
        expected = {
            "confirmation_source": "CUSTOMER_WEB_CHAT_CONFIRM_BUTTON",
            "explicit_confirmation": True,
            "policy_version": self.policy_version,
        }
        if evidence != expected:
            raise ValueError("prepared customer proposal authorization evidence is invalid")
        object.__setattr__(
            self,
            "authorization_evidence_redacted",
            MappingProxyType(expected),
        )


class CustomerProposal(Protocol):
    """Narrow DB model contract required by the transaction-local Action builder."""

    id: UUID
    tenant_id: UUID
    customer_reference_id: UUID
    conversation_id: UUID
    shipment_id: UUID
    action_type: str
    status: str
    confirmed_by: str | None
    confirmation_source: str | None
    confirmed_at: datetime | None
    payload_redacted: Mapping[str, object]


def _canonical_reattempt_payload(payload: Mapping[str, object]) -> bytes:
    if not isinstance(payload, Mapping) or set(payload) != {"date", "slot"}:
        raise CustomerProposalActionError("customer proposal payload is not allowlisted")
    try:
        request = ReattemptWriteRequest.model_validate(dict(payload))
        canonical = request.model_dump(mode="json", exclude_none=True)
    except Exception:
        raise CustomerProposalActionError(
            "customer proposal REATTEMPT payload is invalid"
        ) from None
    if set(canonical) != {"date", "slot"}:
        raise CustomerProposalActionError("customer proposal payload contains unsupported fields")
    return json.dumps(
        canonical,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


class CustomerProposalActionFactory:
    """Prepare customer-approved REATTEMPT data and build its durable Action."""

    _DOMAIN = "relayx.customer-proposal-confirmation.v1"
    _POLICY_VERSION = "customer-chat-reattempt-v1"
    _CONFIRMATION_ACTOR = "CUSTOMER_EXPLICIT_CONFIRMATION"
    _CONFIRMATION_SOURCE = "CUSTOMER_WEB_CHAT_CONFIRM_BUTTON"

    def __init__(
        self,
        *,
        key_resolver: CustomerProposalHmacKeyResolver,
        payload_encryptor: CustomerProposalPayloadEncryptor,
    ) -> None:
        self._key_resolver = key_resolver
        self._payload_encryptor = payload_encryptor

    def prepare_confirmed_proposal(
        self,
        *,
        tenant_id: UUID,
        customer_reference_id: UUID,
        proposal_id: UUID,
        action_type: ActionType,
        proposal_payload: Mapping[str, object],
    ) -> PreparedCustomerAction:
        """Resolve the dedicated HMAC key and encrypt payload before DB locks."""
        if not all(
            isinstance(value, UUID) for value in (tenant_id, customer_reference_id, proposal_id)
        ):
            raise CustomerProposalActionError("customer proposal identity is invalid")
        try:
            normalized_action_type = ActionType(action_type)
        except (TypeError, ValueError):
            raise CustomerProposalActionError("customer proposal action type is invalid") from None
        if normalized_action_type is not ActionType.REATTEMPT:
            raise CustomerProposalActionError(
                "only customer-confirmed REATTEMPT is enabled in this pilot"
            )

        canonical_payload = _canonical_reattempt_payload(proposal_payload)
        try:
            material = self._key_resolver.current_key()
        except Exception:
            raise CustomerProposalActionError("customer proposal HMAC key is unavailable") from None
        if not isinstance(material, CustomerProposalHmacKeyMaterial):
            raise CustomerProposalActionError("customer proposal HMAC key material is invalid")

        scope = json.dumps(
            {
                "domain": self._DOMAIN,
                "tenant_id": str(tenant_id),
                "customer_reference_id": str(customer_reference_id),
                "proposal_id": str(proposal_id),
                "action_type": normalized_action_type.value,
                "key_version": material.key_version,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        idempotency_digest = hmac.new(
            material.secret,
            scope,
            hashlib.sha256,
        ).hexdigest()
        idempotency_key = f"customer-proposal:v{material.key_version}:{idempotency_digest}"

        try:
            encrypted_payload = self._payload_encryptor(
                tenant_id,
                canonical_payload,
            )
            if not isinstance(encrypted_payload, EncryptedCustomerPayload):
                raise ValueError("encrypted customer payload envelope is invalid")
        except Exception:
            raise CustomerProposalActionError(
                "customer proposal payload protection is unavailable"
            ) from None
        try:
            return PreparedCustomerAction(
                tenant_id=tenant_id,
                customer_reference_id=customer_reference_id,
                proposal_id=proposal_id,
                action_type=normalized_action_type,
                key_version=material.key_version,
                idempotency_key=idempotency_key,
                payload_hash=hashlib.sha256(canonical_payload).hexdigest().encode("ascii"),
                payload_ciphertext=encrypted_payload.ciphertext,
                payload_key_ref=encrypted_payload.key_ref,
                payload_key_version=encrypted_payload.key_version,
                policy_version=self._POLICY_VERSION,
                authorization_evidence_redacted={
                    "confirmation_source": self._CONFIRMATION_SOURCE,
                    "explicit_confirmation": True,
                    "policy_version": self._POLICY_VERSION,
                },
            )
        except ValueError:
            raise CustomerProposalActionError(
                "customer proposal payload protection returned invalid data"
            ) from None

    def build_confirmed_proposal_action(
        self,
        *,
        session: Session,
        context: CustomerSessionContext,
        proposal: CustomerProposal,
        now: datetime,
        prepared_action: PreparedCustomerAction,
    ) -> Action:
        """Build a PENDING Action after locked proposal confirmation; no remote I/O."""
        if not session.in_transaction():
            raise CustomerProposalActionError(
                "customer proposal confirmation requires an active transaction"
            )
        if now.tzinfo is None or now.utcoffset() is None:
            raise CustomerProposalActionError(
                "customer proposal confirmation timestamp must be timezone-aware"
            )
        if not isinstance(prepared_action, PreparedCustomerAction):
            raise CustomerProposalActionError("prepared customer proposal material is missing")
        if (
            prepared_action.tenant_id != context.tenant_id
            or prepared_action.customer_reference_id != context.customer_reference_id
            or prepared_action.proposal_id != proposal.id
            or proposal.tenant_id != context.tenant_id
            or proposal.customer_reference_id != context.customer_reference_id
            or proposal.conversation_id != context.conversation_id
        ):
            raise CustomerProposalActionError(
                "prepared customer proposal does not match trusted identity"
            )
        if (
            prepared_action.action_type is not ActionType.REATTEMPT
            or proposal.action_type != ActionType.REATTEMPT.value
            or proposal.status != "CONFIRMED"
            or proposal.confirmed_by != self._CONFIRMATION_ACTOR
            or proposal.confirmation_source != self._CONFIRMATION_SOURCE
            or not isinstance(proposal.confirmed_at, datetime)
            or proposal.confirmed_at.tzinfo is None
            or proposal.confirmed_at.utcoffset() is None
            or proposal.confirmed_at.astimezone(UTC) != now.astimezone(UTC)
        ):
            raise CustomerProposalActionError(
                "customer proposal has no current explicit confirmation"
            )

        current_payload = _canonical_reattempt_payload(proposal.payload_redacted)
        current_payload_hash = hashlib.sha256(current_payload).hexdigest().encode("ascii")
        if current_payload_hash != prepared_action.payload_hash:
            raise CustomerProposalActionError("customer proposal changed after payload preparation")

        try:
            tenant_in_transaction = session.execute(
                text("SELECT NULLIF(current_setting('relayx.tenant_id', true), '')")
            ).scalar_one_or_none()
        except Exception:
            raise CustomerProposalActionError(
                "customer proposal tenant context is unavailable"
            ) from None
        if tenant_in_transaction != str(context.tenant_id):
            raise CustomerProposalActionError(
                "customer proposal tenant context does not match identity"
            )

        try:
            shipment_customer_reference_id = session.scalar(
                select(Shipment.customer_reference_id).where(
                    Shipment.tenant_id == context.tenant_id,
                    Shipment.id == proposal.shipment_id,
                )
            )
        except Exception:
            raise CustomerProposalActionError(
                "customer proposal shipment scope is unavailable"
            ) from None
        if shipment_customer_reference_id != context.customer_reference_id:
            raise CustomerProposalActionError(
                "customer proposal shipment does not match trusted identity"
            )

        return Action(
            id=uuid4(),
            tenant_id=context.tenant_id,
            shipment_id=proposal.shipment_id,
            conversation_id=proposal.conversation_id,
            action_type=ActionType.REATTEMPT.value,
            idempotency_key=prepared_action.idempotency_key,
            idempotency_key_version=prepared_action.key_version,
            payload_hash=prepared_action.payload_hash,
            payload_ciphertext=prepared_action.payload_ciphertext,
            payload_key_ref=prepared_action.payload_key_ref,
            payload_key_version=prepared_action.payload_key_version,
            authorization_evidence_redacted=dict(prepared_action.authorization_evidence_redacted),
            authorized_by=self._CONFIRMATION_ACTOR,
            authorized_at=now,
            policy_version=prepared_action.policy_version,
            status=ActionStatus.PENDING.value,
            confirmed_at=now,
        )
