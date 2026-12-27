"""Groq provider implementing the structured-completion boundary.

The default model is Groq's currently listed production GPT-OSS 120B model.
Model selection remains configurable so it can be changed after evaluation.
"""

from __future__ import annotations

from typing import Any

from groq import Groq

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


class GroqProvider:
    """StructuredCompletionProvider backed by Groq Chat Completions."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_GROQ_MODEL,
        timeout_seconds: int = 30,
        client: Any | None = None,
    ) -> None:
        if not isinstance(api_key, str) or not api_key.strip():
            raise RuntimeError("GROQ_API_KEY not configured")
        if not isinstance(model, str) or not model.strip():
            raise ValueError("Groq model must be a non-empty string")
        if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, int):
            raise ValueError("timeout_seconds must be an integer")
        if not 5 <= timeout_seconds <= 120:
            raise ValueError("timeout_seconds must be between 5 and 120")

        self.model = model.strip()
        self._client = client or Groq(
            api_key=api_key.strip(),
            timeout=timeout_seconds,
            max_retries=0,
        )

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        prompt_version: str,
    ) -> str:
        """Return a JSON object; the interpreter enforces the extraction schema."""
        response = self._client.chat.completions.create(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            model=self.model,
            max_completion_tokens=1024,
            response_format={"type": "json_object"},
        )
        content = response.choices[0].message.content
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("Groq returned an empty structured response")
        return content.strip()
