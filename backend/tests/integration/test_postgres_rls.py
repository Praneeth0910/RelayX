"""PostgreSQL-only tenant isolation and append-only integration tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from app.core.config import get_settings
from app.db.models import (
    Action,
    AuditEvent,
    Brand,
    ConsentRecord,
    Conversation,
    ConversationOutcome,
    CustomerReference,
    HumanIntervention,
    Message,
    NdrEvent,
    NdrIngestionOutbox,
    NdrIngestionReceipt,
    Shipment,
    Tenant,
)
from app.db.session import build_engine
from app.services.ingestion.identity import build_ndr_fingerprints, normalized_payload_hash
from app.services.ingestion.ndr import NdrIngestionCandidate, record_ndr_event
from app.services.ingestion.outbox import (
    NdrOutboxLeaseError,
    claim_ndr_outbox_items,
    complete_ndr_outbox_item,
    retry_ndr_outbox_item,
)
from pydantic import SecretStr
from sqlalchemy import func, insert, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session


@pytest.fixture(scope="module")
def postgres_engine() -> Engine:
    engine = build_engine(get_settings().database_url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:
        engine.dispose()
        if (
            get_settings().app_env == "test"
            and __import__("os").environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1"
        ):
            pytest.fail(f"PostgreSQL integration tests are required but DB is unavailable: {exc}")
        pytest.skip(f"PostgreSQL integration database unavailable: {exc}")
    yield engine
    engine.dispose()


@pytest.fixture
def tenant_pair(postgres_engine: Engine) -> tuple:
    tenant_a, tenant_b = uuid4(), uuid4()
    brand_a, brand_b = uuid4(), uuid4()

    for tenant_id, brand_id in ((tenant_a, brand_a), (tenant_b, brand_b)):
        with postgres_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_id)},
            )
            connection.execute(
                insert(Tenant).values(
                    id=tenant_id,
                    name=f"test-{tenant_id}",
                    tms_secret_ref="secret://test-only-placeholder",
                )
            )
            connection.execute(
                insert(Brand).values(
                    id=brand_id,
                    tenant_id=tenant_id,
                    name=f"brand-{brand_id}",
                    allowed_actions=[],
                    supported_languages=["en", "hi", "hinglish", "ta"],
                    config={},
                )
            )

    # Use unique tenant UUIDs per test and leave rows in the disposable test DB.
    # Append-only evidence triggers must also apply to FK cascades; teardown must
    # not bypass the audit trail by deleting parent tenants.
    yield (tenant_a, tenant_b, brand_a, brand_b)


def _set_tenant(session: Session, tenant_id) -> None:
    session.execute(
        text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
        {"tenant_id": str(tenant_id)},
    )


def test_tenant_a_cannot_read_tenant_b_rows(postgres_engine: Engine, tenant_pair: tuple) -> None:
    tenant_a, tenant_b, brand_a, brand_b = tenant_pair
    with Session(postgres_engine) as session, session.begin():
        _set_tenant(session, tenant_a)
        visible = set(session.scalars(select(Brand.id)).all())

    assert brand_a in visible
    assert brand_b not in visible
    assert tenant_b != tenant_a


def test_tenant_a_cannot_write_tenant_b_rows(postgres_engine: Engine, tenant_pair: tuple) -> None:
    tenant_a, tenant_b, _, _ = tenant_pair
    new_brand_id = uuid4()

    with pytest.raises(DBAPIError):
        with postgres_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_a)},
            )
            connection.execute(
                insert(Brand).values(
                    id=new_brand_id,
                    tenant_id=tenant_b,
                    name=f"unauthorized-{new_brand_id}",
                    allowed_actions=[],
                    supported_languages=["en"],
                    config={},
                )
            )


def test_missing_tenant_context_returns_no_rows(postgres_engine: Engine) -> None:
    with postgres_engine.connect() as connection:
        with connection.begin():
            count = connection.execute(select(func.count()).select_from(Brand)).scalar_one()

    assert count == 0


def test_transaction_local_tenant_context_does_not_leak(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    tenant_a, _, brand_a, _ = tenant_pair
    with postgres_engine.connect() as connection:
        with connection.begin():
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_a)},
            )
            visible = set(connection.execute(select(Brand.id)).scalars().all())
        assert brand_a in visible

        # Reuse the same physical connection in a new transaction without a
        # tenant setting. SET LOCAL/set_config(..., true) must have reset.
        with connection.begin():
            visible_without_context = set(connection.execute(select(Brand.id)).scalars().all())
        assert visible_without_context == set()


def test_append_only_audit_events_reject_updates(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    tenant_a, _, _, _ = tenant_pair
    event_id = uuid4()
    with postgres_engine.begin() as connection:
        connection.execute(
            text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_a)},
        )
        connection.execute(
            insert(AuditEvent).values(
                id=event_id,
                tenant_id=tenant_a,
                actor_type="SYSTEM",
                actor_id="phase1-test",
                entity_type="TEST",
                entity_id=uuid4(),
                event_type="CREATED",
                before_redacted=None,
                after_redacted={"safe": True},
            )
        )

    with pytest.raises(DBAPIError):
        with postgres_engine.begin() as connection:
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_a)},
            )
            connection.execute(
                update(AuditEvent).where(AuditEvent.id == event_id).values(event_type="TAMPERED")
            )


def test_ndr_ingestion_records_duplicate_and_conflict_without_duplicate_work(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    tenant_a, tenant_b, brand_a, _ = tenant_pair
    occurred_at = datetime(2026, 12, 24, 10, 0, tzinfo=UTC)
    attempted_at = datetime(2026, 12, 24, 9, 55, tzinfo=UTC)
    fingerprints = build_ndr_fingerprints(
        tenant_a,
        b"stable-provider-identity-fixture",
        keys={1: SecretStr("integration-only-fingerprint-key-v1")},
        primary_key_version=1,
    )

    with Session(postgres_engine) as session:
        with session.begin():
            _set_tenant(session, tenant_a)
            shipment = Shipment(
                tenant_id=tenant_a,
                brand_id=brand_a,
                awb_ciphertext=b"encrypted-awb-test-fixture",
                awb_lookup_hmac=b"z" * 32,
                tms_status="NDR",
            )
            session.add(shipment)
            session.flush()

            def build_candidate(source: str, reason: str) -> NdrIngestionCandidate:
                payload_hash = normalized_payload_hash(
                    reason_code=reason,
                    attempt_no=1,
                    attempted_at=attempted_at,
                    occurred_at=occurred_at,
                )
                return NdrIngestionCandidate(
                    tenant_id=tenant_a,
                    shipment_id=shipment.id,
                    source=source,
                    reason_code=reason,
                    attempt_no=1,
                    attempted_at=attempted_at,
                    occurred_at=occurred_at,
                    fingerprints=[
                        {"key_version": item.key_version, "digest": item.digest}
                        for item in fingerprints.fingerprints
                    ],
                    primary_fingerprint_key_version=1,
                    normalized_payload_hash=payload_hash,
                )

            accepted = record_ndr_event(session, build_candidate("POLL", "CUSTOMER_UNAVAILABLE"))
            duplicate = record_ndr_event(session, build_candidate("POLL", "CUSTOMER_UNAVAILABLE"))
            conflict = record_ndr_event(session, build_candidate("POLL", "ADDRESS_ISSUE"))

            assert accepted.disposition == "ACCEPTED"
            assert accepted.outbox_id is not None
            assert duplicate.disposition == "DUPLICATE"
            assert duplicate.outbox_id is None
            assert conflict.disposition == "CONFLICT"
            assert conflict.outbox_id is None
            assert session.scalar(select(func.count()).select_from(NdrEvent)) == 1
            assert session.scalar(select(func.count()).select_from(NdrIngestionReceipt)) == 3
            assert session.scalar(select(func.count()).select_from(NdrIngestionOutbox)) == 1
            receipt_id = accepted.receipt_id

        session.expunge_all()
        with session.begin():
            _set_tenant(session, tenant_b)
            assert session.get(NdrIngestionReceipt, receipt_id) is None
            assert session.scalar(select(func.count()).select_from(NdrIngestionOutbox)) == 0

        with pytest.raises(DBAPIError):
            with session.begin():
                _set_tenant(session, tenant_a)
                session.execute(
                    update(NdrIngestionReceipt)
                    .where(NdrIngestionReceipt.id == receipt_id)
                    .values(disposition="CONFLICT")
                )


def _seed_outbox_item(
    session: Session,
    tenant_id,
    brand_id,
    *,
    available_at: datetime,
):
    shipment = Shipment(
        tenant_id=tenant_id,
        brand_id=brand_id,
        awb_ciphertext=b"encrypted-awb-outbox-fixture",
        awb_lookup_hmac=uuid4().bytes * 2,
        tms_status="NDR",
    )
    session.add(shipment)
    session.flush()
    event = NdrEvent(
        tenant_id=tenant_id,
        shipment_id=shipment.id,
        external_ndr_id=None,
        dedupe_fingerprint=uuid4().bytes * 2,
        reason_code="CUSTOMER_UNAVAILABLE",
        attempt_no=1,
        attempted_at=available_at,
        occurred_at=available_at,
        source="POLL",
        payload_hash=b"p" * 64,
    )
    session.add(event)
    session.flush()
    item = NdrIngestionOutbox(
        tenant_id=tenant_id,
        ndr_event_id=event.id,
        event_type="NDR_INGESTED",
        status="PENDING",
        available_at=available_at,
    )
    session.add(item)
    session.flush()
    return item.id


def test_ndr_outbox_claim_uses_skip_locked_and_increments_fence(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    tenant_a, _, brand_a, _ = tenant_pair
    current = datetime(2026, 12, 24, 13, 0, tzinfo=UTC)
    with Session(postgres_engine) as seed:
        with seed.begin():
            _set_tenant(seed, tenant_a)
            item_id = _seed_outbox_item(seed, tenant_a, brand_a, available_at=current)

    with Session(postgres_engine) as first, Session(postgres_engine) as second:
        with first.begin():
            _set_tenant(first, tenant_a)
            first_lease = claim_ndr_outbox_items(first, tenant_a, worker_id="worker-a", now=current)
            assert len(first_lease) == 1
            assert first_lease[0].item_id == item_id
            assert first_lease[0].attempt == 1
            assert first_lease[0].fencing_token == 1

            with second.begin():
                _set_tenant(second, tenant_a)
                second_lease = claim_ndr_outbox_items(
                    second, tenant_a, worker_id="worker-b", now=current
                )
                assert second_lease == ()

        with second.begin():
            _set_tenant(second, tenant_a)
            not_expired = claim_ndr_outbox_items(
                second,
                tenant_a,
                worker_id="worker-b",
                now=current + timedelta(seconds=5),
            )
            assert not_expired == ()


def test_expired_ndr_outbox_lease_is_reclaimed_and_old_fence_rejected(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    tenant_a, _, brand_a, _ = tenant_pair
    current = datetime(2026, 12, 24, 13, 10, tzinfo=UTC)
    with Session(postgres_engine) as seed:
        with seed.begin():
            _set_tenant(seed, tenant_a)
            _seed_outbox_item(seed, tenant_a, brand_a, available_at=current)

    with Session(postgres_engine) as session:
        with session.begin():
            _set_tenant(session, tenant_a)
            old_lease = claim_ndr_outbox_items(
                session,
                tenant_a,
                worker_id="worker-old",
                lease_ttl=timedelta(seconds=10),
                now=current,
            )[0]

        with session.begin():
            _set_tenant(session, tenant_a)
            new_lease = claim_ndr_outbox_items(
                session,
                tenant_a,
                worker_id="worker-new",
                lease_ttl=timedelta(seconds=10),
                now=current + timedelta(seconds=11),
            )[0]
            assert new_lease.fencing_token == old_lease.fencing_token + 1
            assert new_lease.attempt == old_lease.attempt + 1
            with pytest.raises(NdrOutboxLeaseError):
                complete_ndr_outbox_item(session, old_lease, now=current + timedelta(seconds=12))
            complete_ndr_outbox_item(session, new_lease, now=current + timedelta(seconds=12))

        with session.begin():
            _set_tenant(session, tenant_a)
            row = session.scalar(
                select(NdrIngestionOutbox).where(NdrIngestionOutbox.id == new_lease.item_id)
            )
            assert row is not None
            assert row.status == "COMPLETED"
            assert row.completed_at == current + timedelta(seconds=12)
            assert row.lease_owner is None
            assert row.lease_expires_at is None


def test_ndr_outbox_retry_uses_bounded_exponential_backoff_then_dead_letters(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    tenant_a, _, brand_a, _ = tenant_pair
    current = datetime(2026, 12, 24, 13, 20, tzinfo=UTC)
    with Session(postgres_engine) as seed:
        with seed.begin():
            _set_tenant(seed, tenant_a)
            _seed_outbox_item(seed, tenant_a, brand_a, available_at=current)

    with Session(postgres_engine) as session:
        with session.begin():
            _set_tenant(session, tenant_a)
            first = claim_ndr_outbox_items(
                session, tenant_a, worker_id="retry-worker", now=current
            )[0]
            retry_one = retry_ndr_outbox_item(
                session,
                first,
                retryable=True,
                max_attempts=3,
                base_delay_seconds=5,
                max_delay_seconds=20,
                now=current + timedelta(seconds=1),
            )
            assert retry_one.status == "PENDING"
            assert retry_one.available_at == current + timedelta(seconds=6)

        with session.begin():
            _set_tenant(session, tenant_a)
            assert (
                claim_ndr_outbox_items(
                    session,
                    tenant_a,
                    worker_id="retry-worker",
                    now=current + timedelta(seconds=5),
                )
                == ()
            )
            second = claim_ndr_outbox_items(
                session,
                tenant_a,
                worker_id="retry-worker",
                now=current + timedelta(seconds=6),
            )[0]
            retry_two = retry_ndr_outbox_item(
                session,
                second,
                retryable=True,
                max_attempts=3,
                base_delay_seconds=5,
                max_delay_seconds=20,
                now=current + timedelta(seconds=7),
            )
            assert retry_two.status == "PENDING"
            assert retry_two.available_at == current + timedelta(seconds=17)

        with session.begin():
            _set_tenant(session, tenant_a)
            third = claim_ndr_outbox_items(
                session,
                tenant_a,
                worker_id="retry-worker",
                now=current + timedelta(seconds=17),
            )[0]
            dead = retry_ndr_outbox_item(
                session,
                third,
                retryable=True,
                max_attempts=3,
                base_delay_seconds=5,
                max_delay_seconds=20,
                now=current + timedelta(seconds=18),
            )
            assert dead.status == "DEAD_LETTER"
            assert dead.available_at is None
            assert dead.attempts == 3

        with session.begin():
            _set_tenant(session, tenant_a)
            row = session.scalar(
                select(NdrIngestionOutbox).where(NdrIngestionOutbox.id == third.item_id)
            )
            assert row is not None
            assert row.status == "DEAD_LETTER"
            assert row.lease_owner is None
            assert row.lease_expires_at is None


def test_ndr_outbox_tenant_context_is_required_and_nonretryable_is_dead_lettered(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    tenant_a, tenant_b, brand_a, _ = tenant_pair
    current = datetime(2026, 12, 24, 13, 30, tzinfo=UTC)
    with Session(postgres_engine) as seed:
        with seed.begin():
            _set_tenant(seed, tenant_a)
            _seed_outbox_item(seed, tenant_a, brand_a, available_at=current)

    with Session(postgres_engine) as session:
        with session.begin():
            _set_tenant(session, tenant_b)
            with pytest.raises(PermissionError):
                claim_ndr_outbox_items(session, tenant_a, worker_id="wrong-tenant", now=current)

        with session.begin():
            _set_tenant(session, tenant_a)
            lease = claim_ndr_outbox_items(
                session, tenant_a, worker_id="nonretryable-worker", now=current
            )[0]
            result = retry_ndr_outbox_item(
                session,
                lease,
                retryable=False,
                now=current + timedelta(seconds=1),
            )
            assert result.status == "DEAD_LETTER"
            assert result.available_at is None


def test_tenant_poll_callback_resolves_awb_and_records_repeat_observations(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    from app.integrations.tms.schemas import TmsNdrRecord
    from app.services.ingestion.adapter import (
        TenantNdrKeyMaterial,
        build_awb_lookup_hmac,
        build_tenant_poll_ingest_callback,
    )

    tenant_a, tenant_b, brand_a, _ = tenant_pair
    material = TenantNdrKeyMaterial(
        awb_lookup_key=SecretStr("integration-awb-lookup-key-material-32"),
        fingerprint_keys={
            1: SecretStr("integration-fingerprint-key-material-v1-32"),
            2: SecretStr("integration-fingerprint-key-material-v2-32"),
        },
        primary_fingerprint_key_version=2,
    )
    awb = "TEST-AWB-INGEST-001"
    lookup_token = build_awb_lookup_hmac(tenant_a, awb, key=material.awb_lookup_key)

    with Session(postgres_engine) as seed:
        with seed.begin():
            _set_tenant(seed, tenant_a)
            seed.add(
                Shipment(
                    tenant_id=tenant_a,
                    brand_id=brand_a,
                    awb_ciphertext=b"ciphertext-fixture-only",
                    awb_lookup_hmac=lookup_token,
                    tms_status="NDR",
                )
            )

    class FakeResolver:
        def resolve(self, tenant_id):
            return material

    callback = build_tenant_poll_ingest_callback(
        lambda: Session(postgres_engine),
        tenant_a,
        FakeResolver(),
    )
    record = TmsNdrRecord(
        ndr_id="NDR-PACK-001",
        awb=awb,
        brand="Demo",
        reason_code="CUSTOMER_NOT_REACHABLE",
        attempt_no=2,
        attempted_at=datetime(2026, 12, 24, 10, 0, tzinfo=UTC),
    )

    assert callback(record) == "ACCEPTED"
    assert callback(record) == "DUPLICATE"

    with Session(postgres_engine) as verify:
        with verify.begin():
            _set_tenant(verify, tenant_a)
            event = verify.scalar(select(NdrEvent))
            assert event is not None
            assert event.external_ndr_id is None
            assert event.source == "POLL"
            assert event.reason_code == "CUSTOMER_NOT_REACHABLE"
            assert verify.scalar(select(func.count()).select_from(NdrIngestionReceipt)) == 2
            assert verify.scalar(select(func.count()).select_from(NdrIngestionOutbox)) == 1

    wrong_tenant_callback = build_tenant_poll_ingest_callback(
        lambda: Session(postgres_engine),
        tenant_b,
        FakeResolver(),
    )
    assert wrong_tenant_callback(record) == "UNMATCHED"


def test_tenant_poll_runner_composes_read_client_with_durable_ingestion(
    postgres_engine: Engine, tenant_pair: tuple
) -> None:
    from app.integrations.tms.schemas import TmsNdrPage, TmsNdrRecord
    from app.services.ingestion.adapter import (
        TenantNdrKeyMaterial,
        build_awb_lookup_hmac,
    )
    from app.workers.poll_ndr import poll_tenant_ndr_feed

    tenant_a, _, brand_a, _ = tenant_pair
    material = TenantNdrKeyMaterial(
        awb_lookup_key=SecretStr("integration-awb-lookup-key-material-32"),
        fingerprint_keys={
            1: SecretStr("integration-fingerprint-key-material-v1-32"),
            2: SecretStr("integration-fingerprint-key-material-v2-32"),
        },
        primary_fingerprint_key_version=2,
    )
    awb = "TEST-AWB-POLL-RUNNER-002"
    lookup_token = build_awb_lookup_hmac(tenant_a, awb, key=material.awb_lookup_key)

    with Session(postgres_engine) as seed:
        with seed.begin():
            _set_tenant(seed, tenant_a)
            seed.add(
                Shipment(
                    tenant_id=tenant_a,
                    brand_id=brand_a,
                    awb_ciphertext=b"ciphertext-fixture-only",
                    awb_lookup_hmac=lookup_token,
                    tms_status="NDR",
                )
            )

    record = TmsNdrRecord(
        ndr_id="NDR-POLL-COMPOSITION-001",
        awb=awb,
        brand="Demo",
        reason_code="CUSTOMER_NOT_REACHABLE",
        attempt_no=1,
        attempted_at=datetime(2026, 12, 24, 10, 0, tzinfo=UTC),
    )

    class FakePageReader:
        def __init__(self) -> None:
            self.calls: list[tuple[str, int, int]] = []

        def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage:
            self.calls.append((status, page, per_page))
            return TmsNdrPage(
                data=[record, record],
                page=1,
                per_page=per_page,
                next_page=None,
                total=2,
            )

    class FakeResolver:
        def resolve(self, tenant_id):
            assert tenant_id == tenant_a
            return material

    client = FakePageReader()
    summary = poll_tenant_ndr_feed(
        client,
        tenant_id=tenant_a,
        session_factory=lambda: Session(postgres_engine),
        key_resolver=FakeResolver(),
    )

    assert client.calls == [("open", 1, 50)]
    assert summary.pages_scanned == 1
    assert summary.records_seen == 2
    assert summary.accepted == 1
    assert summary.duplicates == 1
    assert summary.conflicts == 0
    assert summary.unmatched_shipments == 0
    assert summary.unidentified == 0

    with Session(postgres_engine) as verify:
        with verify.begin():
            _set_tenant(verify, tenant_a)
            assert verify.scalar(select(func.count()).select_from(NdrEvent)) == 1
            assert verify.scalar(select(func.count()).select_from(NdrIngestionReceipt)) == 2
            assert verify.scalar(select(func.count()).select_from(NdrIngestionOutbox)) == 1

# The tenant-owned conversation read graph must remain isolated at every table.
_CONVERSATION_READ_GRAPH_MODELS = (
    ("conversations", Conversation),
    ("messages", Message),
    ("shipments", Shipment),
    ("ndr_events", NdrEvent),
    ("conversation_outcomes", ConversationOutcome),
    ("human_interventions", HumanIntervention),
    ("actions", Action),
    ("consent_records", ConsentRecord),
)


def _seed_conversation_read_graph(
    postgres_engine: Engine,
    tenant_pair: tuple,
) -> tuple:
    """Seed one complete, synthetic conversation graph for each isolated tenant."""

    tenant_a, tenant_b, brand_a, brand_b = tenant_pair
    graph_ids: dict[object, dict[str, object]] = {}
    occurred_at = datetime(2026, 12, 25, 5, 0, tzinfo=UTC)

    with Session(postgres_engine) as session:
        for tenant_id, brand_id in ((tenant_a, brand_a), (tenant_b, brand_b)):
            ids = {table_name: uuid4() for table_name, _ in _CONVERSATION_READ_GRAPH_MODELS}
            customer_reference_id = uuid4()
            with session.begin():
                _set_tenant(session, tenant_id)

                customer_reference = CustomerReference(
                    id=customer_reference_id,
                    tenant_id=tenant_id,
                    identity_hmac=uuid4().bytes * 4,
                    encrypted_contact_ref="synthetic://conversation-read-matrix",
                )
                session.add(customer_reference)
                session.flush()

                shipment = Shipment(
                    id=ids["shipments"],
                    tenant_id=tenant_id,
                    brand_id=brand_id,
                    customer_reference_id=customer_reference_id,
                    awb_ciphertext=b"synthetic-awb-ciphertext",
                    awb_lookup_hmac=uuid4().bytes * 4,
                    tms_status="NDR",
                )
                session.add(shipment)
                session.flush()

                ndr_event = NdrEvent(
                    id=ids["ndr_events"],
                    tenant_id=tenant_id,
                    shipment_id=shipment.id,
                    dedupe_fingerprint=uuid4().bytes * 4,
                    reason_code="CUSTOMER_UNAVAILABLE",
                    attempt_no=1,
                    attempted_at=occurred_at,
                    occurred_at=occurred_at,
                    source="POLL",
                    payload_hash=uuid4().bytes * 4,
                )
                session.add(ndr_event)
                session.flush()

                conversation = Conversation(
                    id=ids["conversations"],
                    tenant_id=tenant_id,
                    shipment_id=shipment.id,
                    ndr_event_id=ndr_event.id,
                    status="HUMAN_ACTIVE",
                    language="en",
                    script="neutral",
                    current_intent="DELIVERY_QUERY",
                    confidence=Decimal("0.9000"),
                    reminder_count=0,
                    human_owner_id="synthetic-operator",
                    started_at=occurred_at,
                )
                session.add(conversation)
                session.flush()

                message = Message(
                    id=ids["messages"],
                    tenant_id=tenant_id,
                    conversation_id=conversation.id,
                    direction="INBOUND",
                    channel="WHATSAPP",
                    body_redacted="Synthetic redacted test message",
                    body_ciphertext=b"synthetic-message-ciphertext",
                    language="en",
                    intent="DELIVERY_QUERY",
                    pii_scrubbed=True,
                )
                outcome = ConversationOutcome(
                    id=ids["conversation_outcomes"],
                    tenant_id=tenant_id,
                    conversation_id=conversation.id,
                    action_type="REATTEMPT",
                    structured_payload_redacted={"date": "2026-12-26", "slot": "MORNING"},
                    confidence=Decimal("0.9000"),
                    validation_status="VALIDATED",
                )
                intervention = HumanIntervention(
                    id=ids["human_interventions"],
                    tenant_id=tenant_id,
                    conversation_id=conversation.id,
                    owner_id="synthetic-operator",
                    reason="SYNTHETIC_TEST_ONLY",
                    status="ACTIVE",
                )
                action = Action(
                    id=ids["actions"],
                    tenant_id=tenant_id,
                    shipment_id=shipment.id,
                    conversation_id=conversation.id,
                    action_type="REATTEMPT",
                    idempotency_key=f"read-matrix-{uuid4()}",
                    payload_hash=uuid4().bytes * 4,
                    payload_ciphertext=b"synthetic-action-ciphertext",
                    payload_key_ref="secret://synthetic/read-matrix",
                    authorization_evidence_redacted={"synthetic": True},
                    authorized_by="synthetic-operator",
                    policy_version="read-matrix-test-v1",
                    status="PENDING",
                )
                session.add_all([message, outcome, intervention, action])
                session.flush()

                consent = ConsentRecord(
                    id=ids["consent_records"],
                    tenant_id=tenant_id,
                    customer_reference_id=customer_reference_id,
                    scope="SHIPMENT",
                    shipment_id=shipment.id,
                    channel="WHATSAPP",
                    state="OPTED_OUT",
                    source_message_id=message.id,
                    effective_at=occurred_at,
                )
                session.add(consent)
                session.flush()

            graph_ids[tenant_id] = ids

    return tenant_a, tenant_b, graph_ids[tenant_a], graph_ids[tenant_b]


def _visible_conversation_graph_ids(executor) -> dict[str, set]:
    """Read only primary keys from each tenant-owned table in the conversation graph."""

    return {
        table_name: set(executor.execute(select(model.id)).scalars().all())
        for table_name, model in _CONVERSATION_READ_GRAPH_MODELS
    }


def _expected_conversation_graph_ids(graph_ids: dict[str, object]) -> dict[str, set]:
    return {
        table_name: {graph_ids[table_name]}
        for table_name, _ in _CONVERSATION_READ_GRAPH_MODELS
    }


def test_conversation_read_graph_is_tenant_isolated_on_independent_sessions(
    postgres_engine: Engine,
    tenant_pair: tuple,
) -> None:
    """Each tenant sees its own complete graph on a separate PostgreSQL backend."""

    tenant_a, tenant_b, graph_a, graph_b = _seed_conversation_read_graph(
        postgres_engine,
        tenant_pair,
    )

    with Session(postgres_engine) as session_a, Session(postgres_engine) as session_b:
        with session_a.begin(), session_b.begin():
            _set_tenant(session_a, tenant_a)
            _set_tenant(session_b, tenant_b)
            backend_a = session_a.scalar(text("SELECT pg_backend_pid()"))
            backend_b = session_b.scalar(text("SELECT pg_backend_pid()"))
            visible_a = _visible_conversation_graph_ids(session_a)
            visible_b = _visible_conversation_graph_ids(session_b)

    assert backend_a != backend_b
    assert visible_a == _expected_conversation_graph_ids(graph_a)
    assert visible_b == _expected_conversation_graph_ids(graph_b)
    for table_name, _ in _CONVERSATION_READ_GRAPH_MODELS:
        assert graph_b[table_name] not in visible_a[table_name]
        assert graph_a[table_name] not in visible_b[table_name]


def test_missing_tenant_context_returns_no_conversation_graph_rows(
    postgres_engine: Engine,
    tenant_pair: tuple,
) -> None:
    """No tenant setting returns no rows from any tenant-owned conversation table."""

    _seed_conversation_read_graph(postgres_engine, tenant_pair)

    with Session(postgres_engine) as session, session.begin():
        visible_without_context = _visible_conversation_graph_ids(session)

    assert visible_without_context == {
        table_name: set() for table_name, _ in _CONVERSATION_READ_GRAPH_MODELS
    }


def test_conversation_graph_tenant_context_resets_after_commit_and_rollback(
    postgres_engine: Engine,
    tenant_pair: tuple,
) -> None:
    """The same physical connection cannot retain a tenant across transaction ends."""

    tenant_a, tenant_b, graph_a, graph_b = _seed_conversation_read_graph(
        postgres_engine,
        tenant_pair,
    )
    empty_graph = {table_name: set() for table_name, _ in _CONVERSATION_READ_GRAPH_MODELS}

    with postgres_engine.connect() as connection:
        with connection.begin():
            connection.execute(
                text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
                {"tenant_id": str(tenant_a)},
            )
            assert _visible_conversation_graph_ids(connection) == (
                _expected_conversation_graph_ids(graph_a)
            )

        with connection.begin():
            assert _visible_conversation_graph_ids(connection) == empty_graph

        rollback_transaction = connection.begin()
        connection.execute(
            text("SELECT set_config('relayx.tenant_id', :tenant_id, true)"),
            {"tenant_id": str(tenant_b)},
        )
        assert _visible_conversation_graph_ids(connection) == (
            _expected_conversation_graph_ids(graph_b)
        )
        rollback_transaction.rollback()

        with connection.begin():
            assert _visible_conversation_graph_ids(connection) == empty_graph

