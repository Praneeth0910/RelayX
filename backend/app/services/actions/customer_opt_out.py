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
from app.services.customer_chat import CustomerSessionContext


@dataclass(frozen=True, slots=True)
class CustomerOptOutHmacKeyMaterial:
    """Dedicated versioned HMAC key; secret bytes are excluded from repr."""

    key_version: int
    secret: bytes = field(repr=False)

    def __post_init__(self) -> None:
        if self.key_version < 1:
            raise ValueError("customer opt-out key version must be positive")
        if not isinstance(self.secret, bytes) or len(self.secret) < 32:
            raise ValueError("customer opt-out HMAC secret must contain at least 32 bytes")


class CustomerOptOutHmacKeyResolver(Protocol):
    """Return a dedicated key, separate from JWT/operator/message/TMS secrets."""

    def current_key(self) -> CustomerOptOutHmacKeyMaterial: ...


class CustomerOptOutPayloadEncryptor(Protocol):
    """Tenant-bound KMS adapter used by the existing Action executor."""

    def __call__(self, tenant_id: UUID, plaintext: bytes) -> tuple[bytes, str]: ...


class CustomerOptOutActionError(RuntimeError):
    """Sanitized failure raised before the durable Action can be enqueued."""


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

    def _idempotency_key(self, *, tenant_id: UUID, customer_reference_id: UUID) -> str:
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
        return f"customer-opt-out:v{material.key_version}:{digest}"

    def build_opt_out_action(
        self,
        *,
        session: Session,
        context: CustomerSessionContext,
        conversation: Conversation,
        now: datetime,
    ) -> Action:
        """Return an Action without committing or making any provider request."""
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

        idempotency_key = self._idempotency_key(
            tenant_id=context.tenant_id,
            customer_reference_id=context.customer_reference_id,
        )
        try:
            payload_ciphertext, payload_key_ref = self._payload_encryptor(
                context.tenant_id,
                self._CANONICAL_PAYLOAD,
            )
        except Exception:
            raise CustomerOptOutActionError(
                "customer STOP payload protection is unavailable"
            ) from None
        if (
            not isinstance(payload_ciphertext, bytes)
            or not payload_ciphertext
            or not isinstance(payload_key_ref, str)
            or not payload_key_ref.strip()
            or len(payload_key_ref) > 512
        ):
            raise CustomerOptOutActionError(
                "customer STOP payload protection returned invalid data"
            )

        return Action(
            id=uuid4(),
            tenant_id=context.tenant_id,
            shipment_id=conversation.shipment_id,
            conversation_id=conversation.id,
            action_type=ActionType.OPT_OUT.value,
            idempotency_key=idempotency_key,
            payload_hash=hashlib.sha256(self._CANONICAL_PAYLOAD).hexdigest().encode("ascii"),
            payload_ciphertext=payload_ciphertext,
            payload_key_ref=payload_key_ref,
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
