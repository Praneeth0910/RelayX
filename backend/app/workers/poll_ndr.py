"""Full-sweep NDR polling orchestration.

The adapter deliberately receives a tenant-scoped ingestion callback. The
callback owns shipment matching, fingerprint construction, RLS transaction,
and the call to record_ndr_event; this worker never logs or persists a raw
provider record. Each invocation starts from page one so dropped webhooks are
recovered by periodic overlap scans. The provider does not supply a stable
snapshot cursor, so a full sweep is not claimed to be lossless under concurrent
feed mutation.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, Protocol
from uuid import UUID

from sqlalchemy.orm import Session

from app.integrations.tms.pagination import iter_ndr_records
from app.integrations.tms.schemas import TmsNdrPage, TmsNdrRecord
from app.services.ingestion.adapter import (
    TenantNdrKeyResolver,
    build_tenant_poll_ingest_callback,
)

PollRecordDisposition = Literal["ACCEPTED", "DUPLICATE", "CONFLICT", "UNMATCHED"]


class TmsNdrPageReader(Protocol):
    """Minimum read-only client contract needed by the poll runner."""

    def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage: ...


NdrIngestCallback = Callable[[TmsNdrRecord], PollRecordDisposition]


@dataclass(frozen=True, slots=True)
class NdrPollSummary:
    """Aggregate-only poll result; contains no AWB, customer or provider payload."""

    status: str
    pages_scanned: int
    records_seen: int
    accepted: int
    duplicates: int
    conflicts: int
    unmatched_shipments: int
    unidentified: int


def _has_fallback_identity(record: TmsNdrRecord) -> bool:
    """Require attempt number and an aware timestamp for fallback event identity."""
    timestamp = record.attempted_at
    return (
        record.attempt_no is not None
        and timestamp is not None
        and timestamp.tzinfo is not None
        and timestamp.utcoffset() is not None
    )


def poll_ndr_feed(
    client: TmsNdrPageReader,
    *,
    ingest_record: NdrIngestCallback,
    status: Literal["open", "closed"] = "open",
    per_page: int = 50,
    max_pages: int = 1000,
) -> NdrPollSummary:
    """Read every page and hand identifiable records to a transactional callback.

    The function performs a full page-one sweep on every invocation. Repeated
    records are expected and must be handled idempotently by the ingestion core.
    Callback errors and pagination errors propagate: a partial sweep is never
    reported as successful. The callback must commit each accepted observation
    and its outbox row together before returning.
    """
    if not callable(ingest_record):
        raise TypeError("ingest_record must be callable")

    page_count = 0
    records_seen = 0
    accepted = 0
    duplicates = 0
    conflicts = 0
    unmatched = 0
    unidentified = 0

    def fetch_page(*, status: str, page: int, per_page: int) -> TmsNdrPage:
        nonlocal page_count
        result = client.get_ndr_page(status=status, page=page, per_page=per_page)
        page_count += 1
        return result

    for record in iter_ndr_records(
        fetch_page,
        status=status,
        per_page=per_page,
        max_pages=max_pages,
    ):
        records_seen += 1
        if not _has_fallback_identity(record):
            unidentified += 1
            continue

        disposition = ingest_record(record)
        if disposition == "ACCEPTED":
            accepted += 1
        elif disposition == "DUPLICATE":
            duplicates += 1
        elif disposition == "CONFLICT":
            conflicts += 1
        elif disposition == "UNMATCHED":
            unmatched += 1
        else:
            raise ValueError("ingestion callback returned an unsupported disposition")

    return NdrPollSummary(
        status=status,
        pages_scanned=page_count,
        records_seen=records_seen,
        accepted=accepted,
        duplicates=duplicates,
        conflicts=conflicts,
        unmatched_shipments=unmatched,
        unidentified=unidentified,
    )


def poll_tenant_ndr_feed(
    client: TmsNdrPageReader,
    *,
    tenant_id: UUID,
    session_factory: Callable[[], Session],
    key_resolver: TenantNdrKeyResolver,
    status: Literal["open", "closed"] = "open",
    per_page: int = 50,
    max_pages: int = 1000,
) -> NdrPollSummary:
    """Compose a pre-authenticated read-only TMS client with tenant ingestion.

    The caller must construct ``client`` using the tenant's outbound TMS
    credential resolved by the separate TMS-secret boundary. ``tenant_id`` must
    come from a trusted scheduler/control-plane binding, never from a provider
    record or customer request. The NDR key resolver is independent of the TMS
    API credential resolver.

    This function performs one poll invocation only; it does not schedule,
    retry an entire failed sweep, provision shipments, or enable live polling.
    """
    ingest_record = build_tenant_poll_ingest_callback(
        session_factory,
        tenant_id,
        key_resolver,
    )
    return poll_ndr_feed(
        client,
        ingest_record=ingest_record,
        status=status,
        per_page=per_page,
        max_pages=max_pages,
    )
