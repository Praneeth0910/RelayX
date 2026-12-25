"""Fail-closed composition of PostgreSQL-backed customer-chat providers.

The FastAPI application owns the Engine lifetime. This module composes app-scoped
providers only; it never creates a secret, opens a long-lived Session, or starts a
worker/network task. Key material must be supplied explicitly by the caller.
"""

from __future__ import annotations

import hmac
from dataclasses import dataclass, field

from sqlalchemy.engine import Engine

from app.db.customer_chat_persistence import PostgresCustomerChatPersistence
from app.db.customer_sessions import (
    CustomerCsrfKeyMaterial,
    CustomerCsrfKeyResolver,
    PostgresCustomerSessionProvider,
)
from app.services.actions.customer_opt_out import (
    CustomerOptOutActionFactory,
    CustomerOptOutHmacKeyMaterial,
    CustomerOptOutHmacKeyResolver,
    CustomerOptOutPayloadEncryptor,
)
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
        """Fail startup unless every purpose-specific provider is usable."""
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

        if not callable(getattr(self.csrf_key_resolver, "current_key", None)) or not callable(
            getattr(self.csrf_key_resolver, "key_for", None)
        ):
            raise ValueError("customer chat CSRF key resolver is invalid")
        if not callable(getattr(self.message_hmac_key_resolver, "current_key", None)):
            raise ValueError("customer message HMAC key resolver is invalid")
        if not callable(getattr(self.opt_out_hmac_key_resolver, "current_key", None)):
            raise ValueError("customer opt-out HMAC key resolver is invalid")
        if not callable(getattr(self.proposal_hmac_key_resolver, "current_key", None)):
            raise ValueError("customer proposal HMAC key resolver is invalid")
        if not callable(self.opt_out_payload_encryptor) or not callable(
            self.proposal_payload_encryptor
        ):
            raise ValueError("customer payload encryptor is invalid")

        try:
            csrf = self.csrf_key_resolver.current_key()
            message = self.message_hmac_key_resolver.current_key()
            opt_out = self.opt_out_hmac_key_resolver.current_key()
            proposal = self.proposal_hmac_key_resolver.current_key()
            retained_csrf = self.csrf_key_resolver.key_for(csrf.key_version)
        except Exception:
            raise ValueError("customer chat key material is unavailable") from None

        if (
            not isinstance(csrf, CustomerCsrfKeyMaterial)
            or not isinstance(retained_csrf, CustomerCsrfKeyMaterial)
            or retained_csrf.key_version != csrf.key_version
            or not isinstance(message, CustomerHmacKeyMaterial)
            or not isinstance(opt_out, CustomerOptOutHmacKeyMaterial)
            or not isinstance(proposal, CustomerProposalHmacKeyMaterial)
        ):
            raise ValueError("customer chat key material is invalid")

        purpose_keys = (
            csrf.secret,
            message.secret,
            opt_out.secret,
            proposal.secret,
        )
        for index, secret in enumerate(purpose_keys):
            if not isinstance(secret, bytes) or len(secret) < 32:
                raise ValueError("customer chat key material is invalid")
            if any(hmac.compare_digest(secret, previous) for previous in purpose_keys[:index]):
                raise ValueError("customer chat key purposes must not share key material")


@dataclass(frozen=True, slots=True)
class CustomerChatRuntime:
    """App-scoped providers consumed by the persistent customer web-chat router."""

    session_provider: PostgresCustomerSessionProvider
    persistence: PostgresCustomerChatPersistence
    chat_service: CustomerChatService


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
    return CustomerChatRuntime(
        session_provider=session_provider,
        persistence=persistence,
        chat_service=chat_service,
    )
