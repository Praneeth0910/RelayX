"""Compose configuration tests for least-privilege customer runtime env wiring."""

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
CUSTOMER_KEY_NAMES = (
    "RELAYX_CUSTOMER_CSRF_KEY",
    "RELAYX_CUSTOMER_MESSAGE_HMAC_KEY",
    "RELAYX_CUSTOMER_OPT_OUT_HMAC_KEY",
    "RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY",
    "RELAYX_CUSTOMER_PROPOSAL_HMAC_KEY",
    "RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY",
)


def _service_section(compose: str, name: str, next_name: str) -> str:
    marker = f"\n  {name}:\n"
    end_marker = "\nvolumes:\n" if next_name == "volumes" else f"\n  {next_name}:\n"
    return compose.split(marker, 1)[1].split(end_marker, 1)[0]


def test_compose_maps_customer_runtime_secrets_only_to_api_allowlist() -> None:
    compose = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    api = _service_section(compose, "api", "volumes")
    migrate = _service_section(compose, "migrate", "api")

    assert not re.search(r"^\s+env_file:", api, flags=re.MULTILINE)
    assert not re.search(r"^\s+env_file:", migrate, flags=re.MULTILINE)
    assert "MIGRATION_DATABASE_URL:" in migrate
    assert "DATABASE_URL:" in api
    assert "MIGRATION_DATABASE_URL:" not in api

    required_names = (
        "CUSTOMER_CHAT_ACCEPTANCE_ENABLED",
        "CUSTOMER_CHAT_ALLOWED_ORIGINS",
        "OPERATOR_IDEMPOTENCY_HMAC_SECRET",
        *CUSTOMER_KEY_NAMES,
    )
    for name in required_names:
        assert re.search(
            rf"^\s{{6}}{re.escape(name)}:\s*\$\{{{re.escape(name)}:-.*\}}$",
            api,
            flags=re.MULTILINE,
        ), f"{name} must be explicitly mapped with a safe empty/default value"

    assert (
        "CUSTOMER_CHAT_ACCEPTANCE_ENABLED: " + "$" + "{CUSTOMER_CHAT_ACCEPTANCE_ENABLED:-false}"
        in api
    )
    assert "CUSTOMER_CHAT_ALLOWED_ORIGINS: " + "$" + "{CUSTOMER_CHAT_ALLOWED_ORIGINS:-[]}" in api
    assert not any(name in migrate for name in CUSTOMER_KEY_NAMES)
    assert "OPERATOR_IDEMPOTENCY_HMAC_SECRET" not in migrate


def test_env_example_documents_distinct_blank_customer_key_placeholders() -> None:
    env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")

    for name in CUSTOMER_KEY_NAMES:
        assert re.search(rf"^{re.escape(name)}=$", env_example, flags=re.MULTILINE)
    assert "secrets.token_urlsafe(32)" in env_example
    assert "current env resolver supports version 1 only" in env_example
    assert "CUSTOMER_CHAT_ACCEPTANCE_ENABLED=false" in env_example
    assert "CUSTOMER_CHAT_ALLOWED_ORIGINS=[]" in env_example
