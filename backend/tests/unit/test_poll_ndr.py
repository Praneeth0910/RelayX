"""Tests for the full-sweep NDR polling runner."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.integrations.tms.errors import TmsPaginationError
from app.integrations.tms.schemas import TmsNdrPage, TmsNdrRecord
from app.workers.poll_ndr import poll_ndr_feed


class FakeTmsClient:
    def __init__(self, pages: dict[int, TmsNdrPage]) -> None:
        self.pages = pages
        self.calls: list[tuple[str, int, int]] = []

    def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage:
        self.calls.append((status, page, per_page))
        return self.pages[page]


def _record(
    ndr_id: str | None,
    *,
    attempted_at: datetime | None = datetime(2026, 12, 24, 10, 0, tzinfo=UTC),
    attempt_no: int | None = 1,
) -> TmsNdrRecord:
    return TmsNdrRecord(
        ndr_id=ndr_id,
        awb="PACK-AWB-PRIVATE",
        brand="Demo",
        reason_code="CUSTOMER_NOT_REACHABLE",
        attempt_no=attempt_no,
        attempted_at=attempted_at,
    )


def _page(
    page: int,
    records: list[TmsNdrRecord],
    next_page: int | None,
) -> TmsNdrPage:
    return TmsNdrPage(
        data=records,
        page=page,
        per_page=50,
        next_page=next_page,
        total=3,
    )


def test_poll_sweeps_pages_and_counts_callback_dispositions() -> None:
    client = FakeTmsClient(
        {
            1: _page(1, [_record("NDR-1"), _record("NDR-2")], 2),
            2: _page(2, [_record("NDR-3")], None),
        }
    )
    returned = iter(["ACCEPTED", "DUPLICATE", "UNMATCHED"])
    seen: list[str | None] = []

    def ingest(record: TmsNdrRecord) -> str:
        seen.append(record.ndr_id)
        return next(returned)

    result = poll_ndr_feed(client, ingest_record=ingest)

    assert client.calls == [("open", 1, 50), ("open", 2, 50)]
    assert seen == ["NDR-1", "NDR-2", "NDR-3"]
    assert result.pages_scanned == 2
    assert result.records_seen == 3
    assert result.accepted == 1
    assert result.duplicates == 1
    assert result.unmatched_shipments == 1
    assert result.conflicts == 0
    assert result.unidentified == 0


def test_each_poll_restarts_at_page_one_for_webhook_gap_recovery() -> None:
    client = FakeTmsClient({1: _page(1, [_record("NDR-1")], None)})

    def callback(record: TmsNdrRecord) -> str:
        return "DUPLICATE"

    first = poll_ndr_feed(client, ingest_record=callback)
    second = poll_ndr_feed(client, ingest_record=callback)

    assert first.records_seen == second.records_seen == 1
    assert client.calls == [("open", 1, 50), ("open", 1, 50)]


def test_records_without_fallback_identity_are_not_ingested() -> None:
    client = FakeTmsClient(
        {
            1: _page(
                1,
                [
                    _record("NDR-1", attempted_at=None),
                    _record("NDR-2", attempted_at=datetime(2026, 12, 24, 10, 0)),
                    _record("NDR-3", attempt_no=None),
                ],
                None,
            )
        }
    )
    callback_calls = 0

    def ingest(record: TmsNdrRecord) -> str:
        nonlocal callback_calls
        callback_calls += 1
        return "ACCEPTED"

    result = poll_ndr_feed(client, ingest_record=ingest)

    assert callback_calls == 0
    assert result.records_seen == 3
    assert result.unidentified == 3
    assert result.accepted == 0


def test_provider_ndr_id_is_not_required_for_fallback_identity() -> None:
    client = FakeTmsClient({1: _page(1, [_record(None)], None)})
    result = poll_ndr_feed(client, ingest_record=lambda record: "ACCEPTED")
    assert result.accepted == 1
    assert result.unidentified == 0


def test_callback_failure_aborts_partial_poll() -> None:
    client = FakeTmsClient({1: _page(1, [_record("NDR-1")], None)})

    def ingest(record: TmsNdrRecord) -> str:
        raise RuntimeError("database transaction failed")

    with pytest.raises(RuntimeError, match="database transaction failed"):
        poll_ndr_feed(client, ingest_record=ingest)


def test_pagination_cycle_aborts_poll() -> None:
    client = FakeTmsClient({1: _page(1, [_record("NDR-1")], 1)})

    with pytest.raises(TmsPaginationError):
        poll_ndr_feed(client, ingest_record=lambda record: "ACCEPTED")

    assert client.calls == [("open", 1, 50)]


def test_status_and_page_size_are_validated_before_fetch() -> None:
    client = FakeTmsClient({})

    with pytest.raises(ValueError):
        poll_ndr_feed(client, ingest_record=lambda record: "ACCEPTED", status="unknown")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        poll_ndr_feed(client, ingest_record=lambda record: "ACCEPTED", per_page=0)

    assert client.calls == []
