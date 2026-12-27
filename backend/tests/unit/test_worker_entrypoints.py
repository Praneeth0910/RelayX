"""Tests for explicit bounded customer-chat worker entrypoints."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import app.workers.entrypoints as entrypoints
import pytest
from sqlalchemy import create_engine


def test_worker_session_factory_requires_postgresql_engine() -> None:
    engine = create_engine("sqlite://")
    try:
        with pytest.raises(ValueError, match="PostgreSQL Engine"):
            entrypoints.build_worker_session_factory(engine)
    finally:
        engine.dispose()


def test_process_one_customer_turn_invokes_exactly_one_worker(monkeypatch) -> None:
    runtime = SimpleNamespace(persistence=object())
    interpreter = Mock()
    completion = object()
    worker = Mock()
    worker.run_once.return_value = completion
    constructor = Mock(return_value=worker)
    monkeypatch.setattr(entrypoints, "CustomerTurnWorker", constructor)
    now = datetime.now(UTC)
    tenant_id = uuid4()

    result = entrypoints.process_one_customer_turn(
        runtime,
        tenant_id=tenant_id,
        worker_id="acceptance-worker",
        now=now,
        interpreter=interpreter,
    )

    assert result is completion
    constructor.assert_called_once_with(
        persistence=runtime.persistence,
        interpreter=interpreter,
        lease_seconds=60,
    )
    worker.run_once.assert_called_once_with(
        tenant_id=tenant_id,
        worker_id="acceptance-worker",
        now=now,
    )


def test_dispatch_entrypoint_forces_global_writes_off_and_dry_run(monkeypatch) -> None:
    result = object()
    dispatch = Mock(return_value=result)
    monkeypatch.setattr(entrypoints, "dispatch_next_action", dispatch)
    tenant_id = uuid4()
    executor = Mock()

    actual = entrypoints.dispatch_one_action_outbox_item(
        Mock(),
        tenant_id,
        worker_id="acceptance-worker",
        executor=executor,
    )

    assert actual is result
    kwargs = dispatch.call_args.kwargs
    assert kwargs["global_writes_enabled"] is False
    assert kwargs["dry_run"] is True
    assert kwargs["controls"].global_enabled is False
    assert kwargs["controls"].dry_run is True
    assert kwargs["executor"] is executor
    dispatch.assert_called_once()


def test_publish_entrypoint_rejects_unbounded_batch_and_calls_once(monkeypatch) -> None:
    publish = Mock(return_value=3)
    monkeypatch.setattr(entrypoints, "publish_customer_outbound_messages", publish)
    tenant_id = uuid4()
    session_factory = Mock()

    with pytest.raises(ValueError, match="between 1 and 100"):
        entrypoints.publish_customer_messages_once(
            session_factory,
            tenant_id,
            worker_id="acceptance-worker",
            batch_size=101,
        )
    assert publish.call_count == 0

    result = entrypoints.publish_customer_messages_once(
        session_factory,
        tenant_id,
        worker_id="acceptance-worker",
        batch_size=12,
    )
    assert result == 3
    publish.assert_called_once()


def test_reconcile_entrypoint_runs_each_bounded_recovery_once(monkeypatch) -> None:
    recover = Mock(return_value=2)
    human_review = Mock(return_value=1)
    monkeypatch.setattr(entrypoints, "recover_tenant_action_leases", recover)
    monkeypatch.setattr(entrypoints, "route_old_unknown_actions_to_human_review", human_review)
    tenant_id = uuid4()
    session_factory = Mock()
    now = datetime.now(UTC)

    result = entrypoints.reconcile_customer_actions_once(
        session_factory,
        tenant_id,
        now=now,
        batch_size=7,
    )

    assert result.expired_leases_recovered == 2
    assert result.unknown_outcomes_routed_to_human_review == 1
    recover.assert_called_once()
    human_review.assert_called_once()
    assert recover.call_args.kwargs["batch_size"] == 7
    assert human_review.call_args.kwargs["batch_size"] == 7

    with pytest.raises(ValueError, match="cannot be negative"):
        entrypoints.reconcile_customer_actions_once(
            session_factory,
            tenant_id,
            minimum_unknown_age=timedelta(seconds=-1),
        )


def test_process_one_customer_turn_rejects_none_interpreter(monkeypatch) -> None:
    constructor = Mock()
    monkeypatch.setattr(entrypoints, "CustomerTurnWorker", constructor)

    with pytest.raises(ValueError, match="explicitly injected interpreter"):
        entrypoints.process_one_customer_turn(
            SimpleNamespace(persistence=object()),
            tenant_id=uuid4(),
            worker_id="acceptance-worker",
            now=datetime.now(UTC),
            interpreter=None,  # type: ignore[arg-type]
        )

    constructor.assert_not_called()


def test_build_interpreter_is_provider_free_by_default(monkeypatch) -> None:
    provider_loader = Mock()
    monkeypatch.setattr(entrypoints, "import_module", provider_loader)
    settings = SimpleNamespace(
        llm_enabled=False,
        llm_provider=None,
        llm_model=None,
        llm_timeout_seconds=30,
        gemini_api_key=None,
        groq_api_key=None,
    )

    interpreter = entrypoints.build_interpreter(settings)

    assert interpreter._provider is None
    provider_loader.assert_not_called()


def test_build_interpreter_builds_selected_groq_provider(monkeypatch) -> None:
    provider = Mock()
    provider_module = SimpleNamespace(GroqProvider=provider)
    provider_loader = Mock(return_value=provider_module)
    monkeypatch.setattr(entrypoints, "import_module", provider_loader)
    settings = SimpleNamespace(
        llm_enabled=True,
        llm_provider="groq",
        llm_model="openai/gpt-oss-120b",
        llm_timeout_seconds=45,
        gemini_api_key=None,
        groq_api_key=SimpleNamespace(get_secret_value=lambda: "test-groq-key"),
    )

    interpreter = entrypoints.build_interpreter(settings)

    provider_loader.assert_called_once_with("app.integrations.llm.groq_provider")
    provider.assert_called_once_with(
        api_key="test-groq-key",
        model="openai/gpt-oss-120b",
        timeout_seconds=45,
    )
    assert interpreter._provider is provider.return_value


def test_build_interpreter_rejects_missing_provider_credentials() -> None:
    settings = SimpleNamespace(
        llm_enabled=True,
        llm_provider="gemini",
        llm_model=None,
        llm_timeout_seconds=30,
        gemini_api_key=None,
        groq_api_key=None,
    )

    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        entrypoints.build_interpreter(settings)


def test_configured_turn_entrypoint_uses_privacy_gated_interpreter_once(monkeypatch) -> None:
    runtime = SimpleNamespace(persistence=object())
    interpreter = Mock()
    build = Mock(return_value=interpreter)
    worker = Mock()
    completion = object()
    worker.run_once.return_value = completion
    constructor = Mock(return_value=worker)
    monkeypatch.setattr(entrypoints, "build_interpreter", build)
    monkeypatch.setattr(entrypoints, "CustomerTurnWorker", constructor)
    settings = Mock()
    tenant_id = uuid4()
    now = datetime.now(UTC)

    result = entrypoints.process_one_customer_turn_with_configured_interpreter(
        runtime,
        tenant_id=tenant_id,
        worker_id="staging-one-shot",
        now=now,
        settings=settings,
        lease_seconds=45,
    )

    assert result is completion
    build.assert_called_once_with(settings)
    constructor.assert_called_once_with(
        persistence=runtime.persistence,
        interpreter=interpreter,
        lease_seconds=45,
    )
    worker.run_once.assert_called_once_with(
        tenant_id=tenant_id,
        worker_id="staging-one-shot",
        now=now,
    )
