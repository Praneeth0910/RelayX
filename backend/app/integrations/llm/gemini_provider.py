"""Gemini provider implementing the structured-completion boundary.

Uses the current Google GenAI SDK and Interactions API. The provider is only
constructed by the explicit LLM-enabled runtime composition; the local judge
demo intentionally injects no provider.
"""

from __future__ import annotations

from typing import Any

DEFAULT_GEMINI_MODEL = "gemini-helium"


class GeminiProvider:
    """StructuredCompletionProvider backed by Gemini Helium by default."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_GEMINI_MODEL,
        timeout_seconds: int = 30,
        client: Any | None = None,
    ) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise RuntimeError("GEMINI_API_KEY not configured")
        if not isinstance(model, str) or not model.strip():
            raise ValueError("Gemini model must be a non-empty string")
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int):
            raise ValueError("timeout_seconds must be an integer")
        if not 5 <= timeout_seconds <= 120:
            raise ValueError("timeout_seconds must be between 5 and 120")

        self.model = model.strip()
        if client is None:
            from google import genai
            from google.genai import types

            client = genai.Client(
                api_key=api_key.strip(),
                http_options=types.HttpOptions(
                    api_version="v1beta",
                    timeout=timeout_seconds * 1000,
                ),
            )
        self._client = client

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        prompt_version: str,
    ) -> str:
        """Return schema-constrained JSON; caller validates it again with Pydantic."""
        from app.domain.conversation import ConversationExtraction

        interaction = self._client.interactions.create(
            model=self.model,
            system_instruction=system_prompt,
            input=user_prompt,
            response_format=ConversationExtraction.model_json_schema(),
            generation_config={
                "max_output_tokens": 1024,
                "thinking_level": "low",
            },
            store=False,
        )
        output = getattr(interaction, "output_text", None)
        if not isinstance(output, str) or not output.strip():
            raise RuntimeError("Gemini returned an empty structured response")
        return output.strip()
