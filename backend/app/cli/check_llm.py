"""Make one bounded LLM connectivity check using synthetic text only.

This command requires LLM_ENABLED=true and sends no customer transcript, PII,
shipment identifier, address, phone number or AWB to the selected provider.
"""

from __future__ import annotations

import sys

from app.core.config import get_settings
from app.domain.conversation import NdrReasonCode, SupportedLanguage
from app.integrations.llm.redaction import redact_customer_text
from app.workers.entrypoints import build_interpreter


def main() -> int:
    settings = get_settings()
    if not settings.llm_enabled:
        print("LLM provider check skipped: LLM_ENABLED is false.", file=sys.stderr)
        return 2

    try:
        interpreter = build_interpreter(settings)
        extraction = interpreter.interpret(
            customer_text=redact_customer_text(
                "Hello, I can receive my parcel tomorrow afternoon."
            ),
            reason_code=NdrReasonCode.CUSTOMER_NOT_REACHABLE,
            language_hint=SupportedLanguage.ENGLISH,
        )
    except Exception as exc:
        # Provider SDK exceptions can carry request metadata. Keep the CLI output
        # to the exception class; never print credentials or provider payloads.
        print(
            f"LLM provider check failed ({type(exc).__name__}); "
            "check provider key, model access, quota and network configuration.",
            file=sys.stderr,
        )
        return 1

    model = settings.llm_model or (
        "gemini-helium" if settings.llm_provider == "gemini" else "openai/gpt-oss-120b"
    )
    print("LLM provider connectivity: PASS")
    print(f"Provider: {settings.llm_provider}")
    print(f"Model: {model}")
    print(f"Structured response: PASS ({extraction.language.value}/{extraction.intent.value})")
    print("Input: fixed synthetic health-check text only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
