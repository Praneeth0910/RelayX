"""Tests for the provider-neutral structured LLM boundary."""

import json

import pytest

from app.domain.conversation import ConversationExtraction, NdrReasonCode, SupportedLanguage
from app.integrations.llm.client import (
    ConversationInterpreter,
    InvalidLLMOutput,
    LLMNotConfigured,
)
from app.integrations.llm.prompt_assets import PROMPT_VERSION, SYSTEM_PROMPT
from app.integrations.llm.redaction import (
    RedactedText,
    is_redacted_text,
    redact_customer_text,
)
from pydantic import ValidationError


class FakeProvider:
    def __init__(self, response: str) -> None:
        self.response = response
        self.calls = []

    def complete_json(self, *, system_prompt: str, user_prompt: str, prompt_version: str) -> str:
        self.calls.append((system_prompt, user_prompt, prompt_version))
        return self.response


VALID_RESPONSE = json.dumps(
    {
        "language": "ta",
        "script": "TAMIL",
        "intent": "REATTEMPT_REQUEST",
        "confidence": 0.92,
        "fields": {"reattempt_date": "2026-12-26", "reattempt_slot": "afternoon"},
        "needs_human": False,
        "abuse_detected": False,
        "prompt_injection_detected": False,
    }
)


def test_redactor_masks_known_name_address_phone_awb_email_and_payment_url() -> None:
    raw = "Ravi at 12 Main Road called 9876543210, AWB 123456789012, ravi@example.com https://pay.test/x"
    safe = redact_customer_text(
        raw,
        sensitive_values=("Ravi", "12 Main Road", "123456789012", "https://pay.test/x"),
    )
    assert safe.replacements >= 6
    assert "Ravi" not in safe.value
    assert "Main Road" not in safe.value
    assert "9876543210" not in safe.value
    assert "123456789012" not in safe.value
    assert "ravi@example.com" not in safe.value
    assert "https://pay.test/x" not in safe.value


def test_redactor_masks_common_introduced_name_and_address_patterns() -> None:
    safe = redact_customer_text("My name is Ravi. My address is 12 Main Road, Chennai.")
    assert "Ravi" not in safe.value
    assert "12 Main Road, Chennai" not in safe.value


def test_redactor_masks_unlabelled_address_pincode_and_mixed_tamil_english() -> None:
    raw = (
        "Delivery to 12 Main Road, Chennai 600001; "
        "வீடு 14, ராஜாஜி தெரு, சென்னை 600001. "
        "Please call 9876543210."
    )
    safe = redact_customer_text(raw)
    assert "Main Road" not in safe.value
    assert "ராஜாஜி" not in safe.value
    assert "600001" not in safe.value
    assert "9876543210" not in safe.value


def test_redacted_text_provenance_cannot_be_forged_with_public_constructor() -> None:
    with pytest.raises(TypeError, match="redact_customer_text"):
        RedactedText("Call me at 9876543210", replacements=0)

    safe = redact_customer_text("Please reschedule my delivery.")
    assert is_redacted_text(safe)
    assert not is_redacted_text("Please reschedule my delivery.")


def test_interpreter_requires_explicitly_injected_provider() -> None:
    interpreter = ConversationInterpreter()
    with pytest.raises(LLMNotConfigured):
        interpreter.interpret(
            customer_text=redact_customer_text("நாளை வரலாமா?"),
            reason_code=NdrReasonCode.FUTURE_DELIVERY_REQUESTED,
            language_hint=SupportedLanguage.TAMIL,
        )


def test_interpreter_accepts_only_redacted_text_marker() -> None:
    provider = FakeProvider(VALID_RESPONSE)
    interpreter = ConversationInterpreter(provider)
    with pytest.raises(TypeError, match="redaction boundary"):
        interpreter.interpret(
            customer_text="raw text",  # type: ignore[arg-type]
            reason_code=NdrReasonCode.FUTURE_DELIVERY_REQUESTED,
            language_hint=SupportedLanguage.TAMIL,
        )


def test_interpreter_validates_provider_json_and_returns_schema() -> None:
    provider = FakeProvider(VALID_RESPONSE)
    interpreter = ConversationInterpreter(provider)
    result = interpreter.interpret(
        customer_text=redact_customer_text("நாளை வரலாமா?"),
        reason_code=NdrReasonCode.FUTURE_DELIVERY_REQUESTED,
        language_hint=SupportedLanguage.TAMIL,
    )
    assert isinstance(result, ConversationExtraction)
    assert result.language is SupportedLanguage.TAMIL
    assert provider.calls[0][2] == PROMPT_VERSION
    assert "authorize actions" in SYSTEM_PROMPT


def test_interpreter_rejects_invalid_provider_json() -> None:
    interpreter = ConversationInterpreter(FakeProvider('{"intent":"TMS_WRITE"}'))
    with pytest.raises(InvalidLLMOutput):
        interpreter.interpret(
            customer_text=redact_customer_text("please reschedule"),
            reason_code=NdrReasonCode.FUTURE_DELIVERY_REQUESTED,
            language_hint=SupportedLanguage.ENGLISH,
        )


def test_prompt_payload_contains_no_known_pii() -> None:
    provider = FakeProvider(VALID_RESPONSE)
    safe = redact_customer_text(
        "My name is Ravi. My address is 12 Main Road, Chennai. Call 9876543210",
        sensitive_values=("Ravi", "12 Main Road, Chennai"),
    )
    ConversationInterpreter(provider).interpret(
        customer_text=safe,
        reason_code=NdrReasonCode.FUTURE_DELIVERY_REQUESTED,
        language_hint=SupportedLanguage.ENGLISH,
    )
    prompt = provider.calls[0][1]
    assert "Ravi" not in prompt
    assert "Main Road" not in prompt
    assert "9876543210" not in prompt


def test_external_extraction_schema_rejects_sensitive_address_fields() -> None:
    with pytest.raises(ValidationError):
        ConversationExtraction.model_validate(
            {
                "language": "en",
                "script": "LATIN",
                "intent": "ADDRESS_CORRECTION",
                "confidence": 0.95,
                "fields": {
                    "address_line1": "12 Main Road",
                    "landmark": "Near temple",
                    "city": "Chennai",
                    "pincode": "600001",
                },
            }
        )
