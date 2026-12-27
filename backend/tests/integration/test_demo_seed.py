"""PostgreSQL acceptance for synthetic judge-demo seed records."""

from __future__ import annotations

import hashlib
import os
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from app.cli.seed_demo_data import seed_demo_case
from app.core.config import get_settings
from app.db.models import (
    Action,
    Brand,
    Conversation,
    CustomerAccessGrant,
    CustomerReference,
    Message,
    NdrEvent,
    OutboxEvent,
    Shipment,
    ShipmentTimelineEvent,
    Tenant,
)
from app.db.session import build_engine, set_tenant_context
from sqlalchemy import func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


@pytest.fixture
def postgres_engine() -> Engine:
    engine = build_engine(get_settings().database_url)
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            server_version_num = int(
                connection.execute(text("SHOW server_version_num")).scalar_one()
            )
    except Exception as exc:
        engine.dispose()
        if (
            get_settings().app_env == "test"
            and os.environ.get("RELAYX_REQUIRE_POSTGRES_TESTS") == "1"
        ):
            pytest.fail(f"PostgreSQL demo seed database is required but unavailable: {exc}")
        pytest.skip(f"PostgreSQL demo seed database unavailable: {exc}")
    if server_version_num < 160000:
        engine.dispose()
        pytest.fail(f"Demo seed integration requires PostgreSQL 16+, found {server_version_num}")
    yield engine
    engine.dispose()


def test_seed_demo_case_creates_only_synthetic_persisted_records(
    postgres_engine: Engine,
) -> None:
    tenant_id = uuid4()
    seeded = seed_demo_case(
        postgres_engine,
        tenant_id=tenant_id,
        origin="http://localhost:3000",
        language="ta",
        now=datetime(2026, 12, 27, 12, 0, tzinfo=UTC),
    )
    token = parse_qs(urlsplit(seeded.grant_url).fragment)["token"][0]
    assert seeded.suggested_date == "2026-12-28"
    assert seeded.grant_url.startswith("http://localhost:3000/chat#token=")
    assert len(token) >= 32

    with Session(postgres_engine) as session:
        set_tenant_context(session, tenant_id)
        tenant = session.get(Tenant, tenant_id)
        conversation = session.get(Conversation, seeded.conversation_id)
        shipment = session.get(Shipment, seeded.shipment_id)
        assert tenant is not None
        assert tenant.tms_secret_ref == "demo://no-tms-credentials"
        assert conversation is not None
        assert conversation.language == "ta"
        assert conversation.script == "TAMIL"
        assert conversation.status == "CONTACT_PENDING"
        assert shipment is not None
        assert shipment.tms_status == "NDR"
        assert shipment.last_tms_sync_at is None

        customer = session.get(CustomerReference, shipment.customer_reference_id)
        brand = session.get(Brand, shipment.brand_id)
        ndr = session.get(NdrEvent, conversation.ndr_event_id)
        assert customer is not None
        assert customer.encrypted_contact_ref == "demo://synthetic-customer-no-contact-details"
        assert brand is not None and brand.config["demo_only"] is True
        assert ndr is not None
        assert ndr.external_ndr_id.startswith("DEMO-")

        grant = session.scalar(
            select(CustomerAccessGrant).where(
                CustomerAccessGrant.tenant_id == tenant_id,
                CustomerAccessGrant.conversation_id == seeded.conversation_id,
            )
        )
        assert grant is not None
        assert grant.status == "ACTIVE"
        assert grant.ttl_seconds == 86400
        assert grant.token_digest == hashlib.sha256(token.encode("utf-8")).digest()

        welcome = session.scalar(
            select(Message).where(
                Message.tenant_id == tenant_id,
                Message.conversation_id == seeded.conversation_id,
                Message.direction == "OUTBOUND",
            )
        )
        assert welcome is not None
        assert welcome.language == "ta"
        assert welcome.display_state == "QUEUED"
        assert welcome.pii_scrubbed is True
        assert "REATTEMPT" in (welcome.body_redacted or "")
        assert "மதியம்" in (welcome.body_redacted or "")

        outbound = session.scalar(
            select(OutboxEvent).where(
                OutboxEvent.tenant_id == tenant_id,
                OutboxEvent.message_id == welcome.id,
                OutboxEvent.event_type == "CUSTOMER_CHAT_OUTBOUND_READY",
            )
        )
        assert outbound is not None and outbound.status == "PENDING"

        timeline = session.scalar(
            select(ShipmentTimelineEvent).where(
                ShipmentTimelineEvent.tenant_id == tenant_id,
                ShipmentTimelineEvent.shipment_id == seeded.shipment_id,
                ShipmentTimelineEvent.event_type == "DEMO_SYNTHETIC_CASE_CREATED",
            )
        )
        assert timeline is not None
        assert timeline.source == "RELAYX"
        assert timeline.detail_redacted["demo_only"] is True

        assert (
            session.scalar(
                select(func.count())
                .select_from(Action)
                .where(Action.tenant_id == tenant_id)
            )
            == 0
        )
