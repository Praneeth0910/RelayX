"""Frozen public API contract tests for FORGE-owned customer and ops routes."""

from __future__ import annotations

from app.api.routes import customer_web_chat, operations
from app.core.customer_origin import CustomerOriginPolicy
from app.schemas import (
    OperatorConversationListItemRead,
    OperatorConversationListResponse,
    OperatorConversationTimelineResponse,
    OperatorMetricsResponse,
    OperatorTimelineEventRead,
)
from app.schemas.customer_chat import (
    CustomerChatErrorDetail,
    CustomerChatErrorResponse,
    CustomerConversationResponse,
    CustomerConversationView,
    CustomerMessageQueuedResponse,
    CustomerMessageSubmitRequest,
    CustomerMessageView,
    CustomerPendingProposal,
    CustomerProposalConfirmationResponse,
    CustomerRenderAckResponse,
    CustomerSessionExchangeRequest,
    CustomerSessionExchangeResponse,
    CustomerSessionResponse,
)
from fastapi import FastAPI, HTTPException
from starlette.requests import Request
from starlette.types import Scope

CUSTOMER_ROUTES = {
    ("POST", "/api/v1/customer/session/exchange"),
    ("GET", "/api/v1/customer/session"),
    ("POST", "/api/v1/customer/session/csrf/rotate"),
    ("GET", "/api/v1/customer/conversation"),
    ("GET", "/api/v1/customer/pincodes/{pin}"),
    ("POST", "/api/v1/customer/conversation/messages"),
    ("POST", "/api/v1/customer/conversation/messages/{message_id}/render-ack"),
    ("POST", "/api/v1/customer/conversation/proposals/{proposal_id}/confirm"),
}

OPS_ROUTES = {
    ("GET", "/api/v1/ops/brands"),
    ("GET", "/api/v1/ops/brands/{brand_id}"),
    ("GET", "/api/v1/ops/conversations"),
    ("GET", "/api/v1/ops/metrics"),
    ("GET", "/api/v1/ops/conversations/{conversation_id}"),
    ("POST", "/api/v1/ops/conversations/{conversation_id}/takeover"),
    ("POST", "/api/v1/ops/conversations/{conversation_id}/release"),
    ("GET", "/api/v1/ops/conversations/{conversation_id}/timeline"),
}


def _openapi() -> dict:
    app = FastAPI()
    app.include_router(customer_web_chat.router)
    app.include_router(operations.router)
    return app.openapi()


def _route(spec: dict, method: str, path: str) -> dict:
    return spec["paths"][path][method.lower()]


def test_openapi_route_set_matches_frozen_consumer_contract() -> None:
    spec = _openapi()
    actual = {
        (method.upper(), path) for path, methods in spec["paths"].items() for method in methods
    }
    assert actual == CUSTOMER_ROUTES | OPS_ROUTES


def test_customer_mutations_require_csrf_and_idempotency_headers() -> None:
    spec = _openapi()
    mutations = (
        ("POST", "/api/v1/customer/session/csrf/rotate", False),
        ("POST", "/api/v1/customer/conversation/messages", True),
        ("POST", "/api/v1/customer/conversation/messages/{message_id}/render-ack", True),
        ("POST", "/api/v1/customer/conversation/proposals/{proposal_id}/confirm", True),
    )
    for method, path, requires_idempotency in mutations:
        parameters = {
            (param["in"], param["name"]) for param in _route(spec, method, path)["parameters"]
        }
        assert ("header", "X-CSRF-Token") in parameters, path
        assert ("cookie", customer_web_chat.CUSTOMER_SESSION_COOKIE) in parameters, path
        assert (("header", "Idempotency-Key") in parameters) is requires_idempotency, path

    assert "202" in _route(spec, "POST", "/api/v1/customer/conversation/messages")["responses"]
    assert "parameters" not in _route(spec, "POST", "/api/v1/customer/session/exchange")


def _origin_request(origin_values: list[bytes]) -> Request:
    scope: Scope = {
        "type": "http",
        "method": "POST",
        "scheme": "http",
        "path": "/api/v1/customer/conversation/messages",
        "headers": [(b"origin", value) for value in origin_values],
        "query_string": b"",
        "app": type("App", (), {"state": type("State", (), {})()})(),
    }
    scope["app"].state.customer_origin_policy = CustomerOriginPolicy(
        ["https://chat.example.test"], app_env="test"
    )
    return Request(scope)


def test_customer_origin_guard_rejects_missing_duplicate_and_unlisted_origin() -> None:
    customer_web_chat.require_customer_origin(_origin_request([b"https://chat.example.test"]))

    for values in (
        [],
        [b"https://chat.example.test", b"https://chat.example.test"],
        [b"https://evil.test"],
    ):
        try:
            customer_web_chat.require_customer_origin(_origin_request(values))
        except HTTPException as exc:
            assert exc.status_code == 403
        else:
            raise AssertionError(f"Origin guard accepted {values}")


def test_operator_takeover_and_release_require_idempotency_key() -> None:
    spec = _openapi()
    for path in (
        "/api/v1/ops/conversations/{conversation_id}/takeover",
        "/api/v1/ops/conversations/{conversation_id}/release",
    ):
        parameters = {
            (param["in"], param["name"]) for param in _route(spec, "POST", path)["parameters"]
        }
        assert ("header", "Idempotency-Key") in parameters, path


def test_customer_public_dto_fields_are_allowlisted() -> None:
    assert set(CustomerSessionExchangeRequest.model_fields) == {"token"}
    assert set(CustomerSessionExchangeResponse.model_fields) == {
        "conversation_id",
        "expires_at",
        "idle_expires_at",
        "absolute_expires_at",
        "request_id",
    }
    assert set(CustomerSessionResponse.model_fields) == {
        "conversation_id",
        "expires_at",
        "idle_expires_at",
        "absolute_expires_at",
        "csrf_token",
        "csrf_expires_at",
        "request_id",
    }
    assert set(CustomerMessageSubmitRequest.model_fields) == {"text", "language_hint"}
    assert set(CustomerMessageQueuedResponse.model_fields) == {
        "message_id",
        "status",
        "request_id",
    }
    assert set(CustomerRenderAckResponse.model_fields) == {
        "message_id",
        "status",
        "displayed_at",
        "request_id",
    }
    assert set(CustomerProposalConfirmationResponse.model_fields) == {
        "proposal_id",
        "status",
        "confirmed_at",
        "replayed",
        "request_id",
    }
    assert set(CustomerMessageView.model_fields) == {
        "id",
        "direction",
        "text",
        "language",
        "created_at",
        "display_state",
        "displayed_at",
    }
    assert set(CustomerPendingProposal.model_fields) == {
        "proposal_id",
        "status",
        "expires_at",
    }
    assert set(CustomerConversationView.model_fields) == {
        "id",
        "status",
        "language",
        "script",
        "started_at",
        "last_message_at",
        "opted_out",
        "pending_prompt",
        "pending_proposal",
    }
    assert set(CustomerConversationResponse.model_fields) == {
        "conversation",
        "messages",
        "request_id",
    }
    assert set(CustomerChatErrorDetail.model_fields) == {
        "code",
        "message",
        "retryable",
        "request_id",
        "field_errors",
    }
    assert set(CustomerChatErrorResponse.model_fields) == {"error"}


def test_operator_public_dto_fields_preserve_unavailable_state_and_event_sources() -> None:
    assert set(OperatorMetricsResponse.model_fields) == {
        "total_conversations",
        "contacted",
        "resolved",
        "rescued",
        "median_time_to_resolve_seconds",
        "cost_per_rescued_inr",
        "request_id",
    }
    assert OperatorMetricsResponse.model_fields["median_time_to_resolve_seconds"].annotation == (
        float | None
    )
    assert OperatorMetricsResponse.model_fields["cost_per_rescued_inr"].annotation == (float | None)
    assert set(OperatorTimelineEventRead.model_fields) == {
        "id",
        "source",
        "event_type",
        "title",
        "action_id",
        "occurred_at",
        "observed_at",
        "details",
    }
    assert set(OperatorConversationTimelineResponse.model_fields) == {
        "conversation_id",
        "progress_status",
        "progress_label",
        "items",
        "limit",
        "next_cursor",
        "has_more",
        "request_id",
    }
    assert set(OperatorConversationListItemRead.model_fields) == {
        "id",
        "status",
        "language",
        "script",
        "ndr_reason_code",
        "tms_status",
        "payment_mode",
        "human_owner",
        "started_at",
        "last_message_at",
        "updated_at",
    }
    assert set(OperatorConversationListResponse.model_fields) == {
        "items",
        "limit",
        "next_cursor",
        "has_more",
        "request_id",
    }
