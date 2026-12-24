"""Offline contract and safety tests for the separate TMS write adapter."""
from datetime import date

import httpx
import pytest
from app.domain.enums import ActionType
from app.integrations.tms.errors import TmsWriteOutcomeUnknown, TmsWriteRejected
from app.integrations.tms.rate_limit import SlidingWindowRateLimiter
from app.integrations.tms.write_client import (
    AddressCorrectionWriteRequest,
    ReattemptWriteRequest,
    RtoWriteRequest,
    TmsWriteClient,
)
from app.services.actions.write_controls import (
    WriteControlSnapshot,
    WriteDispatchBlocked,
)
from pydantic import SecretStr


def controls_for(action: ActionType) -> WriteControlSnapshot:
    return WriteControlSnapshot(
        global_enabled=True,
        dry_run=False,
        tenant_enabled=True,
        allowed_action_types=frozenset({action}),
    )


def make_client(
    handler,
    *,
    writes_enabled: bool = True,
    dry_run: bool = False,
    max_response_bytes: int = 1024 * 1024,
) -> TmsWriteClient:
    return TmsWriteClient(
        base_url="https://tms.example.test",
        api_key=SecretStr("test-tenant-api-key"),
        tms_writes_enabled=writes_enabled,
        tms_dry_run=dry_run,
        max_response_bytes=max_response_bytes,
        rate_limiter=SlidingWindowRateLimiter(100, 60, sleeper=lambda _: None),
        transport=httpx.MockTransport(handler),
    )


def test_client_default_flags_block_before_network_io() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"opted_out": True})

    with make_client(handler, writes_enabled=False, dry_run=True) as client:
        with pytest.raises(WriteDispatchBlocked):
            client.record_opt_out(
                awb="AWB-100",
                idempotency_key="action-1",
                controls=controls_for(ActionType.OPT_OUT),
            )

    assert calls == 0


def test_dry_run_blocks_even_when_global_and_tenant_controls_allow_write() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"status": "RTO_CONFIRMED"})

    with make_client(handler, writes_enabled=True, dry_run=True) as client:
        with pytest.raises(WriteDispatchBlocked):
            client.confirm_rto(
                awb="AWB-100",
                request=RtoWriteRequest(reason="Customer confirmed refusal"),
                idempotency_key="action-2",
                controls=controls_for(ActionType.RTO),
            )
    assert calls == 0


def test_reattempt_uses_observed_path_payload_and_idempotency_header() -> None:
    seen: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["method"] = request.method
        seen["path"] = request.url.raw_path.decode()
        seen["authorization"] = request.headers["Authorization"]
        seen["idempotency_key"] = request.headers["Idempotency-Key"]
        seen["payload"] = request.read().decode()
        return httpx.Response(
            200,
            json={
                "status": "REATTEMPT_SCHEDULED",
                "next_attempt": {"date": "2026-12-26", "slot": "afternoon"},
            },
        )

    with make_client(handler) as client:
        ack = client.schedule_reattempt(
            awb="AWB/100",
            request=ReattemptWriteRequest(
                date=date(2026, 12, 26),
                slot="afternoon",
                note="Customer requested later delivery",
            ),
            idempotency_key="action-reattempt-1",
            controls=controls_for(ActionType.REATTEMPT),
        )

    assert seen["method"] == "POST"
    assert seen["path"] == "/v1/shipments/AWB%2F100/reattempt"
    assert seen["authorization"] == "Bearer test-tenant-api-key"
    assert seen["idempotency_key"] == "action-reattempt-1"
    assert seen["payload"] == (
        '{"date":"2026-12-26","slot":"afternoon",'
        '"note":"Customer requested later delivery"}'
    )
    assert ack.status == "REATTEMPT_SCHEDULED"
    assert ack.next_attempt is not None
    assert ack.next_attempt.slot == "afternoon"
    assert len(ack.response_sha256) == 64


def test_reattempt_mismatched_success_response_is_unknown() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "REATTEMPT_SCHEDULED",
                "next_attempt": {"date": "2026-12-27", "slot": "afternoon"},
            },
        )

    with make_client(handler) as client:
        with pytest.raises(TmsWriteOutcomeUnknown):
            client.schedule_reattempt(
                awb="AWB-101",
                request=ReattemptWriteRequest(
                    date=date(2026, 12, 26), slot="afternoon"
                ),
                idempotency_key="action-reattempt-2",
                controls=controls_for(ActionType.REATTEMPT),
            )


def test_address_acknowledgement_does_not_retain_returned_pii() -> None:
    private_address = "99 Private Street, Secret Landmark"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "address": {
                    "line1": "99 Private Street",
                    "landmark": "Secret Landmark",
                    "city": "Chennai",
                    "pincode": "600001",
                }
            },
        )

    with make_client(handler) as client:
        ack = client.correct_address(
            awb="AWB-102",
            request=AddressCorrectionWriteRequest(
                line1="99 Private Street",
                landmark="Secret Landmark",
                city="Chennai",
                pincode="600001",
            ),
            idempotency_key="action-address-1",
            controls=controls_for(ActionType.ADDRESS_CORRECTION),
        )

    assert ack.address_update_acknowledged is True
    assert private_address not in repr(ack)


def test_prepaid_link_is_secret_wrapped_and_payment_remains_pending() -> None:
    payment_link = "https://pay.example.test/opaque-secret-token"

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/payment-mode")
        assert request.read() == b'{"mode":"prepaid"}'
        return httpx.Response(
            200,
            json={"payment_mode": "PREPAID_PENDING", "payment_link": payment_link},
        )

    with make_client(handler) as client:
        ack = client.convert_to_prepaid(
            awb="AWB-103",
            idempotency_key="action-prepaid-1",
            controls=controls_for(ActionType.PREPAID),
        )

    assert ack.payment_mode == "PREPAID_PENDING"
    assert ack.payment_link is not None
    assert ack.payment_link.get_secret_value() == payment_link
    assert payment_link not in repr(ack)


def test_rto_and_opt_out_validate_observed_acknowledgements() -> None:
    def rto_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "RTO_CONFIRMED"})

    with make_client(rto_handler) as client:
        rto_ack = client.confirm_rto(
            awb="AWB-104",
            request=RtoWriteRequest(reason="Customer confirmed refusal"),
            idempotency_key="action-rto-1",
            controls=controls_for(ActionType.RTO),
        )
    assert rto_ack.status == "RTO_CONFIRMED"

    def optout_handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/opt-out")
        assert request.read() == b"{}"
        return httpx.Response(200, json={"opted_out": True, "status": "NDR"})

    with make_client(optout_handler) as client:
        optout_ack = client.record_opt_out(
            awb="AWB-105",
            idempotency_key="action-optout-1",
            controls=controls_for(ActionType.OPT_OUT),
        )
    assert optout_ack.opted_out is True
    assert optout_ack.status == "NDR"


@pytest.mark.parametrize("status_code", [302, 408, 409, 425, 429, 500, 503])
def test_ambiguous_provider_statuses_require_reconciliation(status_code: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"detail": "untrusted provider body"})

    with make_client(handler) as client:
        with pytest.raises(TmsWriteOutcomeUnknown) as exc_info:
            client.record_opt_out(
                awb="AWB-106",
                idempotency_key="action-optout-2",
                controls=controls_for(ActionType.OPT_OUT),
            )

    assert "untrusted provider body" not in str(exc_info.value)
    assert "AWB-106" not in str(exc_info.value)


@pytest.mark.parametrize("status_code", [400, 401, 403, 404, 405, 410, 413, 415, 422])
def test_definitive_rejection_statuses_are_sanitized(status_code: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"detail": "PII must not escape"})

    with make_client(handler) as client:
        with pytest.raises(TmsWriteRejected) as exc_info:
            client.record_opt_out(
                awb="AWB-107",
                idempotency_key="action-optout-3",
                controls=controls_for(ActionType.OPT_OUT),
            )

    assert str(status_code) in str(exc_info.value)
    assert "PII must not escape" not in str(exc_info.value)
    assert "AWB-107" not in str(exc_info.value)


def test_transport_timeout_is_unknown_and_never_retried() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("simulated timeout")

    with make_client(handler) as client:
        with pytest.raises(TmsWriteOutcomeUnknown):
            client.record_opt_out(
                awb="AWB-108",
                idempotency_key="action-optout-4",
                controls=controls_for(ActionType.OPT_OUT),
            )

    assert calls == 1


def test_malformed_success_body_is_unknown() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"{not-json")

    with make_client(handler) as client:
        with pytest.raises(TmsWriteOutcomeUnknown):
            client.record_opt_out(
                awb="AWB-109",
                idempotency_key="action-optout-5",
                controls=controls_for(ActionType.OPT_OUT),
            )


def test_oversized_success_response_is_unknown() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=b'{"opted_out":true,"padding":"' + b"x" * 300 + b'"}'
        )

    with make_client(handler, max_response_bytes=128) as client:
        with pytest.raises(TmsWriteOutcomeUnknown):
            client.record_opt_out(
                awb="AWB-110",
                idempotency_key="action-optout-6",
                controls=controls_for(ActionType.OPT_OUT),
            )


def test_invalid_idempotency_key_fails_before_network_io() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"opted_out": True})

    with make_client(handler) as client:
        with pytest.raises(ValueError, match="single-line"):
            client.record_opt_out(
                awb="AWB-111",
                idempotency_key="invalid\nkey",
                controls=controls_for(ActionType.OPT_OUT),
            )
    assert calls == 0


def test_non_https_origin_is_rejected() -> None:
    with pytest.raises(ValueError, match="HTTPS origin"):
        TmsWriteClient(
            base_url="http://tms.example.test",
            api_key=SecretStr("test-tenant-api-key"),
            tms_writes_enabled=True,
            tms_dry_run=False,
            transport=httpx.MockTransport(lambda request: httpx.Response(200)),
        )



def test_address_acknowledgement_mismatch_is_unknown() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "address": {
                    "line1": "Different Street",
                    "landmark": "Secret Landmark",
                    "city": "Chennai",
                    "pincode": "600001",
                }
            },
        )

    with make_client(handler) as client:
        with pytest.raises(TmsWriteOutcomeUnknown):
            client.correct_address(
                awb="AWB-112",
                request=AddressCorrectionWriteRequest(
                    line1="99 Private Street",
                    landmark="Secret Landmark",
                    city="Chennai",
                    pincode="600001",
                ),
                idempotency_key="action-address-2",
                controls=controls_for(ActionType.ADDRESS_CORRECTION),
            )
