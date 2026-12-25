"""Deterministic customer-chat key and encryption doubles for tests only.

These values are intentionally fixed and non-secret. This module is under tests/
and must never be imported by application runtime code.
"""

from __future__ import annotations

from uuid import UUID

from app.db.customer_runtime import CustomerChatKeyProviders
from app.db.customer_sessions import CustomerCsrfKeyMaterial
from app.services.actions.customer_opt_out import CustomerOptOutHmacKeyMaterial
from app.services.actions.customer_proposal import CustomerProposalHmacKeyMaterial
from app.services.customer_chat import CustomerHmacKeyMaterial


class DeterministicCsrfKeys:
    def current_key(self) -> CustomerCsrfKeyMaterial:
        return CustomerCsrfKeyMaterial(key_version=1, secret=b"test-csrf-key-material-000000000000")

    def key_for(self, key_version: int) -> CustomerCsrfKeyMaterial:
        if key_version != 1:
            raise ValueError("unknown test CSRF key version")
        return self.current_key()


class DeterministicMessageHmacKeys:
    def __init__(self, secret: bytes = b"test-message-hmac-key-000000000000") -> None:
        self._secret = secret

    def current_key(self) -> CustomerHmacKeyMaterial:
        return CustomerHmacKeyMaterial(key_version=1, secret=self._secret)


class DeterministicOptOutHmacKeys:
    def current_key(self) -> CustomerOptOutHmacKeyMaterial:
        return CustomerOptOutHmacKeyMaterial(
            key_version=1,
            secret=b"test-optout-hmac-key-material-00000000",
        )


class DeterministicProposalHmacKeys:
    def current_key(self) -> CustomerProposalHmacKeyMaterial:
        return CustomerProposalHmacKeyMaterial(
            key_version=1,
            secret=b"test-proposal-hmac-key-material-000000",
        )


def deterministic_payload_encryptor(
    tenant_id: UUID,
    plaintext: bytes,
) -> tuple[bytes, str]:
    if not isinstance(tenant_id, UUID) or not plaintext:
        raise ValueError("test payload encryption input is invalid")
    return b"test-only-ciphertext", "test-only:key-reference"


def deterministic_customer_chat_key_providers(
    *,
    message_secret: bytes = b"test-message-hmac-key-000000000000",
) -> CustomerChatKeyProviders:
    """Return explicitly injected deterministic test-only key dependencies."""
    return CustomerChatKeyProviders(
        csrf_key_resolver=DeterministicCsrfKeys(),
        message_hmac_key_resolver=DeterministicMessageHmacKeys(message_secret),
        opt_out_hmac_key_resolver=DeterministicOptOutHmacKeys(),
        opt_out_payload_encryptor=deterministic_payload_encryptor,
        proposal_hmac_key_resolver=DeterministicProposalHmacKeys(),
        proposal_payload_encryptor=deterministic_payload_encryptor,
    )
