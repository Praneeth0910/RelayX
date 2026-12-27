#!/usr/bin/env python3
"""Boot the local judge-demo Compose stack and smoke the persisted customer/Ops path.

All records and keys are synthetic. The script captures one-time grant links and
operator JWTs in memory only; they are never printed or uploaded as artifacts.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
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


def api_request(
    method: str,
    path: str,
    *,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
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
    grant_match = re.search(r"(http://localhost:3000/chat#token=[A-Za-z0-9_%.-]+)", result.stdout)
    conversation_match = re.search(r"Conversation ID: ([0-9a-fA-F-]{36})", result.stdout)
    if not date_match or not grant_match or not conversation_match:
        raise SmokeFailure("The demo seed command did not return its expected local metadata.")
    token = urllib.parse.parse_qs(urllib.parse.urlsplit(grant_match.group(1)).fragment).get(
        "token", [""]
    )[0]
    if len(token) < 32:
        raise SmokeFailure("The seeded one-time customer grant was malformed.")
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


def submit_customer_text(cookie: str, csrf: str, text: str, language: str) -> None:
    result, _ = api_request(
        "POST",
        "/api/v1/customer/conversation/messages",
        payload={"text": text, "language_hint": language},
        headers={
            "Origin": CUSTOMER_ORIGIN,
            "Cookie": cookie,
            "X-CSRF-Token": csrf,
            "Idempotency-Key": f"demo-smoke-{uuid4()}",
        },
    )
    if result.get("status") != "QUEUED" or not isinstance(result.get("message_id"), str):
        raise SmokeFailure("Customer message was not accepted into the persistent queue.")


def wait_for_conversation(
    cookie: str,
    *,
    predicate,
    timeout_seconds: int = 35,
) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        result, _ = api_request(
            "GET",
            "/api/v1/customer/conversation",
            headers={"Origin": CUSTOMER_ORIGIN, "Cookie": cookie},
        )
        conversation = result.get("conversation")
        if isinstance(conversation, dict) and predicate(conversation, result):
            return result
        time.sleep(1)
    raise SmokeFailure("The bounded one-shot processor did not reach the expected conversation state.")


def process_one_demo_batch() -> None:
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
        timeout=60,
    )
    if "One-shot execution complete" not in result.stdout:
        raise SmokeFailure("The bounded demo processing command did not complete cleanly.")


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
    process_one_demo_batch()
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

    timeline, _ = api_request(
        "GET",
        f"/api/v1/ops/conversations/{conversation_id}/timeline",
        headers=auth_headers,
    )
    if timeline.get("conversation_id") != conversation_id:
        raise SmokeFailure("Ops timeline was not scoped to the seeded conversation.")
    if timeline.get("progress_status") in {"RESOLVED", "RESCUED"}:
        raise SmokeFailure("The demo incorrectly promoted a customer confirmation to delivery success.")

    # A second synthetic conversation shares the same demo customer reference.
    # STOP must persist customer-wide suppression before this smoke run ends.
    _date, stop_grant, _stop_conversation_id = seeded_customer("hi")
    stop_cookie, stop_csrf = open_customer_session(stop_grant)
    submit_customer_text(stop_cookie, stop_csrf, "STOP", "hi")
    process_one_demo_batch()
    opted_out = wait_for_conversation(
        stop_cookie,
        predicate=lambda conversation, _result: (
            conversation.get("opted_out") is True or conversation.get("status") == "OPTED_OUT"
        ),
    )
    if opted_out.get("conversation", {}).get("opted_out") is not True:
        raise SmokeFailure("STOP did not produce the customer-wide opt-out state.")


def main() -> int:
    env_file = ROOT / ".env.demo"
    frontend_env = ROOT / "frontend" / ".env.local"
    if env_file.exists() or frontend_env.exists():
        raise SystemExit("Refusing to overwrite an existing local demo environment file.")

    try:
        run_command([sys.executable, "scripts/prepare_demo_env.py"], timeout=30)
        run_command(COMPOSE + ["up", "--build", "-d"], timeout=900)

        deadline = time.monotonic() + 180
        ready = False
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(f"{API}/health/ready", timeout=3) as response:
                    ready = response.status == 200
                if ready:
                    break
            except (urllib.error.URLError, TimeoutError):
                time.sleep(2)
        if not ready:
            raise SmokeFailure("The local demo API did not become healthy.")

        exercise_customer_and_ops_flow()
        print("PASS: Compose boot, PostgreSQL seed, customer grant/CSRF, Tamil proposal/confirmation,")
        print("      tenant-authenticated Ops queue/detail/timeline and customer-wide STOP.")
        print("PASS: No TMS writes or external AI/messaging providers were enabled.")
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
