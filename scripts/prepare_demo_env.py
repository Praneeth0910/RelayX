#!/usr/bin/env python3
"""Generate ignored, purpose-separated local secrets for the RelayX judge demo."""

from __future__ import annotations

import base64
import os
import secrets
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

ROOT = Path(__file__).resolve().parents[1]


def token_secret() -> str:
    return secrets.token_urlsafe(48)


def aes_key() -> str:
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii").rstrip("=")


def write_private(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    try:
        os.chmod(path, 0o600)
    except OSError:
        # Windows ACLs are managed by the current user profile.
        pass


def main() -> int:
    compose_env = ROOT / ".env.demo"
    frontend_env = ROOT / "frontend" / ".env.local"
    existing = [path for path in (compose_env, frontend_env) if path.exists()]
    if existing:
        names = ", ".join(str(path.relative_to(ROOT)) for path in existing)
        print(f"Refusing to overwrite existing local environment file(s): {names}", file=sys.stderr)
        print("Back them up or remove them deliberately, then rerun this command.", file=sys.stderr)
        return 2

    tenant_id = uuid5(NAMESPACE_URL, "relayx-local-judge-demo-tenant-v1")
    values = {
        "POSTGRES_DB": "relayx",
        "POSTGRES_USER": "relayx_admin",
        "POSTGRES_PASSWORD": token_secret(),
        "RELAYX_APP_PASSWORD": token_secret(),
        "APP_ENV": "local",
        "LOG_LEVEL": "INFO",
        "AUTH_JWT_SECRET": token_secret(),
        "AUTH_JWT_ISSUER": "relayx",
        "AUTH_JWT_AUDIENCE": "relayx-api",
        "OPERATOR_JWKS_URL": "",
        "OPERATOR_JWT_ISSUER": "",
        "OPERATOR_JWT_AUDIENCE": "",
        "OPERATOR_JWT_ALGORITHMS": "RS256",
        "OPERATOR_IDEMPOTENCY_HMAC_SECRET": token_secret(),
        "DEMO_MODE": "true",
        "DEMO_OPERATOR_TOKEN_SECRET": token_secret(),
        "DEMO_TENANT_ID": str(tenant_id),
        "ENABLE_EVAL_ENDPOINTS": "false",
        # The synthetic judge profile never sends customer text to an external LLM.
        "LLM_ENABLED": "false",
        "LLM_PROVIDER": "",
        "LLM_MODEL": "",
        "LLM_TIMEOUT_SECONDS": "30",
        "CUSTOMER_CHAT_ACCEPTANCE_ENABLED": "true",
        "CUSTOMER_CHAT_ALLOWED_ORIGINS": '["http://localhost:3000"]',
        "RELAYX_CUSTOMER_CSRF_KEY": token_secret(),
        "RELAYX_CUSTOMER_MESSAGE_HMAC_KEY": token_secret(),
        "RELAYX_CUSTOMER_OPT_OUT_HMAC_KEY": token_secret(),
        "RELAYX_CUSTOMER_OPT_OUT_ENCRYPTION_KEY": aes_key(),
        "RELAYX_CUSTOMER_PROPOSAL_HMAC_KEY": token_secret(),
        "RELAYX_CUSTOMER_PROPOSAL_ENCRYPTION_KEY": aes_key(),
        "TMS_WRITES_ENABLED": "false",
        "TMS_DRY_RUN": "true",
        "TMS_RPM_LIMIT": "24",
        "TIMEZONE": "Asia/Kolkata",
    }
    write_private(
        compose_env,
        "# Local judge demo secrets; ignored by git. Never commit this file.\n"
        + "".join(f"{name}={value}\n" for name, value in values.items()),
    )
    write_private(
        frontend_env,
        "# Local judge demo frontend settings; ignored by git.\n"
        "NEXT_PUBLIC_CUSTOMER_CHAT_MODE=live\n"
        "NEXT_PUBLIC_RELAYX_DEMO_MODE=true\n"
        "RELAYX_API_REWRITE_TARGET=http://127.0.0.1:8000\n",
    )

    print("Created .env.demo and frontend/.env.local with distinct random local-only keys.")
    print("Secrets were not printed. The demo tenant ID is stable across reseeds.")
    print("Next: docker compose --env-file .env.demo up --build -d api")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
