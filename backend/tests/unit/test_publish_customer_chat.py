"""Tests for durable customer web-chat outbox publication."""

from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy.dialects import postgresql

import app.workers.publish_customer_chat as publisher

NOW = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)


class _Rows:
    def __init__(self, values):
        self._values = values

    def all(self):
        return self._values


class _FakeSession:
    def __init__(self, *, candidates=(), outbox=None):
        self.candidates = list(candidates)
        self.outbox = outbox
        self.flushed = False
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def begin(self):
        return nullcontext()

    def execute(self, statement):
        self.statements.append(statement)
        return _Rows(self.candidates)

    def scalar(self, _statement):
        return self.outbox

    def flush(self):
        self.flushed = True


def test_publish_customer_outbound_messages_commits_available_read_model(
    monkeypatch,
) -> None:
    tenant_id = uuid4()
    customer_reference_id = uuid4()
    message_id = uuid4()
    outbox_id = uuid4()
    outbox = SimpleNamespace(
        id=outbox_id,
        status="LEASED",
        lease_owner="web-chat-publisher",
        lease_expires_at=NOW + timedelta(seconds=30),
        fencing_token=7,
        published_at=None,
    )
    discovery_session = _FakeSession(candidates=[(message_id, customer_reference_id)])
    claim_session = _FakeSession(outbox=outbox)
    sessions = iter((discovery_session, claim_session))
    monkeypatch.setattr(publisher, "set_tenant_context", lambda *_args: None)
    claims = []

    def claim(_session, **kwargs):
        claims.append(kwargs)
        return SimpleNamespace(
            outbox_id=outbox_id,
            lease_owner="web-chat-publisher",
            fencing_token=7,
        )

    monkeypatch.setattr(publisher, "claim_customer_outbound_message", claim)

    published = publisher.publish_customer_outbound_messages(
        lambda: next(sessions),
        tenant_id,
        worker_id="web-chat-publisher",
        now=NOW,
    )

    assert published == 1
    assert claims == [
        {
            "tenant_id": tenant_id,
            "customer_reference_id": customer_reference_id,
            "message_id": message_id,
            "worker_id": "web-chat-publisher",
            "now": NOW,
        }
    ]
    assert outbox.status == "PUBLISHED"
    assert outbox.published_at == NOW
    assert outbox.lease_owner is None
    assert outbox.lease_expires_at is None
    assert claim_session.flushed is True


def test_publish_customer_outbound_messages_does_not_publish_failed_claim(
    monkeypatch,
) -> None:
    tenant_id = uuid4()
    discovery_session = _FakeSession(candidates=[(uuid4(), uuid4())])
    claim_session = _FakeSession()
    sessions = iter((discovery_session, claim_session))
    monkeypatch.setattr(publisher, "set_tenant_context", lambda *_args: None)
    monkeypatch.setattr(
        publisher,
        "claim_customer_outbound_message",
        lambda *_args, **_kwargs: None,
    )

    published = publisher.publish_customer_outbound_messages(
        lambda: next(sessions),
        tenant_id,
        worker_id="web-chat-publisher",
        now=NOW,
    )

    assert published == 0
    assert claim_session.flushed is False


def test_publish_customer_outbound_messages_filters_future_available_events(
    monkeypatch,
) -> None:
    discovery_session = _FakeSession()
    monkeypatch.setattr(publisher, "set_tenant_context", lambda *_args: None)

    published = publisher.publish_customer_outbound_messages(
        lambda: discovery_session,
        uuid4(),
        worker_id="web-chat-publisher",
        now=NOW,
    )

    assert published == 0
    statement = discovery_session.statements[0]
    compiled = statement.compile(dialect=postgresql.dialect())
    assert "outbox_events.available_at <=" in str(compiled)
    assert NOW in compiled.params.values()


def test_publish_customer_outbound_messages_validates_worker_input() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        publisher.publish_customer_outbound_messages(
            lambda: _FakeSession(),
            uuid4(),
            worker_id="web-chat-publisher",
            now=datetime(2026, 12, 25, 10, 0),
        )

    with pytest.raises(ValueError, match="batch_size"):
        publisher.publish_customer_outbound_messages(
            lambda: _FakeSession(),
            uuid4(),
            worker_id="web-chat-publisher",
            now=NOW,
            batch_size=0,
        )
