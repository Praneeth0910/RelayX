"""Strict tests for the customer web-chat Origin allowlist."""

import pytest

from app.core.customer_origin import CustomerOriginError, CustomerOriginPolicy


def test_origin_policy_normalizes_only_case_and_default_ports() -> None:
    policy = CustomerOriginPolicy(
        ["HTTPS://CHAT.EXAMPLE.TEST:443"],
        app_env="staging",
    )

    policy.require_allowed("https://chat.example.test")
    policy.require_allowed("HTTPS://CHAT.EXAMPLE.TEST:443")


def test_origin_policy_rejects_non_matching_scheme_host_or_port() -> None:
    policy = CustomerOriginPolicy(["https://chat.example.test"], app_env="staging")

    for origin in (
        "http://chat.example.test",
        "https://other.example.test",
        "https://chat.example.test:444",
    ):
        with pytest.raises(CustomerOriginError):
            policy.require_allowed(origin)


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "",
        "null",
        "https://chat.example.test,https://other.example.test",
        "https://user:password@chat.example.test",
        "https://*.example.test",
        "https://chat.example.test/",
        "https://chat.example.test/path",
        "https://chat.example.test?next=/",
        "https://chat.example.test#fragment",
        "https://chat.example.test:invalid",
        "https://chat.example.test:0",
        "https://chat.example.test:65536",
        "https://chat.example.test:",
        "https://chat.example.test?",
        "https://chat.example.test#",
        "not-an-origin",
    ],
)
def test_origin_policy_rejects_missing_malformed_and_non_origin_values(
    origin: str | None,
) -> None:
    policy = CustomerOriginPolicy(["https://chat.example.test"], app_env="staging")

    with pytest.raises(CustomerOriginError):
        policy.require_allowed(origin)


def test_origin_policy_rejects_empty_and_duplicate_allowlists() -> None:
    with pytest.raises(CustomerOriginError, match="must not be empty"):
        CustomerOriginPolicy([], app_env="staging")

    with pytest.raises(CustomerOriginError, match="duplicate"):
        CustomerOriginPolicy(
            ["https://chat.example.test", "HTTPS://CHAT.EXAMPLE.TEST:443"],
            app_env="staging",
        )


@pytest.mark.parametrize(
    ("app_env", "origin"),
    [
        ("local", "http://localhost:8000"),
        ("local", "http://127.0.0.1:8080"),
        ("test", "http://[::1]:8000"),
    ],
)
def test_origin_policy_allows_http_only_for_loopback_in_local_or_test(
    app_env: str,
    origin: str,
) -> None:
    policy = CustomerOriginPolicy([origin], app_env=app_env)
    policy.require_allowed(origin)


@pytest.mark.parametrize(
    ("app_env", "origin"),
    [
        ("local", "http://example.test"),
        ("test", "http://10.0.0.5"),
        ("staging", "http://localhost:8000"),
    ],
)
def test_origin_policy_rejects_non_loopback_or_staging_http(
    app_env: str,
    origin: str,
) -> None:
    with pytest.raises(CustomerOriginError, match="HTTPS"):
        CustomerOriginPolicy([origin], app_env=app_env)


def test_origin_policy_rejects_production_like_environment() -> None:
    with pytest.raises(CustomerOriginError, match="unavailable"):
        CustomerOriginPolicy(["https://chat.example.test"], app_env="production-like")


def test_origin_policy_normalizes_local_http_default_port() -> None:
    policy = CustomerOriginPolicy(["HTTP://LOCALHOST:80"], app_env="local")

    policy.require_allowed("http://localhost")
