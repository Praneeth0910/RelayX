"""Provider-neutral structured LLM interpreter with no implicit network client."""

from __future__ import annotations

import json
from typing import Protocol

from pydantic import ValidationError

from app.domain.conversation import (
    ConversationExtraction,
    NdrReasonCode,
    SupportedLanguage,
)
from app.integrations.llm.prompt_assets import PROMPT_VERSION, SYSTEM_PROMPT
from app.integrations.llm.redaction import RedactedText, is_redacted_text


class LLMNotConfigured(RuntimeError):
    """No provider has been explicitly injected into the interpreter."""


class InvalidLLMOutput(ValueError):
    """The provider returned output that violates the structured schema."""


class StructuredCompletionProvider(Protocol):
    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        prompt_version: str,
    ) -> str:
        """Return a JSON string; implementations own provider-specific I/O."""


class ConversationInterpreter:
    """Validate provider output; never expose a TMS or messaging tool to the model."""

    def __init__(self, provider: StructuredCompletionProvider | None = None) -> None:
        self._provider = provider

    def interpret(
        self,
        *,
        customer_text: RedactedText,
        reason_code: NdrReasonCode,
        language_hint: SupportedLanguage | None,
    ) -> ConversationExtraction:
        if self._provider is None:
            raise LLMNotConfigured("no approved LLM provider is configured")
        if not is_redacted_text(customer_text):
            raise TypeError(
                "customer_text must be created by the trusted PII redaction boundary function"
            )

        prompt_payload = {
            "prompt_version": PROMPT_VERSION,
            "reason_code": reason_code.value,
            "language_hint": language_hint.value if language_hint else None,
            "customer_text_redacted": customer_text.value,
        }
        user_prompt = json.dumps(prompt_payload, ensure_ascii=False, separators=(",", ":"))
        try:
            raw = self._provider.complete_json(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                prompt_version=PROMPT_VERSION,
            )
            extraction = ConversationExtraction.model_validate_json(raw)
        except (ValidationError, ValueError, TypeError) as exc:
            raise InvalidLLMOutput("structured conversation output was invalid") from exc
        return extraction
