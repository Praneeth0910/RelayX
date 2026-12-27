"""Seed one synthetic, PostgreSQL-backed RelayX judge-demo case and one-time chat link."""

from __future__ import annotations

import argparse
import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import quote
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import (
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


@dataclass(frozen=True, slots=True)
class SeededDemoCase:
    tenant_id: UUID
    conversation_id: UUID
    shipment_id: UUID
    grant_url: str
    suggested_date: str


def next_demo_reattempt_date(now: datetime) -> str:
    """Choose an IST-valid date within the policy horizon, never a Sunday."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("demo seed time must be timezone-aware")
    local_today = now.astimezone(ZoneInfo("Asia/Kolkata")).date()
    for offset in (1, 2, 3):
        candidate = local_today + timedelta(days=offset)
        if candidate.weekday() != 6:
            return candidate.isoformat()
    raise RuntimeError("no valid reattempt date exists inside the configured demo horizon")


def seed_demo_case(
    engine: Engine,
    *,
    tenant_id: UUID,
    origin: str,
    language: str = "en",
    now: datetime | None = None,
) -> SeededDemoCase:
    """Insert a fresh synthetic shipment/NDR/conversation and one-time grant."""
    if not isinstance(tenant_id, UUID):
        raise ValueError("a configured demo tenant UUID is required")
    if not isinstance(origin, str) or not origin.startswith("http://localhost:"):
        raise ValueError("the local demo origin must be an explicit localhost origin")
    current = now or datetime.now(UTC)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("demo seed time must be timezone-aware")
    current = current.astimezone(UTC).replace(microsecond=0)
    suggested_date = next_demo_reattempt_date(current)
    language = language.strip().casefold() if isinstance(language, str) else ""
    if language not in {"en", "hi", "hinglish", "ta"}:
        raise ValueError("demo language must be one of en, hi, hinglish or ta")

    greetings = {
        "en": (
            "Hello! I can help with your delivery exception. "
            f"For this local demo, reply exactly: REATTEMPT {suggested_date} afternoon. "
            "You will review the proposed slot before confirming it. "
            "A confirmation is not a TMS acceptance; the shipment outcome remains unverified."
        ),
        "hi": (
            "नमस्ते! मैं आपकी डिलीवरी में मदद करूँगा। "
            f"इस डेमो के लिए ठीक यही लिखें: REATTEMPT {suggested_date} दोपहर। "
            "पहले आप प्रस्तावित समय की समीक्षा करेंगे और फिर स्पष्ट पुष्टि करेंगे। "
            "पुष्टि का अर्थ TMS की स्वीकृति नहीं है।"
        ),
        "hinglish": (
            "Namaste! Main aapki delivery mein madad karunga. "
            f"Is demo ke liye exactly reply karein: REATTEMPT {suggested_date} dopahar. "
            "Aap pehle slot review karenge, phir confirm karenge. "
            "Confirmation ka matlab TMS acceptance nahi hota."
        ),
        "ta": (
            "வணக்கம்! உங்கள் டெலிவரிக்கு உதவுகிறேன். "
            f"இந்த டெமோவிற்கு இதையே பதிலளிக்கவும்: REATTEMPT {suggested_date} மதியம். "
            "முதலில் நேரத்தைப் பார்த்து, பின்னர் நீங்கள் உறுதிப்படுத்தலாம். "
            "உறுதிப்படுத்தல் TMS ஏற்றுக்கொண்டது என்று அர்த்தமல்ல."
        ),
    }
    welcome = greetings[language]

    brand_id = uuid5(tenant_id, "relayx-local-demo-brand-v1")
    customer_reference_id = uuid5(tenant_id, "relayx-local-demo-customer-v1")
    shipment_id = uuid4()
    ndr_event_id = uuid4()
    conversation_id = uuid4()
    welcome_message_id = uuid4()
    grant_id = uuid4()
    grant_token = secrets.token_urlsafe(32)

    with Session(engine, expire_on_commit=False) as session, session.begin():
        set_tenant_context(session, tenant_id)

        tenant = session.get(Tenant, tenant_id)
        if tenant is None:
            session.add(
                Tenant(
                    id=tenant_id,
                    name=f"RelayX Local Judge Demo {tenant_id.hex[:8]}",
                    tms_secret_ref="demo://no-tms-credentials",
                    config={"demo_mode": True, "tms_writes_enabled": False},
                )
            )
            session.flush()

        brand = session.get(Brand, brand_id)
        if brand is None:
            session.add(
                Brand(
                    id=brand_id,
                    tenant_id=tenant_id,
                    name="RelayX Demo Store",
                    tone="Warm, concise and transparent",
                    allowed_actions=["REATTEMPT", "OPT_OUT"],
                    supported_languages=["en", "hi", "hinglish", "ta"],
                    config={"minimum_confidence": 0.8, "demo_only": True},
                )
            )
            session.flush()

        customer = session.get(CustomerReference, customer_reference_id)
        if customer is None:
            session.add(
                CustomerReference(
                    id=customer_reference_id,
                    tenant_id=tenant_id,
                    identity_hmac=hashlib.sha512(
                        f"relayx-local-demo-customer-v1:{tenant_id}".encode()
                    ).digest(),
                    encrypted_contact_ref="demo://synthetic-customer-no-contact-details",
                )
            )
            session.flush()

        session.add(
            Shipment(
                id=shipment_id,
                tenant_id=tenant_id,
                brand_id=brand_id,
                customer_reference_id=customer_reference_id,
                # Opaque demo bytes only. No real AWB is stored or decryptable.
                awb_ciphertext=secrets.token_bytes(48),
                awb_lookup_hmac=hashlib.sha512(
                    f"relayx-local-demo-awb-v1:{shipment_id}".encode()
                ).digest(),
                tms_status="NDR",
                payment_mode="COD",
                cod_amount=Decimal("1299.00"),
                currency="INR",
            )
        )
        session.flush()

        session.add(
            NdrEvent(
                id=ndr_event_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                external_ndr_id=f"DEMO-{uuid4().hex[:16]}",
                dedupe_fingerprint=hashlib.sha512(
                    f"relayx-local-demo-ndr:{ndr_event_id}".encode()
                ).digest(),
                fingerprint_key_version=1,
                reason_code="CUSTOMER_NOT_REACHABLE",
                courier_remark_redacted="Customer not reachable.",
                attempt_no=1,
                attempted_at=current,
                occurred_at=current,
                source="POLL",
                payload_hash=hashlib.sha512(
                    f"relayx-local-demo-payload:{ndr_event_id}".encode()
                ).digest(),
            )
        )
        session.flush()

        session.add(
            Conversation(
                id=conversation_id,
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                ndr_event_id=ndr_event_id,
                status="CONTACT_PENDING",
                language=language,
                script={"en": "LATIN", "hi": "DEVANAGARI", "hinglish": "LATIN", "ta": "TAMIL"}[
                    language
                ],
                reminder_count=0,
                started_at=current,
                last_message_at=current,
            )
        )
        session.flush()

        session.add(
            Message(
                id=welcome_message_id,
                tenant_id=tenant_id,
                conversation_id=conversation_id,
                direction="OUTBOUND",
                channel="RELAYX_WEB_CHAT",
                body_redacted=welcome,
                body_ciphertext=None,
                language=language,
                intent="DEMO_GREETING",
                display_state="QUEUED",
                available_at=None,
                displayed_at=None,
                pii_scrubbed=True,
                created_at=current,
            )
        )
        session.flush()

        session.add(
            OutboxEvent(
                id=uuid4(),
                tenant_id=tenant_id,
                action_id=None,
                message_id=welcome_message_id,
                event_type="CUSTOMER_CHAT_OUTBOUND_READY",
                dedupe_key=f"demo-welcome:{conversation_id}",
                payload_reference={"message_id": str(welcome_message_id), "kind": "CUSTOMER_CHAT"},
                status="PENDING",
                attempts=0,
                available_at=current,
                fencing_token=0,
                created_at=current,
                updated_at=current,
            )
        )
        session.add(
            ShipmentTimelineEvent(
                tenant_id=tenant_id,
                shipment_id=shipment_id,
                ndr_event_id=ndr_event_id,
                conversation_id=conversation_id,
                source="RELAYX",
                event_type="DEMO_SYNTHETIC_CASE_CREATED",
                detail_redacted={
                    "demo_only": True,
                    "fixture_type": "SYNTHETIC_NDR",
                    "reason_code": "CUSTOMER_NOT_REACHABLE",
                },
                occurred_at=current,
            )
        )
        session.add(
            CustomerAccessGrant(
                id=grant_id,
                tenant_id=tenant_id,
                conversation_id=conversation_id,
                token_digest=hashlib.sha256(grant_token.encode()).digest(),
                status="ACTIVE",
                ttl_seconds=86400,
                expires_at=current + timedelta(hours=24),
                created_at=current,
            )
        )

    return SeededDemoCase(
        tenant_id=tenant_id,
        conversation_id=conversation_id,
        shipment_id=shipment_id,
        grant_url=f"{origin.rstrip('/')}/chat#token={quote(grant_token, safe='')}",
        suggested_date=suggested_date,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed one synthetic RelayX local judge-demo case.")
    parser.add_argument(
        "--language",
        choices=("en", "hi", "hinglish", "ta"),
        default="en",
        help="Customer conversation language for the one-time demo link.",
    )
    args = parser.parse_args()

    settings = get_settings()
    if not settings.demo_mode or settings.demo_tenant_id is None:
        raise SystemExit("Refusing to seed: DEMO_MODE=true and DEMO_TENANT_ID are required.")
    if (
        not settings.customer_chat_acceptance_enabled
        or settings.tms_writes_enabled
        or not settings.tms_dry_run
    ):
        raise SystemExit(
            "Refusing to seed: customer chat must be enabled with TMS writes disabled."
        )
    engine = build_engine(settings.database_url)
    try:
        seeded = seed_demo_case(
            engine,
            tenant_id=settings.demo_tenant_id,
            origin=settings.customer_chat_allowed_origins[0],
            language=args.language,
        )
    finally:
        engine.dispose()

    print("Created one synthetic PostgreSQL-backed RelayX judge-demo case.")
    print(f"Conversation ID: {seeded.conversation_id}")
    print(f"Language: {args.language}")
    print(f"Suggested command date: {seeded.suggested_date}")
    print("One-time customer link (open once in a private/incognito browser window):")
    print(seeded.grant_url)


if __name__ == "__main__":
    main()
