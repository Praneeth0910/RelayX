"""Gemini provider implementing the StructuredCompletionProvider protocol.

Uses Google's Gemini flash-lite model via the `google-generativeai` package.
Set `LLM_PROVIDER=gemini` and provide a valid API key via `GEMINI_API_KEY`
environment variable to activate it.
"""

from __future__ import annotations

import os

import google.generativeai as genai


class GeminiProvider:
    """StructuredCompletionProvider backed by Gemini 1.5 Flash Lite."""

    def __init__(self, api_key: str | None = None) -> None:
        self._api_key = api_key or os.environ.get("GEMINI_API_KEY")
        if not self._api_key:
            raise RuntimeError("GEMINI_API_KEY not configured")
        genai.configure(api_key=self._api_key)
        self._model = genai.GenerativeModel("gemini-1.5-flash-lite")

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        prompt_version: str,
    ) -> str:
        """Return a JSON string from the Gemini model."""
        # The model is called with the system prompt as context and the user prompt.
        # We ask for a single JSON block in the response.
        response = self._model.generate_content(
            [system_prompt, user_prompt],
            generation_config={
                "temperature": 0.0,
                "max_output_tokens": 512,
                "response_mime_type": "application/json",
            },
        )
        # The model may return a JSON string directly or wrapped in a code block.
        text = response.text.strip()
        if text.startswith("```"):
            # Strip fenced code block
            text = text.strip("`")
            # Remove language identifier if present
            lines = text.split("\n")
            if lines and lines[0].lower().startswith("json"):
                lines = lines[1:]
            text = "\n".join(lines).strip()
        return text
