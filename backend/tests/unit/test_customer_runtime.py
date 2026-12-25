"""Tests for fail-closed customer-chat provider composition."""

import base64
from uuid import UUID

import pytest
from app.db.customer_runtime import (
    CustomerChatKeyProviders,
    MappingCustomerHmacKeyResolver,
    _AesGcmCustomerPayloadEncryptor,
    build_customer_chat_runtime,
    load_customer_chat_key_providers_from_env,
)
from app.db.customer_sessions import (
    MappingCustomerCsrfKeyResolver,
    PostgresCustomerSessionProvider,
)
from app.services.customer_chat import CustomerChatService, CustomerHmacKeyMaterial
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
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
        assert runtime.evaluation_persistence.engine is engine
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


def test_customer_chat_key_provider_validation_includes_aes_and_csrf_material() -> None:
    shared_secret = b"m" * 32
    keys = deterministic_customer_chat_key_providers(message_secret=shared_secret)
    reused = CustomerChatKeyProviders(
        csrf_key_resolver=keys.csrf_key_resolver,
        message_hmac_key_resolver=keys.message_hmac_key_resolver,
        opt_out_hmac_key_resolver=keys.opt_out_hmac_key_resolver,
        opt_out_payload_encryptor=_AesGcmCustomerPayloadEncryptor(
            shared_secret,
            key_ref="env:customer-opt-out",
            key_version=1,
        ),
        proposal_hmac_key_resolver=keys.proposal_hmac_key_resolver,
        proposal_payload_encryptor=keys.proposal_payload_encryptor,
    )

    with pytest.raises(ValueError, match="key material is unavailable or invalid"):
        reused.validate()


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
            1: old_secret,
            2: current_secret,
        },
    )

    assert resolver.current_key().key_version == 2
    assert resolver.key_for(1).secret == old_secret
    assert resolver.key_versions() == (1, 2)


_ENV_AES_KEY_NAMES = (
    "RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY",
    "RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY",
)
_ENV_HMAC_KEY_NAMES = (
    "RELAYX_CUSTOMER_CSRF_KEY",
    "RELAYX_CUSTOMER_MESSAGE_HMAC_KEY",
    "RELAYX_CUSTOMER_OPT_OUT_HMAC_KEY",
    "RELAYX_CUSTOMER_PROPOSAL_HMAC_KEY",
)


def _valid_customer_chat_environment() -> dict[str, str]:
    """Unique fixed materials for tests; these values are never production secrets."""
    return {
        "RELAYX_CUSTOMER_CSRF_KEY": "csrf-purpose-" + "1" * 32,
        "RELAYX_CUSTOMER_MESSAGE_HMAC_KEY": "message-purpose-" + "2" * 32,
        "RELAYX_CUSTOMER_OPT_OUT_HMAC_KEY": "optout-purpose-" + "3" * 32,
        "RELAYX_CUSTOMER_PROPOSAL_HMAC_KEY": "proposal-purpose-" + "4" * 32,
        "RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY": base64.urlsafe_b64encode(b"A" * 32)
        .decode("ascii")
        .rstrip("="),
        "RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY": base64.urlsafe_b64encode(b"B" * 32)
        .decode("ascii")
        .rstrip("="),
    }


def test_environment_loader_builds_six_unique_version_one_purposes_without_repr_leaks() -> None:
    environment = _valid_customer_chat_environment()
    providers = load_customer_chat_key_providers_from_env(environment)

    resolvers = (
        providers.csrf_key_resolver,
        providers.message_hmac_key_resolver,
        providers.opt_out_hmac_key_resolver,
        providers.proposal_hmac_key_resolver,
    )
    assert all(resolver.key_versions() == (1,) for resolver in resolvers)
    assert providers.opt_out_payload_encryptor.key_version == 1
    assert providers.proposal_payload_encryptor.key_version == 1

    for name, value in environment.items():
        assert value not in repr(providers)
        if name.endswith("ENCRYPTION_KEY"):
            encryptor = (
                providers.opt_out_payload_encryptor
                if "OPT_OUT" in name
                else providers.proposal_payload_encryptor
            )
            assert value not in repr(encryptor)
            assert "key_material=<redacted>" in repr(encryptor)


@pytest.mark.parametrize(
    "missing_name",
    (*_ENV_HMAC_KEY_NAMES, *_ENV_AES_KEY_NAMES),
)
def test_environment_loader_fails_closed_when_any_purpose_key_is_missing(
    missing_name: str,
) -> None:
    environment = _valid_customer_chat_environment()
    environment.pop(missing_name)

    with pytest.raises(ValueError) as error:
        load_customer_chat_key_providers_from_env(environment)

    assert missing_name in str(error.value)
    assert all(value not in str(error.value) for value in environment.values())


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("RELAYX_CUSTOMER_CSRF_KEY", "short"),
        ("RELAYX_CUSTOMER_MESSAGE_HMAC_KEY", "short"),
        ("RELAYX_CUSTOMER_OPT_OUT_HMAC_KEY", "short"),
        ("RELAYX_CUSTOMER_PROPOSAL_HMAC_KEY", "short"),
        ("RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY", "!" * 43),
        ("RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY", "c2hvcnQ"),
        (
            "RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY",
            base64.urlsafe_b64encode(b"C" * 32).decode("ascii"),
        ),
    ],
)
def test_environment_loader_rejects_short_or_malformed_key_material(
    name: str,
    value: str,
) -> None:
    environment = _valid_customer_chat_environment()
    environment[name] = value

    with pytest.raises(ValueError) as error:
        load_customer_chat_key_providers_from_env(environment)

    assert name in str(error.value)
    assert value not in str(error.value)


@pytest.mark.parametrize(
    ("duplicate_name", "other_name"),
    [
        ("RELAYX_CUSTOMER_CSRF_KEY", "RELAYX_CUSTOMER_MESSAGE_HMAC_KEY"),
        ("RELAYX_CUSTOMER_MESSAGE_HMAC_KEY", "RELAYX_CUSTOMER_PROPOSAL_HMAC_KEY"),
        ("RELAYX_CUSTOMER_CSRF_KEY", "RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY"),
        ("RELAYX_CUSTOMER_MESSAGE_HMAC_KEY", "RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY"),
        ("RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY", "RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY"),
    ],
)
def test_environment_loader_rejects_cross_purpose_key_reuse(
    duplicate_name: str,
    other_name: str,
) -> None:
    environment = _valid_customer_chat_environment()
    if other_name.endswith("ENCRYPTION_KEY"):
        decoded = base64.urlsafe_b64decode(environment[other_name] + "=")
        environment[duplicate_name] = (
            base64.urlsafe_b64encode(decoded).decode("ascii").rstrip("=")
            if duplicate_name.endswith("ENCRYPTION_KEY")
            else decoded.decode("ascii")
        )
    elif duplicate_name.endswith("ENCRYPTION_KEY"):
        decoded = base64.urlsafe_b64decode(environment[duplicate_name] + "=")
        environment[other_name] = decoded.decode("ascii")
    else:
        environment[other_name] = environment[duplicate_name]

    with pytest.raises(ValueError, match="distinct material"):
        load_customer_chat_key_providers_from_env(environment)


@pytest.mark.parametrize(
    ("hmac_name", "aes_name", "copy_direction"),
    [
        (
            "RELAYX_CUSTOMER_CSRF_KEY",
            "RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY",
            "aes_to_hmac",
        ),
        (
            "RELAYX_CUSTOMER_MESSAGE_HMAC_KEY",
            "RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY",
            "hmac_to_aes",
        ),
    ],
)
def test_environment_loader_rejects_canonical_aes_key_reuse_across_hmac_purposes(
    hmac_name: str,
    aes_name: str,
    copy_direction: str,
) -> None:
    environment = _valid_customer_chat_environment()
    if copy_direction == "aes_to_hmac":
        shared_value = environment[aes_name]
        environment[hmac_name] = shared_value
    else:
        shared_value = base64.urlsafe_b64encode(b"X" * 32).decode("ascii").rstrip("=")
        environment[hmac_name] = shared_value
        environment[aes_name] = shared_value

    with pytest.raises(ValueError, match="distinct material") as error:
        load_customer_chat_key_providers_from_env(environment)

    assert shared_value not in str(error.value)


def test_customer_chat_key_provider_validation_rejects_canonical_aes_alias() -> None:
    environment = _valid_customer_chat_environment()
    providers = load_customer_chat_key_providers_from_env(environment)
    encoded_aes_key = environment["RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY"].encode("ascii")
    aliased_message_keys = MappingCustomerHmacKeyResolver(
        {1: CustomerHmacKeyMaterial(key_version=1, secret=encoded_aes_key)},
        current_version=1,
    )
    reused = CustomerChatKeyProviders(
        csrf_key_resolver=providers.csrf_key_resolver,
        message_hmac_key_resolver=aliased_message_keys,
        opt_out_hmac_key_resolver=providers.opt_out_hmac_key_resolver,
        opt_out_payload_encryptor=providers.opt_out_payload_encryptor,
        proposal_hmac_key_resolver=providers.proposal_hmac_key_resolver,
        proposal_payload_encryptor=providers.proposal_payload_encryptor,
    )

    with pytest.raises(ValueError, match="key material is unavailable or invalid") as error:
        reused.validate()

    assert environment["RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY"] not in str(error.value)


@pytest.mark.parametrize(
    ("env_name", "key_ref"),
    [
        ("RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY", "env:customer-opt-out"),
        ("RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY", "env:customer-proposal"),
    ],
)
def test_environment_aes_gcm_encryptors_bind_ciphertext_to_tenant_aad(
    env_name: str,
    key_ref: str,
) -> None:
    from app.services.actions.customer_payload_encryption import EncryptedCustomerPayload

    environment = _valid_customer_chat_environment()
    providers = load_customer_chat_key_providers_from_env(environment)
    encryptor = (
        providers.opt_out_payload_encryptor
        if "OPT_OUT" in env_name
        else providers.proposal_payload_encryptor
    )
    key = base64.urlsafe_b64decode(environment[env_name] + "=")
    tenant_id = UUID("00000000-0000-0000-0000-000000000001")
    other_tenant_id = UUID("00000000-0000-0000-0000-000000000002")
    payload = encryptor(tenant_id, b"payload-for-aad-test")

    assert isinstance(payload, EncryptedCustomerPayload)
    assert payload.key_ref == key_ref
    assert payload.key_version == 1
    nonce, ciphertext = payload.ciphertext[:12], payload.ciphertext[12:]
    cipher = AESGCM(key)
    assert (
        cipher.decrypt(
            nonce,
            ciphertext,
            f"{key_ref}:v1:{tenant_id}".encode("ascii"),
        )
        == b"payload-for-aad-test"
    )
    with pytest.raises(InvalidTag):
        cipher.decrypt(
            nonce,
            ciphertext,
            f"{key_ref}:v1:{other_tenant_id}".encode("ascii"),
        )
