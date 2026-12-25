"""Deterministic customer-chat key and encryption doubles for tests only.

These values are intentionally fixed and non-secret. This module is under tests/
and must never be imported by application runtime code.
"""

from __future__ import annotations

from collections.abc import Mapping
from uuid import UUID

from app.db.customer_runtime import CustomerChatKeyProviders, MappingCustomerHmacKeyResolver
from app.db.customer_sessions import CustomerCsrfKeyMaterial
from app.services.actions.customer_opt_out import CustomerOptOutHmacKeyMaterial
from app.services.actions.customer_payload_encryption import EncryptedCustomerPayload
from app.services.actions.customer_proposal import CustomerProposalHmacKeyMaterial
from app.services.customer_chat import CustomerHmacKeyMaterial


class DeterministicCsrfKeys:
    def current_key(self) -> CustomerCsrfKeyMaterial:
        return CustomerCsrfKeyMaterial(key_version=1, secret=b"test-csrf-key-material-000000000000")

    def key_for(self, key_version: int) -> CustomerCsrfKeyMaterial:
        if key_version != 1:
            raise ValueError("unknown test CSRF key version")
        return self.current_key()

    def key_versions(self) -> tuple[int, ...]:
        return (1,)


class DeterministicMessageHmacKeys:
    def __init__(
        self,
        secret: bytes = b"test-message-hmac-key-000000000000",
        *,
        keys: Mapping[int, bytes] | None = None,
        current_version: int = 1,
    ) -> None:
        material = dict(keys or {1: secret})
        self._resolver = MappingCustomerHmacKeyResolver(
            {
                version: CustomerHmacKeyMaterial(key_version=version, secret=value)
                for version, value in material.items()
            },
            current_version=current_version,
        )

    def current_key(self) -> CustomerHmacKeyMaterial:
        return self._resolver.current_key()

    def key_for(self, key_version: int) -> CustomerHmacKeyMaterial:
        return self._resolver.key_for(key_version)

    def key_versions(self) -> tuple[int, ...]:
        return self._resolver.key_versions()


class DeterministicOptOutHmacKeys:
    def __init__(
        self,
        keys: Mapping[int, bytes] | None = None,
        *,
        current_version: int = 1,
    ) -> None:
        material = dict(keys or {1: b"test-optout-hmac-key-material-00000000"})
        self._resolver = MappingCustomerHmacKeyResolver(
            {
                version: CustomerOptOutHmacKeyMaterial(key_version=version, secret=value)
                for version, value in material.items()
            },
            current_version=current_version,
        )

    def current_key(self) -> CustomerOptOutHmacKeyMaterial:
        return self._resolver.current_key()

    def key_for(self, key_version: int) -> CustomerOptOutHmacKeyMaterial:
        return self._resolver.key_for(key_version)

    def key_versions(self) -> tuple[int, ...]:
        return self._resolver.key_versions()


class DeterministicProposalHmacKeys:
    def __init__(
        self,
        keys: Mapping[int, bytes] | None = None,
        *,
        current_version: int = 1,
    ) -> None:
        material = dict(keys or {1: b"test-proposal-hmac-key-material-000000"})
        self._resolver = MappingCustomerHmacKeyResolver(
            {
                version: CustomerProposalHmacKeyMaterial(key_version=version, secret=value)
                for version, value in material.items()
            },
            current_version=current_version,
        )

    def current_key(self) -> CustomerProposalHmacKeyMaterial:
        return self._resolver.current_key()

    def key_for(self, key_version: int) -> CustomerProposalHmacKeyMaterial:
        return self._resolver.key_for(key_version)

    def key_versions(self) -> tuple[int, ...]:
        return self._resolver.key_versions()



def deterministic_payload_encryptor(
    tenant_id: UUID,
    plaintext: bytes,
    *,
    key_version: int = 1,
) -> EncryptedCustomerPayload:
    if not isinstance(tenant_id, UUID) or not plaintext:
        raise ValueError("test payload encryption input is invalid")
    if isinstance(key_version, bool) or key_version < 1:
        raise ValueError("test payload key version must be positive")
    return EncryptedCustomerPayload(
        ciphertext=f"test-only-ciphertext-v{key_version}".encode("ascii"),
        key_ref=f"test-only:key-reference:v{key_version}",
        key_version=key_version,
    )


def deterministic_customer_chat_key_providers(
    *,
    message_secret: bytes = b"test-message-hmac-key-000000000000",
    message_keys: Mapping[int, bytes] | None = None,
    message_current_version: int = 1,
    opt_out_keys: Mapping[int, bytes] | None = None,
    opt_out_current_version: int = 1,
    proposal_keys: Mapping[int, bytes] | None = None,
    proposal_current_version: int = 1,
    payload_key_version: int = 1,
) -> CustomerChatKeyProviders:
    """Return explicitly injected deterministic test-only key dependencies."""
    return CustomerChatKeyProviders(
        csrf_key_resolver=DeterministicCsrfKeys(),
        message_hmac_key_resolver=DeterministicMessageHmacKeys(
            message_secret,
            keys=message_keys,
            current_version=message_current_version,
        ),
        opt_out_hmac_key_resolver=DeterministicOptOutHmacKeys(
            opt_out_keys,
            current_version=opt_out_current_version,
        ),
        opt_out_payload_encryptor=lambda tenant_id, plaintext: deterministic_payload_encryptor(
            tenant_id,
            plaintext,
            key_version=payload_key_version,
        ),
        proposal_hmac_key_resolver=DeterministicProposalHmacKeys(
            proposal_keys,
            current_version=proposal_current_version,
        ),
        proposal_payload_encryptor=lambda tenant_id, plaintext: deterministic_payload_encryptor(
            tenant_id,
            plaintext,
            key_version=payload_key_version,
        ),
    )
