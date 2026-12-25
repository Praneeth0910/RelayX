"""Build the durable customer-wide STOP Action consumed by Phase 3B dispatch.

The factory performs no commit and no network request. It is called by
PostgresCustomerChatPersistence while that adapter owns the transaction that
also inserts permanent suppression and cancels queued customer messages.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol
from uuid import UUID, uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import Action, Conversation, Shipment
from app.domain.enums import ActionStatus, ActionType
from app.services.actions.customer_payload_encryption import EncryptedCustomerPayload
from app.services.customer_chat import CustomerSessionContext


@dataclass(frozen=True, slots=True)
class CustomerOptOutHmacKeyMaterial:
    """Dedicated versioned HMAC key; secret bytes are excluded from repr."""

    key_version: int
    secret: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.key_version, bool) or self.key_version < 1:
            raise ValueError("customer opt-out key version must be positive")
        if not isinstance(self.secret, bytes) or len(self.secret) < 32:
            raise ValueError("customer opt-out HMAC secret must contain at least 32 bytes")


class CustomerOptOutHmacKeyResolver(Protocol):
    """Resolve active and retained opt-out HMAC keys, separate from other purposes."""

    def current_key(self) -> CustomerOptOutHmacKeyMaterial: ...

    def key_for(self, key_version: int) -> CustomerOptOutHmacKeyMaterial: ...

    def key_versions(self) -> tuple[int, ...]: ...


class CustomerOptOutPayloadEncryptor(Protocol):
    """Tenant-bound KMS adapter used by the existing Action executor."""

    def __call__(self, tenant_id: UUID, plaintext: bytes) -> EncryptedCustomerPayload: ...


class CustomerOptOutActionError(RuntimeError):
    """Sanitized failure raised before the durable Action can be enqueued."""


@dataclass(frozen=True, slots=True)
class PreparedCustomerOptOutAction:
    """Scope-bound encrypted Action material resolved before any DB lock."""

    tenant_id: UUID
    customer_reference_id: UUID
    idempotency_key: str
    idempotency_key_version: int
    payload_hash: bytes
    payload_ciphertext: bytes = field(repr=False)
    payload_key_ref: str
    payload_key_version: int

    def __post_init__(self) -> None:
        if not isinstance(self.tenant_id, UUID) or not isinstance(self.customer_reference_id, UUID):
            raise ValueError("prepared customer STOP scope is invalid")
        if not isinstance(self.idempotency_key, str) or not self.idempotency_key:
            raise ValueError("prepared customer STOP idempotency material is invalid")
        if (
            isinstance(self.idempotency_key_version, bool)
            or self.idempotency_key_version < 1
            or isinstance(self.payload_key_version, bool)
            or self.payload_key_version < 1
        ):
            raise ValueError("prepared customer STOP key version is invalid")
        if not isinstance(self.payload_hash, bytes) or len(self.payload_hash) != 64:
            raise ValueError("prepared customer STOP payload hash is invalid")
        if not isinstance(self.payload_ciphertext, bytes) or not self.payload_ciphertext:
            raise ValueError("prepared customer STOP ciphertext is invalid")
        if (
            not isinstance(self.payload_key_ref, str)
            or not self.payload_key_ref.strip()
            or len(self.payload_key_ref) > 512
        ):
            raise ValueError("prepared customer STOP key reference is invalid")


class CustomerOptOutActionFactory:
    """Create one stable, customer-scoped OPT_OUT intent for Phase 3B dispatch."""

    _DOMAIN = "relayx.customer-wide-opt-out.v1"
    _POLICY_VERSION = "customer-chat-stop-v1"
    _CANONICAL_PAYLOAD = b"{}"

    def __init__(
        self,
        *,
        key_resolver: CustomerOptOutHmacKeyResolver,
        payload_encryptor: CustomerOptOutPayloadEncryptor,
    ) -> None:
        self._key_resolver = key_resolver
        self._payload_encryptor = payload_encryptor

    def _idempotency_key(
        self, *, tenant_id: UUID, customer_reference_id: UUID
    ) -> tuple[str, int]:
        try:
            material = self._key_resolver.current_key()
        except Exception:
            raise CustomerOptOutActionError("customer opt-out key is unavailable") from None
        if not isinstance(material, CustomerOptOutHmacKeyMaterial):
            raise CustomerOptOutActionError("customer opt-out key material is invalid")
        scope = json.dumps(
            {
                "domain": self._DOMAIN,
                "tenant_id": str(tenant_id),
                "customer_reference_id": str(customer_reference_id),
                "key_version": material.key_version,
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        digest = hmac.new(material.secret, scope, hashlib.sha256).hexdigest()
        return f"customer-opt-out:v{material.key_version}:{digest}", material.key_version

    def prepare_opt_out_action(
        self,
        *,
        tenant_id: UUID,
        customer_reference_id: UUID,
    ) -> PreparedCustomerOptOutAction:
        """Resolve HMAC/KMS material before opening a database transaction."""
        idempotency_key, idempotency_key_version = self._idempotency_key(
            tenant_id=tenant_id,
            customer_reference_id=customer_reference_id,
        )
        try:
            encrypted_payload = self._payload_encryptor(
                tenant_id,
                self._CANONICAL_PAYLOAD,
            )
            if not isinstance(encrypted_payload, EncryptedCustomerPayload):
                raise ValueError("encrypted customer payload envelope is invalid")
        except Exception:
            raise CustomerOptOutActionError(
                "customer STOP payload protection is unavailable"
            ) from None
        try:
            return PreparedCustomerOptOutAction(
                tenant_id=tenant_id,
                customer_reference_id=customer_reference_id,
                idempotency_key=idempotency_key,
                idempotency_key_version=idempotency_key_version,
                payload_hash=hashlib.sha256(self._CANONICAL_PAYLOAD).hexdigest().encode("ascii"),
                payload_ciphertext=encrypted_payload.ciphertext,
                payload_key_ref=encrypted_payload.key_ref,
                payload_key_version=encrypted_payload.key_version,
            )
        except ValueError:
            raise CustomerOptOutActionError(
                "customer STOP payload protection returned invalid data"
            ) from None

    def build_opt_out_action(
        self,
        *,
        session: Session,
        context: CustomerSessionContext,
        conversation: Conversation,
        now: datetime,
        prepared: PreparedCustomerOptOutAction,
    ) -> Action:
        """Build an Action using prepared material; perform no external I/O."""
        if not session.in_transaction():
            raise CustomerOptOutActionError("customer STOP requires an active transaction")
        if now.tzinfo is None or now.utcoffset() is None:
            raise CustomerOptOutActionError("customer STOP timestamp must be timezone-aware")
        if (
            conversation.tenant_id != context.tenant_id
            or conversation.id != context.conversation_id
            or conversation.shipment_id is None
        ):
            raise CustomerOptOutActionError("customer STOP conversation scope is invalid")
        if (
            not isinstance(prepared, PreparedCustomerOptOutAction)
            or prepared.tenant_id != context.tenant_id
            or prepared.customer_reference_id != context.customer_reference_id
        ):
            raise CustomerOptOutActionError(
                "prepared customer STOP material does not match trusted identity"
            )

        try:
            tenant_in_transaction = session.execute(
                text("SELECT NULLIF(current_setting('relayx.tenant_id', true), '')")
            ).scalar_one_or_none()
        except Exception:
            raise CustomerOptOutActionError("customer STOP tenant context is unavailable") from None
        if tenant_in_transaction != str(context.tenant_id):
            raise CustomerOptOutActionError("customer STOP tenant context does not match identity")

        # The trusted session context is bound to a CustomerReference, while the
        # existing Action schema is shipment-scoped. Recheck that the selected
        # source shipment belongs to the same CustomerReference under RLS.
        try:
            shipment_customer_reference_id = session.scalar(
                select(Shipment.customer_reference_id).where(
                    Shipment.tenant_id == context.tenant_id,
                    Shipment.id == conversation.shipment_id,
                )
            )
        except Exception:
            raise CustomerOptOutActionError("customer STOP shipment scope is unavailable") from None
        if shipment_customer_reference_id != context.customer_reference_id:
            raise CustomerOptOutActionError(
                "customer STOP shipment does not match trusted identity"
            )

        return Action(
            id=uuid4(),
            tenant_id=context.tenant_id,
            shipment_id=conversation.shipment_id,
            conversation_id=conversation.id,
            action_type=ActionType.OPT_OUT.value,
            idempotency_key=prepared.idempotency_key,
            idempotency_key_version=prepared.idempotency_key_version,
            payload_hash=prepared.payload_hash,
            payload_ciphertext=prepared.payload_ciphertext,
            payload_key_ref=prepared.payload_key_ref,
            payload_key_version=prepared.payload_key_version,
            authorization_evidence_redacted={
                "confirmation_source": "CUSTOMER_WEB_CHAT_STOP",
                "explicit_stop": True,
                "policy_version": self._POLICY_VERSION,
            },
            authorized_by="CUSTOMER_EXPLICIT_STOP",
            authorized_at=now,
            policy_version=self._POLICY_VERSION,
            status=ActionStatus.PENDING.value,
            confirmed_at=now,
        )
