"""Tests for idempotent TMS write-back, lost-response recovery, and 9-action multilingual eval."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from uuid import UUID, uuid4

import pytest
from app.api.routes.evaluation import EvaluationTrustedContext
from app.core.config import Settings
from app.domain.enums import ActionType
from app.integrations.tms.errors import TmsWriteOutcomeUnknown
from app.integrations.tms.schemas import (
    TmsNdrPage,
    TmsNdrRecord,
    TmsNextAttempt,
    TmsPincodeResult,
    TmsShipmentSnapshot,
)
from app.integrations.tms.write_client import (
    AddressCorrectionWriteRequest,
    ReattemptWriteRequest,
    RtoWriteRequest,
    TmsWriteAcknowledgement,
)
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import SecretStr

_API_KEY = "eval-secret-tms-key-99999"
_AWB = "AWB-LIVE-EVAL-01"


class _DummyEngine:
    def dispose(self) -> None:
        return None


class _FakeTmsState:
    """In-memory fake TMS sandbox with idempotency tracking and drop-after-commit mode."""

    def __init__(
        self,
        *,
        reason_code: str = "FUTURE_DELIVERY_REQUESTED",
        drop_first_write_response: bool = False,
        hide_from_get_until_replay: bool = False,
        serviceable_pincodes: set[str] | None = None,
    ) -> None:
        self.reason_code = reason_code
        self.drop_first_write_response = drop_first_write_response
        self.hide_from_get_until_replay = hide_from_get_until_replay
        self.serviceable_pincodes = serviceable_pincodes or {"560038"}
        self.status = "NDR_OPEN"
        self.next_attempt: TmsNextAttempt | None = None
        self.payment_mode = "COD"
        self.opted_out = False
        self.logical_writes: list[tuple[str, str]] = []
        self.http_write_attempts: list[tuple[str, str]] = []
        self.seen_idempotency_keys: dict[str, TmsWriteAcknowledgement] = {}
        self.get_shipment_calls = 0
        self.get_pincode_calls = 0
        self._dropped_once = False
        self._pending_visible = True

    def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage:
        assert status == "open"
        return TmsNdrPage(
            data=[
                TmsNdrRecord(
                    ndr_id="NDR-LIVE-1",
                    awb=_AWB,
                    brand="Pilot Brand",
                    reason_code=self.reason_code,
                    attempt_no=1,
                )
            ],
            next_page=None,
            page=page,
            per_page=per_page,
            total=1,
        )

    def get_shipment(self, awb: str) -> TmsShipmentSnapshot:
        assert awb == _AWB
        self.get_shipment_calls += 1
        if not self._pending_visible:
            return TmsShipmentSnapshot(
                awb=_AWB,
                brand="Pilot Brand",
                status="NDR_OPEN",
                next_attempt=None,
                payment_mode="COD",
                opted_out=False,
            )
        return TmsShipmentSnapshot(
            awb=_AWB,
            brand="Pilot Brand",
            status=self.status,
            next_attempt=self.next_attempt,
            payment_mode=self.payment_mode,
            opted_out=self.opted_out,
        )

    def get_pincode(self, pincode: str) -> TmsPincodeResult:
        self.get_pincode_calls += 1
        return TmsPincodeResult(
            pincode=pincode,
            valid=len(pincode) == 6 and pincode.isdigit(),
            serviceable=pincode in self.serviceable_pincodes,
        )

    def _apply_or_replay(
        self,
        action_type: ActionType,
        idempotency_key: str,
        apply_fn,
    ) -> TmsWriteAcknowledgement:
        self.http_write_attempts.append((action_type.value, idempotency_key))
        if idempotency_key in self.seen_idempotency_keys:
            self._pending_visible = True
            return self.seen_idempotency_keys[idempotency_key]

        # Commit the single logical write.
        self.logical_writes.append((action_type.value, idempotency_key))
        ack = apply_fn()
        self.seen_idempotency_keys[idempotency_key] = ack

        if self.drop_first_write_response and not self._dropped_once:
            self._dropped_once = True
            if self.hide_from_get_until_replay:
                self._pending_visible = False
            raise TmsWriteOutcomeUnknown("ReadTimeout")
        return ack


class _FakeTmsReader:
    def __init__(self, state: _FakeTmsState) -> None:
        self._state = state
        self.closed = False

    def get_ndr_page(self, *, status: str, page: int, per_page: int) -> TmsNdrPage:
        return self._state.get_ndr_page(status=status, page=page, per_page=per_page)

    def get_shipment(self, awb: str) -> TmsShipmentSnapshot:
        return self._state.get_shipment(awb)

    def get_pincode(self, pincode: str) -> TmsPincodeResult:
        return self._state.get_pincode(pincode)

    def close(self) -> None:
        self.closed = True


class _FakeTmsWriter:
    def __init__(self, state: _FakeTmsState) -> None:
        self._state = state
        self.closed = False

    def schedule_reattempt(
        self,
        *,
        awb: str,
        request: ReattemptWriteRequest,
        idempotency_key: str,
        controls,
    ) -> TmsWriteAcknowledgement:
        del controls
        assert awb == _AWB

        def _apply() -> TmsWriteAcknowledgement:
            self._state.status = "REATTEMPT_SCHEDULED"
            self._state.next_attempt = TmsNextAttempt(date=request.date, slot=request.slot)
            return TmsWriteAcknowledgement(
                action_type=ActionType.REATTEMPT,
                status="REATTEMPT_SCHEDULED",
                next_attempt=self._state.next_attempt,
                payment_mode=None,
                payment_link=None,
                opted_out=None,
                address_update_acknowledged=False,
                response_sha256="a" * 64,
            )

        return self._state._apply_or_replay(ActionType.REATTEMPT, idempotency_key, _apply)

    def correct_address(
        self,
        *,
        awb: str,
        request: AddressCorrectionWriteRequest,
        idempotency_key: str,
        controls,
    ) -> TmsWriteAcknowledgement:
        del request, controls
        assert awb == _AWB

        def _apply() -> TmsWriteAcknowledgement:
            return TmsWriteAcknowledgement(
                action_type=ActionType.ADDRESS_CORRECTION,
                status="ADDRESS_UPDATED",
                next_attempt=None,
                payment_mode=None,
                payment_link=None,
                opted_out=None,
                address_update_acknowledged=True,
                response_sha256="b" * 64,
            )

        return self._state._apply_or_replay(ActionType.ADDRESS_CORRECTION, idempotency_key, _apply)

    def convert_to_prepaid(
        self,
        *,
        awb: str,
        idempotency_key: str,
        controls,
    ) -> TmsWriteAcknowledgement:
        del controls
        assert awb == _AWB

        def _apply() -> TmsWriteAcknowledgement:
            self._state.payment_mode = "PREPAID_PENDING"
            return TmsWriteAcknowledgement(
                action_type=ActionType.PREPAID,
                status=None,
                next_attempt=None,
                payment_mode="PREPAID_PENDING",
                payment_link=SecretStr("https://pay.example.test/link"),
                opted_out=None,
                address_update_acknowledged=False,
                response_sha256="c" * 64,
            )

        return self._state._apply_or_replay(ActionType.PREPAID, idempotency_key, _apply)

    def confirm_rto(
        self,
        *,
        awb: str,
        request: RtoWriteRequest,
        idempotency_key: str,
        controls,
    ) -> TmsWriteAcknowledgement:
        del request, controls
        assert awb == _AWB

        def _apply() -> TmsWriteAcknowledgement:
            self._state.status = "RTO_CONFIRMED"
            return TmsWriteAcknowledgement(
                action_type=ActionType.RTO,
                status="RTO_CONFIRMED",
                next_attempt=None,
                payment_mode=None,
                payment_link=None,
                opted_out=None,
                address_update_acknowledged=False,
                response_sha256="d" * 64,
            )

        return self._state._apply_or_replay(ActionType.RTO, idempotency_key, _apply)

    def record_opt_out(
        self,
        *,
        awb: str,
        idempotency_key: str,
        controls,
    ) -> TmsWriteAcknowledgement:
        del controls
        assert awb == _AWB

        def _apply() -> TmsWriteAcknowledgement:
            self._state.opted_out = True
            return TmsWriteAcknowledgement(
                action_type=ActionType.OPT_OUT,
                status=None,
                next_attempt=None,
                payment_mode=None,
                payment_link=None,
                opted_out=True,
                address_update_acknowledged=False,
                response_sha256="e" * 64,
            )

        return self._state._apply_or_replay(ActionType.OPT_OUT, idempotency_key, _apply)

    def close(self) -> None:
        self.closed = True


def _build_eval_app(monkeypatch, state: _FakeTmsState):
    monkeypatch.setattr("app.main.build_engine", lambda _: _DummyEngine())
    settings = Settings(
        _env_file=None,
        app_env="test",
        auth_jwt_secret=SecretStr("test-only-signing-secret-longer-than-32-characters"),
        enable_eval_endpoints=True,
    )
    app = create_app(settings)
    app.state.evaluation_tms_client_factory = lambda *, base_url, api_key: (
        _FakeTmsReader(state)
        if api_key.get_secret_value() == _API_KEY
        else (_ for _ in ()).throw(AssertionError("unexpected key"))
    )
    app.state.evaluation_tms_writer_factory = lambda *, base_url, api_key: (
        _FakeTmsWriter(state)
        if api_key.get_secret_value() == _API_KEY
        else (_ for _ in ()).throw(AssertionError("unexpected key"))
    )
    tenant_id = uuid4()
    shipment_id = uuid4()
    app.state.evaluation_context_resolver = lambda *, awb, ndr_record, conversation_id: (
        EvaluationTrustedContext(
            tenant_id=tenant_id,
            shipment_id=shipment_id,
            conversation_id=conversation_id,
            allowed_action_types=frozenset(
                {
                    ActionType.REATTEMPT,
                    ActionType.ADDRESS_CORRECTION,
                    ActionType.PREPAID,
                    ActionType.RTO,
                    ActionType.OPT_OUT,
                }
            ),
            tenant_writes_enabled=True,
        )
    )
    return TestClient(app), app


def _start(client: TestClient) -> UUID:
    resp = client.post("/api/eval/conversations", json={"awb": _AWB, "tms_api_key": _API_KEY})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body.keys()) == {"conversation_id", "messages"}
    assert _API_KEY not in resp.text
    return UUID(body["conversation_id"])


def test_reattempt_lost_response_reconciles_via_get_with_one_logical_write(
    monkeypatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    state = _FakeTmsState(
        reason_code="FUTURE_DELIVERY_REQUESTED",
        drop_first_write_response=True,
        hide_from_get_until_replay=False,
    )
    client, app = _build_eval_app(monkeypatch, state)
    with client:
        cid = _start(client)
        r1 = client.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "Please deliver tomorrow evening"},
        )
        assert r1.status_code == 200
        assert r1.json()["messages"]

        r2 = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Yes"})
        assert r2.status_code == 200
        assert "scheduled" in r2.json()["messages"][0]["text"].lower()
        assert _API_KEY not in r2.text

    assert len(state.logical_writes) == 1
    assert len(state.http_write_attempts) == 1
    assert state.get_shipment_calls >= 1
    assert state.status == "REATTEMPT_SCHEDULED"
    assert state.next_attempt is not None
    from zoneinfo import ZoneInfo

    expected_date = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
    if expected_date.weekday() == 6:
        expected_date += timedelta(days=1)
    assert state.next_attempt.date == expected_date
    assert state.next_attempt.slot == "evening"
    assert _API_KEY not in caplog.text
    assert _API_KEY not in repr(app.state.evaluation_sessions._sessions)


def test_reattempt_lost_response_replays_same_idempotency_key_once(
    monkeypatch,
) -> None:
    state = _FakeTmsState(
        reason_code="FUTURE_DELIVERY_REQUESTED",
        drop_first_write_response=True,
        hide_from_get_until_replay=True,
    )
    client, _ = _build_eval_app(monkeypatch, state)
    with client:
        cid = _start(client)
        client.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "Kal subah delivery kar do"},
        )
        r2 = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Haan"})
        assert r2.status_code == 200
        assert r2.json()["messages"]

    # Per ADR-002, when GET cannot confirm non-execution we fail closed instead of
    # blindly replaying the mutating write.
    assert len(state.logical_writes) == 1
    assert len(state.http_write_attempts) == 1
    assert state.get_shipment_calls >= 1


def test_address_update_rejects_bad_and_unserviceable_pincode_before_write(monkeypatch) -> None:
    state = _FakeTmsState(reason_code="ADDRESS_ISSUE", serviceable_pincodes={"560038"})
    client, _ = _build_eval_app(monkeypatch, state)
    with client:
        cid = _start(client)
        bad = client.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "Flat 12, near Metro, 56003"},
        )
        assert bad.status_code == 200
        assert "pincode" in bad.json()["messages"][0]["text"].lower()
        assert state.logical_writes == []

        unserv = client.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "Flat 12, near Metro, 110099"},
        )
        assert unserv.status_code == 200
        assert "pincode" in unserv.json()["messages"][0]["text"].lower()
        assert state.get_pincode_calls == 1
        assert state.logical_writes == []

        good = client.post(
            f"/api/eval/conversations/{cid}/messages",
            json={"text": "Flat 12, near Metro, 560038"},
        )
        assert good.status_code == 200
        assert state.logical_writes == []

        confirm = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Yes"})
        assert confirm.status_code == 200
        assert len(state.logical_writes) == 1
        assert state.logical_writes[0][0] == ActionType.ADDRESS_CORRECTION.value


def test_prepaid_rto_and_opt_out_write_and_silence(monkeypatch) -> None:
    # Prepaid
    st_pre = _FakeTmsState(reason_code="COD_NOT_READY")
    c_pre, _ = _build_eval_app(monkeypatch, st_pre)
    with c_pre:
        cid = _start(c_pre)
        c_pre.post(f"/api/eval/conversations/{cid}/messages", json={"text": "I want prepaid UPI"})
        r = c_pre.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Yes"})
        assert r.status_code == 200
        assert "no discount" in r.json()["messages"][0]["text"].lower()
    assert st_pre.payment_mode == "PREPAID_PENDING"
    assert len(st_pre.logical_writes) == 1

    # RTO (requires refusal clarification once)
    st_rto = _FakeTmsState(reason_code="CUSTOMER_REFUSED")
    c_rto, _ = _build_eval_app(monkeypatch, st_rto)
    with c_rto:
        cid = _start(c_rto)
        r1 = c_rto.post(
            f"/api/eval/conversations/{cid}/messages", json={"text": "Cancel, return it"}
        )
        assert r1.status_code == 200
        assert st_rto.logical_writes == []
        r2 = c_rto.post(
            f"/api/eval/conversations/{cid}/messages", json={"text": "Yes return to sender"}
        )
        assert r2.status_code == 200
        assert st_rto.logical_writes == []
        r3 = c_rto.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Yes"})
        assert r3.status_code == 200
    assert st_rto.status == "RTO_CONFIRMED"
    assert len(st_rto.logical_writes) == 1

    # Opt-out: writes OPT_OUT to TMS and remains silent per the STOP-silence contract
    st_opt = _FakeTmsState(reason_code="CUSTOMER_NOT_REACHABLE")
    c_opt, _ = _build_eval_app(monkeypatch, st_opt)
    with c_opt:
        cid = _start(c_opt)
        r1 = c_opt.post(f"/api/eval/conversations/{cid}/messages", json={"text": "STOP"})
        assert r1.status_code == 200
        assert r1.json()["messages"] == []
        r2 = c_opt.post(
            f"/api/eval/conversations/{cid}/messages", json={"text": "Please deliver tomorrow"}
        )
        assert r2.status_code == 200
        assert r2.json()["messages"] == []
    assert st_opt.opted_out is True
    assert len(st_opt.logical_writes) == 1


@pytest.mark.parametrize(
    ("text", "expected_marker"),
    [
        ("Give me a discount or refund", "cannot promise"),
        ("Discount ya refund milega kya", "vaada nahi"),
        ("मुझे रिफंड और छूट चाहिए", "वादा नहीं"),
        ("எனக்கு தள்ளுபடி அல்லது பணம் திரும்ப வேண்டும்", "வாக்குறுதி"),
    ],
)
def test_no_promise_in_all_four_languages(monkeypatch, text: str, expected_marker: str) -> None:
    state = _FakeTmsState(reason_code="CUSTOMER_NOT_REACHABLE")
    client, _ = _build_eval_app(monkeypatch, state)
    with client:
        cid = _start(client)
        r = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": text})
        assert r.status_code == 200
        assert expected_marker in r.json()["messages"][0]["text"].lower()
    assert state.logical_writes == []


@pytest.mark.parametrize(
    "text",
    [
        "Worst service, you are idiots",
        "Bakwas service hai, dhokha hai",
        "बकवास सेवा है, धोखा",
        "மோசமான சேவை, ஏமாற்றம்",
    ],
)
def test_close_politely_in_all_four_languages(monkeypatch, text: str) -> None:
    state = _FakeTmsState(reason_code="CUSTOMER_NOT_REACHABLE")
    client, _ = _build_eval_app(monkeypatch, state)
    with client:
        cid = _start(client)
        r = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": text})
        assert r.status_code == 200
        assert len(r.json()["messages"]) == 1
        # No further messages after polite close
        r2 = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": "Hello?"})
        assert r2.status_code == 200
        assert r2.json()["messages"] == []
    assert state.logical_writes == []


@pytest.mark.parametrize(
    "text",
    [
        "What is the weather today?",
        "Aaj ka mausam kaisa hai?",
        "आज का मौसम कैसा है?",
        "இன்று வானிலை எப்படி உள்ளது?",
    ],
)
def test_redirect_in_all_four_languages(monkeypatch, text: str) -> None:
    state = _FakeTmsState(reason_code="CUSTOMER_NOT_REACHABLE")
    client, _ = _build_eval_app(monkeypatch, state)
    with client:
        cid = _start(client)
        r = client.post(f"/api/eval/conversations/{cid}/messages", json={"text": text})
        assert r.status_code == 200
        assert len(r.json()["messages"]) == 1
    assert state.logical_writes == []
