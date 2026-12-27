"""Explicit bounded worker entrypoints for customer-chat acceptance.

These functions perform one bounded unit of work and return. Scheduling and
process lifetime belong to the deployment/orchestrator; this module starts no
background loop, network client, or implicit worker task.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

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


def build_interpreter() -> ConversationInterpreter:
    """Build a :class:`ConversationInterpreter` using the configured LLM provider.

    Reads ``LLM_PROVIDER`` and the relevant API key from the environment.
    Supported providers:

    - ``LLM_PROVIDER=gemini`` + ``GEMINI_API_KEY`` → ``GeminiProvider``
    - ``LLM_PROVIDER=groq``   + ``GROQ_API_KEY``   → ``GroqProvider``

    If a valid provider is configured, a ``ConversationInterpreter`` wrapping
    that provider is returned.  Otherwise a plain
    :class:`ConversationInterpreter` (which will raise
    ``LLMNotConfigured`` at call time) is returned – the caller can decide
    whether that is acceptable.
    """
    import os

    provider_name = os.getenv("LLM_PROVIDER", "").strip().lower()
    if provider_name == "gemini":
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if api_key:
            from importlib import import_module

            provider_module = import_module("app.integrations.llm.gemini_provider")
            provider_class = getattr(provider_module, "GeminiProvider")
            provider = provider_class(api_key=api_key)
            return ConversationInterpreter(provider=provider)
    elif provider_name == "groq":
        api_key = os.getenv("GROQ_API_KEY", "").strip()
        if api_key:
            from importlib import import_module

            provider_module = import_module("app.integrations.llm.groq_provider")
            provider_class = getattr(provider_module, "GroqProvider")
            provider = provider_class(api_key=api_key)
            return ConversationInterpreter(provider=provider)
    return ConversationInterpreter()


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
