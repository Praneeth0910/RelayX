"""Tests for fail-closed customer-chat provider composition."""

import pytest
from app.db.customer_runtime import (
    CustomerChatKeyProviders,
    MappingCustomerHmacKeyResolver,
    build_customer_chat_runtime,
)
from app.db.customer_sessions import (
    CustomerCsrfKeyMaterial,
    MappingCustomerCsrfKeyResolver,
    PostgresCustomerSessionProvider,
)
from app.services.customer_chat import CustomerChatService, CustomerHmacKeyMaterial
from sqlalchemy import create_engine
from tests.support.customer_chat_keys import deterministic_customer_chat_key_providers


def test_customer_chat_runtime_composes_all_db_backed_providers() -> None:
    engine = create_engine("postgresql+psycopg://relayx:relayx@localhost:5432/relayx")
    try:
        runtime = build_customer_chat_runtime(
            engine,
            keys=deterministic_customer_chat_key_providers(),
        )

        assert isinstance(runtime.session_provider, PostgresCustomerSessionProvider)
        assert runtime.persistence is runtime.chat_service._persistence
        assert isinstance(runtime.chat_service, CustomerChatService)
        assert "test-csrf" not in repr(deterministic_customer_chat_key_providers())
    finally:
        engine.dispose()


def test_customer_chat_runtime_rejects_non_postgresql_engine() -> None:
    engine = create_engine("sqlite://")
    try:
        with pytest.raises(ValueError, match="PostgreSQL Engine"):
            build_customer_chat_runtime(
                engine,
                keys=deterministic_customer_chat_key_providers(),
            )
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
        with pytest.raises(ValueError, match="key material is unavailable or invalid"):
            build_customer_chat_runtime(
                engine,
                keys=deterministic_customer_chat_key_providers(
                    message_secret=b"test-csrf-key-material-000000000000",
                ),
            )
    finally:
        engine.dispose()


def test_customer_chat_runtime_fails_closed_when_key_resolver_unavailable() -> None:
    class UnavailableMessageKeys:
        def current_key(self):
            raise RuntimeError("test secret backend unavailable")

    keys = deterministic_customer_chat_key_providers()
    unavailable = CustomerChatKeyProviders(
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
            build_customer_chat_runtime(engine, keys=unavailable)
    finally:
        engine.dispose()


def test_mapping_hmac_key_resolver_retains_old_versions_without_repr_leak() -> None:
    old_secret = b"customer-message-old-key-material-0000000"
    current_secret = b"customer-message-new-key-material-0000000"
    resolver = MappingCustomerHmacKeyResolver(
        {
            1: CustomerHmacKeyMaterial(1, old_secret),
            2: CustomerHmacKeyMaterial(2, current_secret),
        },
        current_version=2,
    )

    assert resolver.current_key().key_version == 2
    assert resolver.key_for(1).secret == old_secret
    assert resolver.key_versions() == (1, 2)
    assert old_secret.decode("ascii") not in repr(resolver)
    assert current_secret.decode("ascii") not in repr(resolver)


def test_mapping_hmac_key_resolver_rejects_non_monotonic_current_version() -> None:
    with pytest.raises(ValueError, match="highest retained version"):
        MappingCustomerHmacKeyResolver(
            {
                1: CustomerHmacKeyMaterial(1, b"customer-message-old-key-material-0000000"),
                2: CustomerHmacKeyMaterial(2, b"customer-message-new-key-material-0000000"),
            },
            current_version=1,
        )


def test_mapping_csrf_key_resolver_keeps_previous_session_versions_readable() -> None:
    old_secret = b"customer-csrf-old-key-material-00000000000000000000"
    current_secret = b"customer-csrf-new-key-material-00000000000000000000"
    resolver = MappingCustomerCsrfKeyResolver(
        current_version=2,
        keys={
            1: CustomerCsrfKeyMaterial(1, old_secret),
            2: CustomerCsrfKeyMaterial(2, current_secret),
        },
    )

    assert resolver.current_key().key_version == 2
    assert resolver.key_for(1).secret == old_secret
    assert resolver.key_versions() == (1, 2)
