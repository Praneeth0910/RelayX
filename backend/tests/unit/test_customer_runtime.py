"""Tests for fail-closed customer-chat provider composition."""

import pytest
from sqlalchemy import create_engine

from app.db.customer_runtime import (
    CustomerChatKeyProviders,
    build_customer_chat_runtime,
)
from app.db.customer_sessions import CustomerCsrfKeyMaterial, PostgresCustomerSessionProvider
from app.services.actions.customer_opt_out import CustomerOptOutHmacKeyMaterial
from app.services.actions.customer_proposal import CustomerProposalHmacKeyMaterial
from app.services.customer_chat import CustomerHmacKeyMaterial, CustomerChatService


class FakeCsrfKeys:
    def __init__(self, secret: bytes = b"c" * 32) -> None:
        self.material = CustomerCsrfKeyMaterial(key_version=1, secret=secret)

    def current_key(self) -> CustomerCsrfKeyMaterial:
        return self.material

    def key_for(self, key_version: int) -> CustomerCsrfKeyMaterial:
        if key_version != self.material.key_version:
            raise ValueError("unknown key version")
        return self.material


class FakeMessageKeys:
    def __init__(self, secret: bytes = b"m" * 32) -> None:
        self.material = CustomerHmacKeyMaterial(key_version=1, secret=secret)

    def current_key(self) -> CustomerHmacKeyMaterial:
        return self.material


class FakeOptOutKeys:
    def __init__(self, secret: bytes = b"o" * 32) -> None:
        self.material = CustomerOptOutHmacKeyMaterial(key_version=1, secret=secret)

    def current_key(self) -> CustomerOptOutHmacKeyMaterial:
        return self.material


class FakeProposalKeys:
    def __init__(self, secret: bytes = b"p" * 32) -> None:
        self.material = CustomerProposalHmacKeyMaterial(key_version=1, secret=secret)

    def current_key(self) -> CustomerProposalHmacKeyMaterial:
        return self.material


def _keys(*, message_secret: bytes = b"m" * 32) -> CustomerChatKeyProviders:
    return CustomerChatKeyProviders(
        csrf_key_resolver=FakeCsrfKeys(),
        message_hmac_key_resolver=FakeMessageKeys(message_secret),
        opt_out_hmac_key_resolver=FakeOptOutKeys(),
        opt_out_payload_encryptor=lambda tenant_id, plaintext: (b"ciphertext", "test:opt-out"),
        proposal_hmac_key_resolver=FakeProposalKeys(),
        proposal_payload_encryptor=lambda tenant_id, plaintext: (
            b"ciphertext",
            "test:proposal",
        ),
    )


def test_customer_chat_runtime_composes_all_db_backed_providers() -> None:
    engine = create_engine("postgresql+psycopg://relayx:relayx@localhost:5432/relayx")
    try:
        runtime = build_customer_chat_runtime(engine, keys=_keys())

        assert isinstance(runtime.session_provider, PostgresCustomerSessionProvider)
        assert isinstance(runtime.chat_service, CustomerChatService)
        assert repr(_keys()) == "CustomerChatKeyProviders()"
    finally:
        engine.dispose()


def test_customer_chat_runtime_rejects_non_postgresql_engine() -> None:
    engine = create_engine("sqlite://")
    try:
        with pytest.raises(ValueError, match="PostgreSQL Engine"):
            build_customer_chat_runtime(engine, keys=_keys())
    finally:
        engine.dispose()


def test_customer_chat_runtime_rejects_missing_key_provider() -> None:
    engine = create_engine("postgresql+psycopg://relayx:relayx@localhost:5432/relayx")
    try:
        with pytest.raises(ValueError, match="explicitly injected"):
            build_customer_chat_runtime(engine, keys=None)  # type: ignore[arg-type]
    finally:
        engine.dispose()


def test_customer_chat_runtime_rejects_reused_purpose_key_material() -> None:
    engine = create_engine("postgresql+psycopg://relayx:relayx@localhost:5432/relayx")
    try:
        with pytest.raises(ValueError, match="must not share key material"):
            build_customer_chat_runtime(engine, keys=_keys(message_secret=b"c" * 32))
    finally:
        engine.dispose()


def test_customer_chat_runtime_fails_closed_when_key_resolver_unavailable() -> None:
    class UnavailableMessageKeys:
        def current_key(self) -> CustomerHmacKeyMaterial:
            raise RuntimeError("secret backend unavailable")

    keys = _keys()
    keys = CustomerChatKeyProviders(
        csrf_key_resolver=keys.csrf_key_resolver,
        message_hmac_key_resolver=UnavailableMessageKeys(),
        opt_out_hmac_key_resolver=keys.opt_out_hmac_key_resolver,
        opt_out_payload_encryptor=keys.opt_out_payload_encryptor,
        proposal_hmac_key_resolver=keys.proposal_hmac_key_resolver,
        proposal_payload_encryptor=keys.proposal_payload_encryptor,
    )
    engine = create_engine("postgresql+psycopg://relayx:relayx@localhost:5432/relayx")
    try:
        with pytest.raises(ValueError, match="key material is unavailable"):
            build_customer_chat_runtime(engine, keys=keys)
    finally:
        engine.dispose()
