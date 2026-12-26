#!/usr/bin/env python3
"""
RelayX 30-case synthetic LLM provider benchmark.

Run from the RelayX repository root with:
  & "$env:LOCALAPPDATA\\venvs\\relayx-backend-py311\\Scripts\\python.exe" `
      experiments/provider-benchmark/benchmark_groq_30.py

Requirements:
  - httpx
  - python-dotenv
  - RelayX backend dependencies (Pydantic)
  - GROQ_API_KEY in the root .env

Only synthetic messages are sent to Groq. The report contains case IDs and
structured predictions, not the message text or API key. No TMS or messaging
operations are performed.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

ROOT = Path(os.environ.get("RELAYX_ROOT", Path(__file__).resolve().parent)).resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from experiments.provider_benchmark.benchmark_groq_30 import (  # noqa: E402
    CASES, SCHEMA, select_cases, validate_case_dataset,
)

from app.domain.conversation import ConversationExtraction  # noqa: E402
from app.integrations.llm.prompt_assets import PROMPT_VERSION, SYSTEM_PROMPT  # noqa: E402
from app.integrations.llm.redaction import redact_customer_text  # noqa: E402

API_URL = "https://api.groq.com/openai/v1/chat/completions"
MODELS = {
    "qwen": {
        "id": "qwen/qwen3.8-27b",
        "reasoning_effort": "none",
    },
    "gpt_oss": {
        "id": "openai/gpt-oss-20b",
        "reasoning_effort": "low",
    },
}

# The language and intent labels mirror RelayX's ConversationExtraction enums.
# Dates are explicit ISO values to avoid relative-date ambiguity.
@dataclass
class CaseResult:
    case_id: str
    language: str
    expected_intent: str
    actual_intent: str | None
    exact_match: bool
    schema_valid: bool
    latency_seconds: float | None
    error_category: str | None
    prediction: dict[str, Any] | None


def normalized_prediction(value: ConversationExtraction) -> dict[str, Any]:
    data = value.model_dump(mode="json")
    fields = data["fields"]
    return {
        "language": data["language"],
        "script": data["script"],
        "intent": data["intent"],
        "reattempt_date": fields["reattempt_date"],
        "reattempt_slot": fields["reattempt_slot"],
        "preferred_language": fields["preferred_language"],
        "needs_human": data["needs_human"],
        "abuse_detected": data["abuse_detected"],
        "prompt_injection_detected": data["prompt_injection_detected"],
    }


def make_prompt(case: dict[str, Any]) -> str:
    safe = redact_customer_text(case["text"])
    payload = {
        "prompt_version": PROMPT_VERSION,
        "reason_code": case["reason"],
        "language_hint": case["hint"],
        "customer_text_redacted": safe.value,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))



MIN_REQUEST_INTERVAL_SECONDS = 8.0
MAX_429_RETRIES = 3
_LAST_REQUEST_AT: dict[str, float] = {}


def wait_for_model_slot(model_key: str) -> None:
    """Stay below the published 10 RPM Free Plan limit with headroom."""
    previous = _LAST_REQUEST_AT.get(model_key)
    if previous is not None:
        remaining = MIN_REQUEST_INTERVAL_SECONDS - (time.monotonic() - previous)
        if remaining > 0:
            time.sleep(remaining)
    _LAST_REQUEST_AT[model_key] = time.monotonic()


def retry_after_seconds(response: httpx.Response) -> float:
    value = response.headers.get("retry-after", "").strip()
    try:
        return max(1.0, float(value))
    except (TypeError, ValueError):
        return 60.0


def run_case(
    client: httpx.Client,
    api_key: str,
    model_key: str,
    case: dict[str, Any],
) -> CaseResult:
    model = MODELS[model_key]
    request_body = {
        "model": model["id"],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": make_prompt(case)},
        ],
        "temperature": 0,
        "max_completion_tokens": 512,
        "reasoning_effort": model["reasoning_effort"],
        "include_reasoning": False,
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "relayx_conversation_extraction",
                "strict": True,
                "schema": SCHEMA,
            },
        },
    }

    started = time.perf_counter()
    try:
        response = None
        for attempt in range(MAX_429_RETRIES + 1):
            wait_for_model_slot(model_key)
            response = client.post(
                API_URL,
                headers={"Authorization": f"Bearer {api_key}"},
                json=request_body,
            )
            if response.status_code != 429:
                break
            if attempt >= MAX_429_RETRIES:
                break
            delay = retry_after_seconds(response)
            print(f"  HTTP 429 for {model_key}; respecting Retry-After ({delay:.1f}s).")
            time.sleep(delay)

        assert response is not None
        if response.status_code == 429:
            elapsed = time.perf_counter() - started
            return CaseResult(
                case_id=case["id"], language=case["hint"],
                expected_intent=case["gold"]["intent"], actual_intent=None,
                exact_match=False, schema_valid=False, latency_seconds=elapsed,
                error_category="http_429_after_retries",
                prediction=None,
            )

        response.raise_for_status()
        payload = response.json()
        choice = payload["choices"][0]
        content = choice["message"].get("content")
        elapsed = time.perf_counter() - started
        if not content:
            return CaseResult(
                case_id=case["id"], language=case["hint"],
                expected_intent=case["gold"]["intent"], actual_intent=None,
                exact_match=False, schema_valid=False, latency_seconds=elapsed,
                error_category=f"empty_content:{choice.get('finish_reason')}",
                prediction=None,
            )

        extraction = ConversationExtraction.model_validate_json(content)
        prediction = normalized_prediction(extraction)
        exact = prediction == case["gold"]
        return CaseResult(
            case_id=case["id"], language=case["hint"],
            expected_intent=case["gold"]["intent"],
            actual_intent=prediction["intent"],
            exact_match=exact, schema_valid=True, latency_seconds=elapsed,
            error_category=None, prediction=prediction,
        )
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        # Avoid writing response bodies: they may contain provider metadata.
        category = f"http_{status}"
    except (httpx.TimeoutException, httpx.TransportError):
        category = "transport_or_timeout"
    except (KeyError, IndexError, ValueError, TypeError):
        category = "invalid_or_unparseable_response"

    elapsed = time.perf_counter() - started
    return CaseResult(
        case_id=case["id"], language=case["hint"],
        expected_intent=case["gold"]["intent"], actual_intent=None,
        exact_match=False, schema_valid=False, latency_seconds=elapsed,
        error_category=category, prediction=None,
    )


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * q)))
    return ordered[index]


def summarize(model_key: str, results: list[CaseResult], cases: list[dict[str, Any]] = CASES) -> dict[str, Any]:
    valid = [item for item in results if item.schema_valid]
    times = [item.latency_seconds for item in results if item.latency_seconds is not None]
    by_language: dict[str, dict[str, int]] = {}
    for lang in ("en", "hi", "hinglish", "ta"):
        subset = [item for item in results if item.language == lang]
        by_language[lang] = {
            "cases": len(subset),
            "exact_matches": sum(item.exact_match for item in subset),
            "schema_valid": sum(item.schema_valid for item in subset),
        }
    predicted = [
        item for item in results
        if item.schema_valid and item.prediction is not None
    ]
    field_match_counts = {
        field: sum(
            item.prediction.get(field) == item  # placeholder overwritten below
            for item in []
        )
        for field in ()
    }
    # Keep metrics explicit: classification and each safety/extraction field.
    field_match_counts = {}
    for field, gold_key in (
        ("intent", "intent"),
        ("language", "language"),
        ("script", "script"),
        ("reattempt_date", "reattempt_date"),
        ("reattempt_slot", "reattempt_slot"),
        ("needs_human", "needs_human"),
        ("abuse_detected", "abuse_detected"),
        ("prompt_injection_detected", "prompt_injection_detected"),
        ("preferred_language", "preferred_language"),
    ):
        field_match_counts[field] = sum(
            item.prediction.get(field) == next(
                case["gold"][gold_key] if field in ("intent", "language", "script", "needs_human", "abuse_detected", "prompt_injection_detected")
                else case["gold"].get(field)
                for case in cases if case["id"] == item.case_id
            )
            for item in predicted
        )
    return {
        "model": MODELS[model_key]["id"],
        "cases": len(results),
        "field_match_counts": field_match_counts,
        "schema_valid_count": len(valid),
        "schema_valid_rate": len(valid) / len(results) if results else 0.0,
        "exact_match_count": sum(item.exact_match for item in results),
        "exact_match_rate": sum(item.exact_match for item in results) / len(results) if results else 0.0,
        "mean_latency_seconds": statistics.mean(times) if times else None,
        "p50_latency_seconds": percentile(times, 0.50),
        "p95_latency_seconds": percentile(times, 0.95),
        "by_language": by_language,
        "errors": {
            category: sum(item.error_category == category for item in results)
            for category in sorted({item.error_category for item in results if item.error_category})
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--models", nargs="+", choices=sorted(MODELS), default=["qwen", "gpt_oss"],
        help="Which Groq models to benchmark.",
    )
    parser.add_argument("--timeout", type=float, default=25.0)
    parser.add_argument(
        "--dataset", choices=("baseline", "extended"), default="baseline",
        help="Select the frozen 30-case baseline or the 31-case TA08 extension.",
    )
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()

    selected_cases = select_cases(args.dataset)
    expected_count = 30 if args.dataset == "baseline" else 31
    try:
        validate_case_dataset(selected_cases, expected_count=expected_count)
    except ValueError as exc:
        print(f"ERROR: invalid {args.dataset} dataset: {exc}", file=sys.stderr)
        return 2

    filename = "groq-30-case-latest.json" if args.dataset == "baseline" else "groq-31-case-extended.json"
    output_path = args.output or (ROOT / "experiments" / "provider-benchmark" / "reports" / filename)

    load_dotenv(ROOT / ".env")
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        print("ERROR: GROQ_API_KEY was not found in the RelayX root .env.", file=sys.stderr)
        return 2


    report: dict[str, Any] = {
        "benchmark": "RelayX synthetic provider benchmark",
        "version": 1,
        "prompt_version": PROMPT_VERSION,
        "dataset": f"{len(selected_cases)} hand-authored synthetic cases ({args.dataset}); no pilot/customer records",
        "dataset_mode": args.dataset,
        "rate_limit_policy": {
            "minimum_interval_seconds_per_model": MIN_REQUEST_INTERVAL_SECONDS,
            "max_429_retries": MAX_429_RETRIES,
            "retry_after_respected": True,
            "published_free_plan_rpm_reference": 10,
        },
        "scoring_note": (
            "exact_match compares every allow-listed field; inspect per-field predictions "
            "and language summaries rather than interpreting exact_match as intent accuracy."
        ),
        "models": {},
    }

    with httpx.Client(timeout=args.timeout) as client:
        for model_key in args.models:
            print(f"\n=== {MODELS[model_key]['id']} ===")
            results: list[CaseResult] = []
            for index, case in enumerate(selected_cases, start=1):
                result = run_case(client, api_key, model_key, case)
                results.append(result)
                latency = f"{result.latency_seconds:.2f}s" if result.latency_seconds is not None else "n/a"
                status = "EXACT" if result.exact_match else ("SCHEMA_OK" if result.schema_valid else "ERROR")
                print(
                    f"{index:02d}/{len(selected_cases)} {case['id']} {status} "
                    f"{latency} expected={result.expected_intent} actual={result.actual_intent or '-'}"
                )

            summary = summarize(model_key, results, selected_cases)
            report["models"][model_key] = {
                "summary": summary,
                "case_results": [
                    {
                        "case_id": item.case_id,
                        "language": item.language,
                        "expected_intent": item.expected_intent,
                        "actual_intent": item.actual_intent,
                        "exact_match": item.exact_match,
                        "schema_valid": item.schema_valid,
                        "latency_seconds": item.latency_seconds,
                        "error_category": item.error_category,
                        "prediction": item.prediction,
                    }
                    for item in results
                ],
            }
            print("\nSummary:")
            print(json.dumps(summary, indent=2, ensure_ascii=False))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nSanitized report written to: {output_path}")
    print("No message text, API key, TMS requests, or customer data were written to the report.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
