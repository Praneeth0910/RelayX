"""Run one bounded local judge-demo processing batch and exit.

This command is invoked manually after a customer message is submitted. It
processes at most a caller-bounded number of synthetic customer turns, publishes
a bounded number of web-chat messages into the local read model, and exits.
It never starts a scheduler, daemon, TMS dispatcher, or external provider.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.customer_runtime import (
    build_customer_chat_runtime,
    load_customer_chat_key_providers_from_env,
)
from app.db.session import build_engine
from app.integrations.llm.client import ConversationInterpreter
from app.workers.process_customer_turns import CustomerTurnWorker
from app.workers.publish_customer_chat import publish_customer_outbound_messages

SessionFactory = Callable[[], Session]
DemoPublisher = Callable[..., int]
_MAX_TURNS = 25
_MAX_PUBLISH = 100


def run_bounded_demo_batch(
    turn_worker: CustomerTurnWorker,
    session_factory: SessionFactory,
    tenant_id: UUID,
    *,
    max_turns: int = 10,
    publish_limit: int = 25,
    publisher: DemoPublisher = publish_customer_outbound_messages,
) -> tuple[int, int]:
    """Process a finite turn batch and publish a finite web-chat batch once."""

    if not isinstance(tenant_id, UUID):
        raise ValueError("tenant_id must be a UUID")
    if (
        isinstance(max_turns, bool)
        or not isinstance(max_turns, int)
        or not 1 <= max_turns <= _MAX_TURNS
    ):
        raise ValueError(f"max_turns must be an integer between 1 and {_MAX_TURNS}")
    if (
        isinstance(publish_limit, bool)
        or not isinstance(publish_limit, int)
        or not 1 <= publish_limit <= _MAX_PUBLISH
    ):
        raise ValueError(f"publish_limit must be an integer between 1 and {_MAX_PUBLISH}")
    if not callable(publisher):
        raise ValueError("publisher must be callable")

    processed = 0
    for _ in range(max_turns):
        completion = turn_worker.run_once(
            tenant_id=tenant_id,
            worker_id="relayx-local-demo-turn-once",
            now=datetime.now(UTC),
        )
        if completion is None:
            break
        processed += 1

    published = publisher(
        session_factory,
        tenant_id,
        worker_id="relayx-local-demo-web-chat-once",
        now=datetime.now(UTC),
        batch_size=publish_limit,
    )
    return processed, published


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Process one bounded batch of local synthetic RelayX demo work, then exit."
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=10,
        help=f"Maximum customer turns for this invocation (1-{_MAX_TURNS}; default: 10).",
    )
    parser.add_argument(
        "--publish-limit",
        type=int,
        default=25,
        help=f"Maximum web-chat messages to publish (1-{_MAX_PUBLISH}; default: 25).",
    )
    args = parser.parse_args()

    settings = get_settings()
    if (
        not settings.demo_mode
        or settings.app_env != "local"
        or settings.demo_tenant_id is None
        or not settings.customer_chat_acceptance_enabled
        or settings.tms_writes_enabled
        or not settings.tms_dry_run
        or settings.enable_eval_endpoints
        or settings.evaluation_global_writes_enabled
    ):
        raise SystemExit("Refusing to run outside the constrained local demo profile.")

    engine = build_engine(settings.database_url)
    try:
        keys = load_customer_chat_key_providers_from_env()
        runtime = build_customer_chat_runtime(engine, keys=keys)
        from app.workers.entrypoints import build_worker_session_factory

        session_factory = build_worker_session_factory(engine)
        # No provider is injected. The deterministic parser handles the one
        # supported command; unavailable interpretation fails closed to review.
        turn_worker = CustomerTurnWorker(
            persistence=runtime.persistence,
            interpreter=ConversationInterpreter(),
            lease_seconds=60,
            deterministic_first=True,
        )
        processed, published = run_bounded_demo_batch(
            turn_worker,
            session_factory,
            settings.demo_tenant_id,
            max_turns=args.max_turns,
            publish_limit=args.publish_limit,
        )
    finally:
        engine.dispose()

    print(f"Processed turns: {processed}")
    print(f"Published web-chat messages: {published}")
    print("One-shot execution complete; no worker or scheduler remains running.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
