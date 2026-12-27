"""Opt-in local demo worker: deterministic customer turns + web-chat read-model publish only.

This process deliberately does not import or call an LLM provider, TMS writer,
Action dispatcher, evaluation executor, or external messaging provider.
"""

from __future__ import annotations

import logging
import time
from datetime import UTC, datetime

from app.core.config import get_settings
from app.db.customer_runtime import (
    build_customer_chat_runtime,
    load_customer_chat_key_providers_from_env,
)
from app.db.session import build_engine
from app.integrations.llm.client import ConversationInterpreter
from app.workers.entrypoints import build_worker_session_factory
from app.workers.process_customer_turns import CustomerTurnWorker
from app.workers.publish_customer_chat import publish_customer_outbound_messages

LOGGER = logging.getLogger("relayx.demo.worker")


def main() -> None:
    settings = get_settings()
    if (
        not settings.demo_mode
        or settings.app_env != "local"
        or settings.demo_tenant_id is None
        or not settings.customer_chat_acceptance_enabled
        or settings.tms_writes_enabled
        or not settings.tms_dry_run
        or settings.enable_eval_endpoints
    ):
        raise SystemExit("Refusing to start outside the constrained local demo profile.")

    engine = build_engine(settings.database_url)
    try:
        keys = load_customer_chat_key_providers_from_env()
        runtime = build_customer_chat_runtime(engine, keys=keys)
        session_factory = build_worker_session_factory(engine)

        # No provider is injected. Only the narrow deterministic reattempt
        # command can create a proposal; unsupported text fails closed to review.
        turn_worker = CustomerTurnWorker(
            persistence=runtime.persistence,
            interpreter=ConversationInterpreter(),
            lease_seconds=60,
            deterministic_first=True,
        )
        tenant_id = settings.demo_tenant_id
        LOGGER.info("local demo worker started; external providers and TMS writes are disabled")

        while True:
            processed = 0
            try:
                for _ in range(25):
                    completion = turn_worker.run_once(
                        tenant_id=tenant_id,
                        worker_id="relayx-local-demo-turn-worker",
                        now=datetime.now(UTC),
                    )
                    if completion is None:
                        break
                    processed += 1

                published = publish_customer_outbound_messages(
                    session_factory,
                    tenant_id,
                    worker_id="relayx-local-demo-web-chat-publisher",
                    now=datetime.now(UTC),
                    batch_size=25,
                )
                if processed or published:
                    LOGGER.info(
                        "local demo tick complete; processed_turns=%d published_web_chat_messages=%d",
                        processed,
                        published,
                    )
            except Exception as exc:
                # Keep logs useful without emitting customer text, identifiers,
                # exception payloads, or connection details.
                LOGGER.warning(
                    "local demo worker iteration failed; error_class=%s", type(exc).__name__
                )

            time.sleep(1.0)
    except KeyboardInterrupt:
        LOGGER.info("local demo worker stopped")
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
