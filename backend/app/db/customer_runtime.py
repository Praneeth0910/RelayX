"""Fail-closed composition of PostgreSQL-backed customer-chat providers.

The FastAPI application owns the Engine lifetime. This module composes app-scoped
providers only; it never creates a secret, opens a long-lived Session, or starts a
worker/network task. Key material must be supplied explicitly by the caller.
"""

from __future__ import annotations

import base64
import hmac
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Generic, TypeVar
from uuid import UUID

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.engine import Engine

from app.db.customer_chat_persistence import PostgresCustomerChatPersistence
from app.db.evaluation_persistence import EvaluationPersistence
from app.db.customer_sessions import (
    CustomerCsrfKeyMaterial,
    CustomerCsrfKeyResolver,
    MappingCustomerCsrfKeyResolver,
    PostgresCustomerSessionProvider,
)
from app.services.actions.customer_opt_out import (
    CustomerOptOutActionFactory,
    CustomerOptOutHmacKeyMaterial,
    CustomerOptOutHmacKeyResolver,
    CustomerOptOutPayloadEncryptor,
)
from app.services.actions.customer_payload_encryption import EncryptedCustomerPayload
from app.services.actions.customer_proposal import (
    CustomerProposalActionFactory,
    CustomerProposalHmacKeyMaterial,
    CustomerProposalHmacKeyResolver,
    CustomerProposalPayloadEncryptor,
)
from app.services.customer_chat import (
    CustomerChatService,
    CustomerHmacKeyMaterial,
    CustomerMessageHmacKeyResolver,
    VersionedCustomerMessageKeyDigester,
)

HmacKeyMaterial = TypeVar(
    "HmacKeyMaterial",
    CustomerHmacKeyMaterial,
    CustomerOptOutHmacKeyMaterial,
    CustomerProposalHmacKeyMaterial,
)


class MappingCustomerHmacKeyResolver(Generic[HmacKeyMaterial]):
    """In-memory retained-version key ring populated from the host secret store.

    This class performs no secret retrieval. Callers load the mapping from the
    hosting platform's encrypted secret store at startup; key bytes remain only
    in process memory and are never included in repr.
    """

    def __init__(
        self,
        keys: Mapping[int, HmacKeyMaterial],
        *,
        current_version: int,
    ) -> None:
        if not isinstance(keys, Mapping) or not keys or len(keys) > 8:
            raise ValueError("customer HMAC key ring must contain between one and eight versions")
        copied = dict(keys)
        if (
            isinstance(current_version, bool)
            or not isinstance(current_version, int)
            or current_version < 1
            or any(
                isinstance(version, bool) or not isinstance(version, int) or version < 1
                for version in copied
            )
            or current_version != max(copied)
        ):
            raise ValueError("customer HMAC current version must be the highest retained version")
        for version, material in copied.items():
            if (
                isinstance(version, bool)
                or version < 1
                or not isinstance(
                    material,
                    (
                        CustomerHmacKeyMaterial,
                        CustomerOptOutHmacKeyMaterial,
                        CustomerProposalHmacKeyMaterial,
                    ),
                )
                or material.key_version != version
                or not isinstance(material.secret, bytes)
                or len(material.secret) < 32
            ):
                raise ValueError("customer HMAC key ring contains invalid material")
        self._keys = MappingProxyType(copied)
        self._current_version = current_version

    def current_key(self) -> HmacKeyMaterial:
        return self._keys[self._current_version]

    def key_for(self, key_version: int) -> HmacKeyMaterial:
        try:
            return self._keys[key_version]
        except KeyError:
            raise ValueError("unknown customer HMAC key version") from None

    def key_versions(self) -> tuple[int, ...]:
        return tuple(sorted(self._keys))

    def __repr__(self) -> str:
        return (
            "MappingCustomerHmacKeyResolver("
            f"current_version={self._current_version}, "
            f"versions={self.key_versions()!r})"
        )


@dataclass(frozen=True, slots=True)
class CustomerChatKeyProviders:
    """Explicit purpose-separated key/encryption dependencies.

    Fields are excluded from repr so resolver implementations cannot accidentally
    expose internal key state through this aggregate.
    """

    csrf_key_resolver: CustomerCsrfKeyResolver = field(repr=False)
    message_hmac_key_resolver: CustomerMessageHmacKeyResolver = field(repr=False)
    opt_out_hmac_key_resolver: CustomerOptOutHmacKeyResolver = field(repr=False)
    opt_out_payload_encryptor: CustomerOptOutPayloadEncryptor = field(repr=False)
    proposal_hmac_key_resolver: CustomerProposalHmacKeyResolver = field(repr=False)
    proposal_payload_encryptor: CustomerProposalPayloadEncryptor = field(repr=False)

    def validate(self) -> None:
        """Fail startup unless every purpose-specific provider and retained key works."""
        required = (
            self.csrf_key_resolver,
            self.message_hmac_key_resolver,
            self.opt_out_hmac_key_resolver,
            self.opt_out_payload_encryptor,
            self.proposal_hmac_key_resolver,
            self.proposal_payload_encryptor,
        )
        if any(provider is None for provider in required):
            raise ValueError("customer chat key providers are incomplete")

        # Validate every retained HMAC/CSRF version, then compare both the decoded
        # AES-GCM material and its canonical encoded environment representation against
        # the same purpose set. The env-backed AES wrapper keeps key bytes private and
        # redacts them from repr; representations are created only during validation.
        resolvers = (
            (self.csrf_key_resolver, CustomerCsrfKeyMaterial, "CSRF"),
            (self.message_hmac_key_resolver, CustomerHmacKeyMaterial, "message HMAC"),
            (self.opt_out_hmac_key_resolver, CustomerOptOutHmacKeyMaterial, "STOP HMAC"),
            (self.proposal_hmac_key_resolver, CustomerProposalHmacKeyMaterial, "proposal HMAC"),
        )
        retained_secrets: list[bytes] = []
        try:
            for resolver, material_type, label in resolvers:
                if not all(
                    callable(getattr(resolver, method, None))
                    for method in ("current_key", "key_for", "key_versions")
                ):
                    raise ValueError(f"{label} key resolver is incomplete")
                current = resolver.current_key()
                versions = resolver.key_versions()
                if (
                    not isinstance(current, material_type)
                    or not isinstance(versions, tuple)
                    or not versions
                    or len(versions) > 8
                    or len(versions) != len(set(versions))
                    or any(
                        isinstance(version, bool) or not isinstance(version, int) or version < 1
                        for version in versions
                    )
                    or current.key_version != max(versions)
                    or current.key_version not in versions
                ):
                    raise ValueError(f"{label} key ring is invalid")
                for version in versions:
                    material = resolver.key_for(version)
                    if (
                        not isinstance(material, material_type)
                        or material.key_version != version
                        or not isinstance(material.secret, bytes)
                        or len(material.secret) < 32
                    ):
                        raise ValueError(f"{label} key material is invalid")
                    if any(
                        hmac.compare_digest(material.secret, previous)
                        for previous in retained_secrets
                    ):
                        raise ValueError("customer chat key purposes/versions must be unique")
                    retained_secrets.append(material.secret)
                current_material = resolver.key_for(current.key_version)
                if not hmac.compare_digest(current.secret, current_material.secret):
                    raise ValueError(f"{label} current key does not match retained key ring")

            for label, encryptor in (
                ("STOP AES-GCM", self.opt_out_payload_encryptor),
                ("proposal AES-GCM", self.proposal_payload_encryptor),
            ):
                if isinstance(encryptor, _AesGcmCustomerPayloadEncryptor):
                    material = encryptor._key_material_for_validation()
                    if not isinstance(material, bytes) or len(material) != 32:
                        raise ValueError(f"{label} key material is reused or invalid")
                    encoded_material = base64.urlsafe_b64encode(material).rstrip(b"=")
                    representations = (material, encoded_material)
                    if any(
                        hmac.compare_digest(candidate, previous)
                        for candidate in representations
                        for previous in retained_secrets
                    ):
                        raise ValueError(f"{label} key material is reused or invalid")
                    retained_secrets.extend(representations)
        except Exception:
            raise ValueError("customer chat key material is unavailable or invalid") from None

        if not callable(self.opt_out_payload_encryptor) or not callable(
            self.proposal_payload_encryptor
        ):
            raise ValueError("customer payload encryptor is invalid")


@dataclass(frozen=True, slots=True)
class CustomerChatRuntime:
    """App-scoped providers consumed by the persistent customer web-chat router."""

    session_provider: PostgresCustomerSessionProvider
    persistence: PostgresCustomerChatPersistence
    chat_service: CustomerChatService
    evaluation_persistence: EvaluationPersistence


def build_customer_chat_runtime(
    engine: Engine,
    *,
    keys: CustomerChatKeyProviders,
) -> CustomerChatRuntime:
    """Compose DB-backed route dependencies without secret fallbacks.

    The caller owns and disposes the engine. Providers own short-lived database
    Sessions per operation. No DB Session is held while a key provider, processor,
    encryptor, or network client performs work.
    """
    if not isinstance(engine, Engine) or engine.dialect.name != "postgresql":
        raise ValueError("customer chat requires an application-owned PostgreSQL Engine")
    if not isinstance(keys, CustomerChatKeyProviders):
        raise ValueError("customer chat key providers must be explicitly injected")
    keys.validate()

    session_provider = PostgresCustomerSessionProvider(
        engine,
        csrf_key_resolver=keys.csrf_key_resolver,
    )
    message_key_digester = VersionedCustomerMessageKeyDigester(
        keys.message_hmac_key_resolver,
    )
    opt_out_factory = CustomerOptOutActionFactory(
        key_resolver=keys.opt_out_hmac_key_resolver,
        payload_encryptor=keys.opt_out_payload_encryptor,
    )
    proposal_factory = CustomerProposalActionFactory(
        key_resolver=keys.proposal_hmac_key_resolver,
        payload_encryptor=keys.proposal_payload_encryptor,
    )
    persistence = PostgresCustomerChatPersistence(
        engine,
        opt_out_action_factory=opt_out_factory,
        proposal_action_factory=proposal_factory,
    )
    chat_service = CustomerChatService(
        persistence=persistence,
        key_digester=message_key_digester,
    )
    evaluation_persistence = EvaluationPersistence(
        engine=engine,
        proposal_action_factory=proposal_factory,
        opt_out_action_factory=opt_out_factory,
    )
    return CustomerChatRuntime(
        session_provider=session_provider,
        persistence=persistence,
        chat_service=chat_service,
        evaluation_persistence=evaluation_persistence,
    )


def _read_env_secret(env: Mapping[str, str], name: str) -> bytes:
    raw = env.get(name, "")
    if not raw or len(raw.encode("utf-8")) < 32:
        raise ValueError(f"{name} must be set and at least 32 bytes")
    return raw.encode("utf-8")


def _decode_aesgcm_key(env: Mapping[str, str], name: str) -> bytes:
    """Decode one canonical 32-byte base64url key without permissive character skipping."""
    raw = env.get(name, "")
    if not isinstance(raw, str) or re.fullmatch(r"[A-Za-z0-9_-]{43}", raw) is None:
        raise ValueError(f"{name} must be canonical unpadded base64url for exactly 32 bytes")
    padded = raw + "=" * (-len(raw) % 4)
    try:
        key_bytes = base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)
    except Exception:
        raise ValueError(
            f"{name} must be canonical unpadded base64url for exactly 32 bytes"
        ) from None
    canonical = base64.urlsafe_b64encode(key_bytes).decode("ascii").rstrip("=")
    if len(key_bytes) != 32 or not hmac.compare_digest(canonical, raw):
        raise ValueError(f"{name} must be canonical unpadded base64url for exactly 32 bytes")
    return key_bytes


class _AesGcmCustomerPayloadEncryptor:
    """Callable AES-GCM adapter with private key bytes and a redacted repr."""

    __slots__ = ("__cipher", "__key_bytes", "__key_ref", "__key_version")

    def __init__(self, key_bytes: bytes, *, key_ref: str, key_version: int) -> None:
        if not isinstance(key_bytes, bytes) or len(key_bytes) != 32:
            raise ValueError("customer AES-GCM key material is invalid")
        self.__cipher = AESGCM(key_bytes)
        self.__key_bytes = bytes(key_bytes)
        self.__key_ref = key_ref
        self.__key_version = key_version

    def __call__(self, tenant_id: UUID, plaintext: bytes) -> EncryptedCustomerPayload:
        nonce = os.urandom(12)
        aad = f"{self.__key_ref}:v{self.__key_version}:{tenant_id}".encode("ascii")
        ciphertext = nonce + self.__cipher.encrypt(nonce, plaintext, aad)
        return EncryptedCustomerPayload(
            ciphertext=ciphertext,
            key_ref=self.__key_ref,
            key_version=self.__key_version,
        )

    @property
    def key_version(self) -> int:
        """Non-secret version metadata for tests and diagnostics."""
        return self.__key_version

    @property
    def key_ref(self) -> str:
        """Non-secret logical key reference."""
        return self.__key_ref

    def _key_material_for_validation(self) -> bytes:
        """Internal construction-time check; never include this value in logs/repr."""
        return self.__key_bytes

    def __repr__(self) -> str:
        return (
            "_AesGcmCustomerPayloadEncryptor("
            f"key_ref={self.__key_ref!r}, key_version={self.__key_version}, "
            "key_material=<redacted>)"
        )


def _build_aesgcm_encryptor(
    key_bytes: bytes,
    *,
    key_ref: str,
    key_version: int = 1,
) -> CustomerOptOutPayloadEncryptor:
    return _AesGcmCustomerPayloadEncryptor(
        key_bytes,
        key_ref=key_ref,
        key_version=key_version,
    )


def load_customer_chat_key_providers_from_env(
    env: Mapping[str, str] | None = None,
) -> CustomerChatKeyProviders:
    """Load purpose-separated non-production customer chat key providers from env.

    Raises ValueError if any required key is missing, too short, malformed, or reused
    across purposes. Never logs or returns raw secret values in error messages.
    """
    source = os.environ if env is None else env
    # This local environment profile intentionally exposes one retained version only.
    # It is not a rotation ring or a substitute for the future cloud key provider.
    csrf_secret = _read_env_secret(source, "RELAYX_CUSTOMER_CSRF_KEY")
    message_hmac_secret = _read_env_secret(source, "RELAYX_CUSTOMER_MESSAGE_HMAC_KEY")
    opt_out_hmac_secret = _read_env_secret(source, "RELAYX_CUSTOMER_OPT_OUT_HMAC_KEY")
    proposal_hmac_secret = _read_env_secret(source, "RELAYX_CUSTOMER_PROPOSAL_HMAC_KEY")
    opt_out_encryption_key = _decode_aesgcm_key(source, "RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY")
    proposal_encryption_key = _decode_aesgcm_key(source, "RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY")

    opt_out_encoded_material = base64.urlsafe_b64encode(opt_out_encryption_key).rstrip(b"=")
    proposal_encoded_material = base64.urlsafe_b64encode(proposal_encryption_key).rstrip(b"=")
    purpose_materials = (
        csrf_secret,
        message_hmac_secret,
        opt_out_hmac_secret,
        opt_out_encryption_key,
        opt_out_encoded_material,
        proposal_hmac_secret,
        proposal_encryption_key,
        proposal_encoded_material,
    )
    for index, material in enumerate(purpose_materials):
        if any(hmac.compare_digest(material, earlier) for earlier in purpose_materials[:index]):
            raise ValueError("customer chat purpose keys must use distinct material")

    providers = CustomerChatKeyProviders(
        csrf_key_resolver=MappingCustomerCsrfKeyResolver(
            current_version=1,
            keys={1: csrf_secret},
        ),
        message_hmac_key_resolver=MappingCustomerHmacKeyResolver(
            {1: CustomerHmacKeyMaterial(key_version=1, secret=message_hmac_secret)},
            current_version=1,
        ),
        opt_out_hmac_key_resolver=MappingCustomerHmacKeyResolver(
            {1: CustomerOptOutHmacKeyMaterial(key_version=1, secret=opt_out_hmac_secret)},
            current_version=1,
        ),
        opt_out_payload_encryptor=_build_aesgcm_encryptor(
            opt_out_encryption_key,
            key_ref="env:customer-opt-out",
        ),
        proposal_hmac_key_resolver=MappingCustomerHmacKeyResolver(
            {1: CustomerProposalHmacKeyMaterial(key_version=1, secret=proposal_hmac_secret)},
            current_version=1,
        ),
        proposal_payload_encryptor=_build_aesgcm_encryptor(
            proposal_encryption_key,
            key_ref="env:customer-proposal",
        ),
    )
    providers.validate()
    return providers
