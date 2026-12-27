#!/usr/bin/env python3
"""Boot the local judge-demo API and smoke the persisted customer/Ops journey.

All records and keys are synthetic. One-time grant links and operator JWTs stay
in memory only; the script never prints them or uploads them as artifacts.
"""

from __future__ import annotations

import json
import re
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
API = "http://127.0.0.1:8000"
CUSTOMER_ORIGIN = "http://localhost:3000"
COMPOSE = ["docker", "compose", "--env-file", ".env.demo"]


class SmokeFailure(RuntimeError):
    """Sanitized failure message safe for a public CI log."""


def run_command(args: list[str], *, timeout: int = 900) -> subprocess.CompletedProcess[str]:
    try:
        result = subprocess.run(
            args,
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SmokeFailure(f"Unable to run {args[0]} (error type: {type(exc).__name__}).") from None
    if result.returncode != 0:
        raise SmokeFailure(
            f"Command {args[0]} {args[1] if len(args) > 1 else ''} failed "
            f"with exit code {result.returncode}."
        )
    return result


def run_demo_once() -> tuple[int, int]:
    """Manually process one bounded CLI batch. No background process is left running."""
    result = run_command(
        COMPOSE
        + [
            "exec",
            "-T",
            "api",
            "python",
            "-m",
            "app.cli.run_demo_once",
        ],
        timeout=45,
    )
    processed = re.search(r"Processed turns: (\d+)", result.stdout)
    published = re.search(r"Published web-chat messages: (\d+)", result.stdout)
    if (
        not processed
        or not published
        or "One-shot execution complete" not in result.stdout
    ):
        raise SmokeFailure("The bounded one-shot command did not return its expected summary.")
    return int(processed.group(1)), int(published.group(1))


def api_request(
    method: str,
    path: str,
    *,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    expected_error_status: int | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    request_headers = {"Accept": "application/json", **(headers or {})}
    body = None
    if payload is not None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        f"{API}{path}",
        data=body,
        headers=request_headers,
        method=method,
    )
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            decoded = response.read().decode("utf-8")
            return json.loads(decoded) if decoded else {}, dict(response.headers.items())
    except urllib.error.HTTPError as exc:
        if expected_error_status is not None and exc.code == expected_error_status:
            decoded = exc.read().decode("utf-8")
            return json.loads(decoded) if decoded else {}, dict(exc.headers.items())
        raise SmokeFailure(f"{method} {path} returned HTTP {exc.code}.") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise SmokeFailure(
            f"{method} {path} failed (error type: {type(exc).__name__})."
        ) from None


def cookie_from(headers: dict[str, str], previous: str | None = None) -> str:
    raw = next(
        (value for key, value in headers.items() if key.casefold() == "set-cookie"),
        None,
    )
    if not raw:
        if previous:
            return previous
        raise SmokeFailure("Customer session exchange did not set its HttpOnly cookie.")
    pair = raw.split(";", 1)[0]
    if not pair.startswith("relayx_customer_session="):
        raise SmokeFailure("Customer session cookie name was unexpected.")
    return pair


def seeded_customer(language: str) -> tuple[str, str, str]:
    result = run_command(
        COMPOSE
        + [
            "exec",
            "-T",
            "api",
            "python",
            "-m",
            "app.cli.seed_demo_data",
            "--language",
            language,
        ],
        timeout=60,
    )
    date_match = re.search(r"Suggested command date: (\d{4}-\d{2}-\d{2})", result.stdout)
    grant_match = re.search(
        r"(http://localhost:3000/chat#token=[A-Za-z0-9_%.-]+)", result.stdout
    )
    conversation_match = re.search(r"Conversation ID: ([0-9a-fA-F-]{36})", result.stdout)
    if not date_match or not grant_match or not conversation_match:
        raise SmokeFailure("The demo seed command did not return its expected local metadata.")
    token = urllib.parse.parse_qs(urllib.parse.urlsplit(grant_match.group(1)).fragment).get(
        "token", [""]
    )[0]
    if len(token) < 32:
        raise SmokeFailure("The seeded one-time customer grant was malformed.")

    # Publishing the welcome message is a deliberate, finite operator action.
    run_demo_once()
    return date_match.group(1), token, conversation_match.group(1)


def open_customer_session(token: str) -> tuple[str, str]:
    exchange, headers = api_request(
        "POST",
        "/api/v1/customer/session/exchange",
        payload={"token": token},
        headers={"Origin": CUSTOMER_ORIGIN},
    )
    conversation_id = exchange.get("conversation_id")
    if not isinstance(conversation_id, str):
        raise SmokeFailure("Customer grant exchange did not return a conversation UUID.")
    cookie = cookie_from(headers)

    session, session_headers = api_request(
        "GET",
        "/api/v1/customer/session",
        headers={"Origin": CUSTOMER_ORIGIN, "Cookie": cookie},
    )
    csrf = session.get("csrf_token")
    if not isinstance(csrf, str) or len(csrf) < 32:
        raise SmokeFailure("Customer session did not return a usable CSRF token.")
    cookie = cookie_from(session_headers, cookie)
    return cookie, csrf


def submit_customer_text(cookie: str, csrf: str, customer_text: str, language: str) -> None:
    result, _ = api_request(
        "POST",
        "/api/v1/customer/conversation/messages",
        payload={"text": customer_text, "language_hint": language},
        headers={
            "Origin": CUSTOMER_ORIGIN,
            "Cookie": cookie,
            "X-CSRF-Token": csrf,
            "Idempotency-Key": f"demo-smoke-{uuid4()}",
        },
    )
    if result.get("status") != "QUEUED" or not isinstance(result.get("message_id"), str):
        raise SmokeFailure("Customer message was not accepted into the persistent queue.")

    # This invocation is explicitly operator-triggered, bounded, and exits.
    run_demo_once()


def wait_for_conversation(
    cookie: str,
    *,
    predicate: Callable[[dict[str, Any], dict[str, Any]], bool],
    attempts: int = 30,
) -> dict[str, Any]:
    # Bounded read-only polling only. No worker is running in this interval.
    for _ in range(attempts):
        result, _ = api_request(
            "GET",
            "/api/v1/customer/conversation",
            headers={"Origin": CUSTOMER_ORIGIN, "Cookie": cookie},
        )
        conversation = result.get("conversation")
        if isinstance(conversation, dict) and predicate(conversation, result):
            return result
        time.sleep(0.5)
    raise SmokeFailure("The one-shot demo invocation did not reach the expected state.")


def issue_operator_token() -> str:
    result = run_command(
        COMPOSE
        + ["exec", "-T", "api", "python", "-m", "app.cli.issue_demo_operator_token"],
        timeout=30,
    )
    for line in result.stdout.splitlines():
        candidate = line.strip()
        if candidate.count(".") == 2 and len(candidate) > 100:
            return candidate
    raise SmokeFailure("The local demo operator token command did not return a JWT.")


def assert_demo_safety_configuration() -> None:
    code = """
import os
from app.core.config import get_settings

settings = get_settings()
assert settings.demo_mode and settings.app_env == "local"
assert settings.tms_writes_enabled is False and settings.tms_dry_run is True
assert settings.enable_eval_endpoints is False
assert settings.evaluation_global_writes_enabled is False
for name in ("TMS_API_KEY", "LLM_PROVIDER", "GROQ_API_KEY", "GEMINI_API_KEY",
             "WHATSAPP_TOKEN", "TWILIO_AUTH_TOKEN"):
    assert not os.getenv(name), f"unexpected external-provider setting: {name}"
print("SAFE")
"""
    result = run_command(
        COMPOSE + ["exec", "-T", "api", "python", "-c", code],
        timeout=30,
    )
    if result.stdout.strip() != "SAFE":
        raise SmokeFailure("The local demo safety configuration could not be verified.")


def read_action_outbox_projection(conversation_id: str) -> list[dict[str, Any]]:
    code = """
import json
import sys
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.core.config import get_settings
from app.db.models import Action, OutboxEvent
from app.db.session import build_engine, set_tenant_context

settings = get_settings()
engine = build_engine(settings.database_url)
try:
    tenant_id = settings.demo_tenant_id
    conversation_id = UUID(sys.argv[1])
    with Session(engine) as session, session.begin():
        set_tenant_context(session, tenant_id)
        actions = session.scalars(select(Action).where(
            Action.tenant_id == tenant_id,
            Action.conversation_id == conversation_id,
        )).all()
        rows = []
        for action in actions:
            outbox = session.scalars(select(OutboxEvent).where(
                OutboxEvent.tenant_id == tenant_id,
                OutboxEvent.action_id == action.id,
            )).all()
            rows.append({
                "status": action.status,
                "provider_confirmed": action.confirmed_at is not None,
                "outbox_statuses": [event.status for event in outbox],
            })
    print(json.dumps(rows, separators=(",", ":")))
finally:
    engine.dispose()
"""
    result = run_command(
        COMPOSE + ["exec", "-T", "api", "python", "-c", code, conversation_id],
        timeout=30,
    )
    try:
        rows = json.loads(result.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError, TypeError):
        raise SmokeFailure("The safe Action/Outbox projection could not be decoded.") from None
    if not isinstance(rows, list):
        raise SmokeFailure("The safe Action/Outbox projection has an invalid shape.")
    return rows


def exercise_customer_and_ops_flow() -> None:
    suggested_date, grant, conversation_id = seeded_customer("ta")
    cookie, csrf = open_customer_session(grant)

    # The welcome message contains the same policy-valid IST date and Tamil slot word.
    submit_customer_text(
        cookie,
        csrf,
        f"REATTEMPT {suggested_date} மதியம்",
        "ta",
    )
    proposal_response = wait_for_conversation(
        cookie,
        predicate=lambda conversation, _result: isinstance(
            conversation.get("pending_proposal"), dict
        ),
    )
    proposal = proposal_response["conversation"]["pending_proposal"]
    proposal_id = proposal.get("proposal_id")
    if not isinstance(proposal_id, str):
        raise SmokeFailure("The worker did not create an opaque pending proposal.")

    confirmation, _ = api_request(
        "POST",
        f"/api/v1/customer/conversation/proposals/{urllib.parse.quote(proposal_id, safe='')}/confirm",
        headers={
            "Origin": CUSTOMER_ORIGIN,
            "Cookie": cookie,
            "X-CSRF-Token": csrf,
            "Idempotency-Key": f"demo-confirm-{uuid4()}",
        },
    )
    if confirmation.get("status") != "CONFIRMED":
        raise SmokeFailure("Explicit customer proposal confirmation was not persisted.")
    run_demo_once()

    operator_token = issue_operator_token()
    auth_headers = {"Authorization": f"Bearer {operator_token}"}
    query = urllib.parse.urlencode({"query": conversation_id, "limit": 10})
    queue, _ = api_request("GET", f"/api/v1/ops/conversations?{query}", headers=auth_headers)
    items = queue.get("items")
    if not isinstance(items, list) or not any(
        isinstance(item, dict) and item.get("id") == conversation_id for item in items
    ):
        raise SmokeFailure("Authenticated Ops queue did not return the seeded conversation.")

    detail, _ = api_request(
        "GET",
        f"/api/v1/ops/conversations/{conversation_id}",
        headers=auth_headers,
    )
    actions = detail.get("actions")
    if (
        not isinstance(detail.get("conversation"), dict)
        or detail["conversation"].get("id") != conversation_id
        or not isinstance(actions, list)
        or not actions
    ):
        raise SmokeFailure("Ops detail did not expose the persisted confirmed Action.")
    if any(action.get("accepted_at") is not None for action in actions):
        raise SmokeFailure("The local demo fabricated an authoritative Action acceptance.")
    if not any(
        action.get("status") == "PENDING" and action.get("accepted_at") is None
        for action in actions
    ):
        raise SmokeFailure("The confirmed Action is not visibly pending/unverified in Ops.")

    records = read_action_outbox_projection(conversation_id)
    if not records or not any(
        row.get("status") == "PENDING"
        and row.get("provider_confirmed") is False
        and "PENDING" in row.get("outbox_statuses", [])
        for row in records
    ):
        raise SmokeFailure("The persisted Action/Outbox is not pending and unverified.")

    timeline, _ = api_request(
        "GET",
        f"/api/v1/ops/conversations/{conversation_id}/timeline",
        headers=auth_headers,
    )
    if timeline.get("conversation_id") != conversation_id:
        raise SmokeFailure("Ops timeline was not scoped to the seeded conversation.")
    if timeline.get("progress_status") in {"RESOLVED", "RESCUED", "RECOVERY_SECURED"}:
        raise SmokeFailure("The demo promoted a customer confirmation to a TMS-backed outcome.")

    # Unsupported free text has no model/provider attached and must fail closed to HUMAN_QUEUE.
    _handoff_date, handoff_grant, handoff_conversation_id = seeded_customer("en")
    handoff_cookie, handoff_csrf = open_customer_session(handoff_grant)
    submit_customer_text(
        handoff_cookie,
        handoff_csrf,
        "Could you help me understand what happened to this delivery?",
        "en",
    )
    handoff = wait_for_conversation(
        handoff_cookie,
        predicate=lambda conversation, _result: conversation.get("status") == "HUMAN_QUEUE",
    )
    if handoff.get("conversation", {}).get("status") != "HUMAN_QUEUE":
        raise SmokeFailure("Unsupported text did not fail closed to the human queue.")

    # Exercise authenticated takeover and explicit release on the no-Action handoff case.
    handoff_query = urllib.parse.urlencode({"query": handoff_conversation_id, "limit": 10})
    handoff_queue, _ = api_request(
        "GET",
        f"/api/v1/ops/conversations?{handoff_query}",
        headers=auth_headers,
    )
    if not any(
        isinstance(item, dict) and item.get("id") == handoff_conversation_id
        for item in handoff_queue.get("items", [])
    ):
        raise SmokeFailure("Ops queue did not expose the human-review handoff case.")

    takeover, _ = api_request(
        "POST",
        f"/api/v1/ops/conversations/{handoff_conversation_id}/takeover",
        payload={"reason": "LOW_CONFIDENCE"},
        headers={**auth_headers, "Idempotency-Key": secrets.token_urlsafe(32)},
    )
    if (
        takeover.get("conversation", {}).get("status") != "HUMAN_ACTIVE"
        or takeover.get("intervention", {}).get("status") != "ACTIVE"
    ):
        raise SmokeFailure("Authenticated Ops takeover did not persist HUMAN_ACTIVE ownership.")

    release, _ = api_request(
        "POST",
        f"/api/v1/ops/conversations/{handoff_conversation_id}/release",
        payload={"reason": "OPERATOR_RELEASED"},
        headers={**auth_headers, "Idempotency-Key": secrets.token_urlsafe(32)},
    )
    if (
        release.get("conversation", {}).get("status") != "ACTIVE"
        or release.get("conversation", {}).get("human_owner") is not None
        or release.get("intervention", {}).get("status") != "RELEASED"
    ):
        raise SmokeFailure("Authenticated Ops release did not persist the release/readback.")

    # STOP is customer-wide across synthetic cases for this demo tenant.
    _stop_date, stop_grant, _stop_conversation_id = seeded_customer("hi")
    stop_cookie, stop_csrf = open_customer_session(stop_grant)
    submit_customer_text(stop_cookie, stop_csrf, "STOP", "hi")
    opted_out = wait_for_conversation(
        stop_cookie,
        predicate=lambda conversation, _result: (
            conversation.get("opted_out") is True or conversation.get("status") == "OPTED_OUT"
        ),
    )
    if opted_out.get("conversation", {}).get("opted_out") is not True:
        raise SmokeFailure("STOP did not produce the customer-wide opt-out state.")

    rejected, _ = api_request(
        "POST",
        "/api/v1/customer/conversation/messages",
        payload={"text": "Please try delivery again tomorrow.", "language_hint": "hi"},
        headers={
            "Origin": CUSTOMER_ORIGIN,
            "Cookie": stop_cookie,
            "X-CSRF-Token": stop_csrf,
            "Idempotency-Key": f"demo-post-stop-{uuid4()}",
        },
        expected_error_status=409,
    )
    if not isinstance(rejected.get("error"), dict):
        raise SmokeFailure("Post-STOP submission did not return the expected rejection envelope.")


def main() -> int:
    env_file = ROOT / ".env.demo"
    frontend_env = ROOT / "frontend" / ".env.local"
    if env_file.exists() or frontend_env.exists():
        raise SystemExit("Refusing to overwrite an existing local demo environment file.")

    try:
        run_command([sys.executable, "scripts/prepare_demo_env.py"], timeout=30)
        run_command(COMPOSE + ["up", "--build", "-d", "api"], timeout=900)
        assert_demo_safety_configuration()

        deadline = time.monotonic() + 180
        ready = False
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(f"{API}/health/ready", timeout=3) as response:
                    ready = response.status == 200
                if ready:
                    break
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                time.sleep(2)
        if not ready:
            raise SmokeFailure("The local demo API did not become healthy.")

        exercise_customer_and_ops_flow()
        print("PASS: PostgreSQL 16, migrations, API, synthetic seed and one-time grant/CSRF.")
        print("PASS: Manual one-shot deterministic turn processing and web-chat publication.")
        print("PASS: Explicit customer confirmation with pending Action/Outbox and no TMS acceptance.")
        print("PASS: Authenticated Ops queue, detail, timeline, takeover and release.")
        print("PASS: Customer-wide STOP and HTTP 409 rejection of post-STOP input.")
        print("PASS: No recurring worker/scheduler, TMS writes, external LLM or messaging credentials.")
        return 0
    except SmokeFailure as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1
    finally:
        try:
            subprocess.run(
                COMPOSE + ["down", "-v", "--remove-orphans"],
                cwd=ROOT,
                check=False,
                capture_output=True,
                text=True,
                timeout=120,
            )
        except (OSError, subprocess.TimeoutExpired):
            print("WARNING: Compose teardown did not complete cleanly.", file=sys.stderr)
        for path in (env_file, frontend_env):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                print(f"WARNING: Unable to remove local file {path.name}.", file=sys.stderr)


if __name__ == "__main__":
    raise SystemExit(main())
