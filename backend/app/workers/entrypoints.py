"""Explicit bounded worker entrypoints for customer-chat acceptance.

These functions perform one bounded unit of work and return. Scheduling and
process lifetime belong to the deployment/orchestrator; this module starts no
background loop, network client, or implicit worker task.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from importlib import import_module
from uuid import UUID

from app.core.config import Settings, get_settings
from app.db.customer_runtime import CustomerChatRuntime
from app.domain.customer_chat_contracts import CustomerTurnCompletion
from app.integrations.llm.client import ConversationInterpreter
from app.services.actions.dispatcher import ActionDispatchRun
from app.services.actions.write_controls import WriteControlSnapshot
from app.workers.process_customer_turns import CustomerTurnWorker
from app.workers.process_outbox import ActionExecutor, dispatch_next_action
from app.workers.publish_customer_chat import publish_customer_outbound_messages
from app.workers.reconcile_actions import (
    recover_tenant_action_leases,
    route_old_unknown_actions_to_human_review,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

SessionFactory = Callable[[], Session]


@dataclass(frozen=True, slots=True)
class ActionReconciliationRun:
    """Bounded reconciliation counts; unknown outcomes are only escalated."""

    expired_leases_recovered: int
    unknown_outcomes_routed_to_human_review: int


def build_worker_session_factory(engine: Engine) -> SessionFactory:
    """Build short-lived Sessions bound to the lifespan-owned PostgreSQL Engine."""

    if not isinstance(engine, Engine) or engine.dialect.name != "postgresql":
        raise ValueError("worker entrypoints require an application-owned PostgreSQL Engine")
    return sessionmaker(bind=engine, expire_on_commit=False)


def build_interpreter(settings: Settings | None = None) -> ConversationInterpreter:
    """Build a provider only when the explicit LLM feature flag is enabled.

    The default is an unconfigured interpreter. A selected provider with missing
    credentials is a configuration error, never a silent deterministic fallback.
    The local judge demo does not call this factory and remains provider-free.
    """
    runtime_settings = settings or get_settings()
    if not runtime_settings.llm_enabled:
        return ConversationInterpreter()

    provider_name = runtime_settings.llm_provider
    if provider_name == "gemini":
        key = runtime_settings.gemini_api_key
        if key is None:
            raise RuntimeError("GEMINI_API_KEY is required when Gemini is enabled")
        provider_module = import_module("app.integrations.llm.gemini_provider")
        provider_class = getattr(provider_module, "GeminiProvider")
        provider = provider_class(
            api_key=key.get_secret_value(),
            model=runtime_settings.llm_model or "gemini-helium",
            timeout_seconds=runtime_settings.llm_timeout_seconds,
        )
        return ConversationInterpreter(provider=provider)

    if provider_name == "groq":
        key = runtime_settings.groq_api_key
        if key is None:
            raise RuntimeError("GROQ_API_KEY is required when Groq is enabled")
        provider_module = import_module("app.integrations.llm.groq_provider")
        provider_class = getattr(provider_module, "GroqProvider")
        provider = provider_class(
            api_key=key.get_secret_value(),
            model=runtime_settings.llm_model or "openai/gpt-oss-120b",
            timeout_seconds=runtime_settings.llm_timeout_seconds,
        )
        return ConversationInterpreter(provider=provider)

    raise RuntimeError("LLM_PROVIDER must be gemini or groq when LLM_ENABLED=true")


def process_one_customer_turn(
    runtime: CustomerChatRuntime,
    *,
    tenant_id: UUID,
    worker_id: str,
    now: datetime,
    interpreter: ConversationInterpreter,
    lease_seconds: int = 60,
) -> CustomerTurnCompletion | None:
    """Process one turn using a caller-supplied interpreter; never constructs one implicitly."""

    if interpreter is None:
        raise ValueError("process_one_customer_turn requires an explicitly injected interpreter")
    worker = CustomerTurnWorker(
        persistence=runtime.persistence,
        interpreter=interpreter,
        lease_seconds=lease_seconds,
    )
    return worker.run_once(tenant_id=tenant_id, worker_id=worker_id, now=now)


def process_one_customer_turn_with_configured_interpreter(
    runtime: CustomerChatRuntime,
    *,
    tenant_id: UUID,
    worker_id: str,
    now: datetime,
    settings: Settings | None = None,
    lease_seconds: int = 60,
) -> CustomerTurnCompletion | None:
    """Run one customer turn with the explicitly configured, privacy-gated interpreter.

    This is a bounded staging-worker composition seam, not a scheduler or loop.
    LLM provider construction is still disabled by default and Settings refuses
    activation until staging, ADDR-01 and provider privacy approvals are set.
    """
    interpreter = build_interpreter(settings)
    worker = CustomerTurnWorker(
        persistence=runtime.persistence,
        interpreter=interpreter,
        lease_seconds=lease_seconds,
    )
    return worker.run_once(
        tenant_id=tenant_id,
        worker_id=worker_id,
        now=now,
    )


def dispatch_one_action_outbox_item(
    session_factory: SessionFactory,
    tenant_id: UUID,
    *,
    worker_id: str,
    executor: ActionExecutor,
    outbox_id: UUID | None = None,
    now: datetime | None = None,
) -> ActionDispatchRun:
    """Run the accepted dispatcher once with globally disabled, dry-run controls.

    This entrypoint never constructs a TMS writer and cannot enable live writes.
    Fake executors belong only in isolated acceptance tests at the dispatcher
    boundary; production runtime controls remain separately gated.
    """

    return dispatch_next_action(
        session_factory,
        tenant_id,
        worker_id=worker_id,
        controls=WriteControlSnapshot(),
        executor=executor,
        global_writes_enabled=False,
        dry_run=True,
        outbox_id=outbox_id,
        now=now,
    )


def publish_customer_messages_once(
    session_factory: SessionFactory,
    tenant_id: UUID,
    *,
    worker_id: str,
    now: datetime | None = None,
    batch_size: int = 25,
) -> int:
    """Publish at most 100 queued web-chat messages into the authenticated read model."""

    if (
        isinstance(batch_size, bool)
        or not isinstance(batch_size, int)
        or not 1 <= batch_size <= 100
    ):
        raise ValueError("batch_size must be an integer between 1 and 100")
    return publish_customer_outbound_messages(
        session_factory,
        tenant_id,
        worker_id=worker_id,
        now=now,
        batch_size=batch_size,
    )


def reconcile_customer_actions_once(
    session_factory: SessionFactory,
    tenant_id: UUID,
    *,
    now: datetime | None = None,
    minimum_unknown_age: timedelta = timedelta(minutes=2),
    batch_size: int = 25,
) -> ActionReconciliationRun:
    """Recover a bounded set of expired leases and route unknown outcomes to humans."""

    if (
        isinstance(batch_size, bool)
        or not isinstance(batch_size, int)
        or not 1 <= batch_size <= 100
    ):
        raise ValueError("batch_size must be an integer between 1 and 100")
    if minimum_unknown_age < timedelta(0):
        raise ValueError("minimum_unknown_age cannot be negative")

    recovered = recover_tenant_action_leases(
        session_factory,
        tenant_id,
        batch_size=batch_size,
        now=now,
    )
    sent_to_human = route_old_unknown_actions_to_human_review(
        session_factory,
        tenant_id,
        minimum_age=minimum_unknown_age,
        batch_size=batch_size,
        now=now,
    )
    return ActionReconciliationRun(
        expired_leases_recovered=recovered,
        unknown_outcomes_routed_to_human_review=sent_to_human,
    )
