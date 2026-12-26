"""Groq provider implementing the StructuredCompletionProvider protocol.

Uses Groq's fast inference models (e.g. llama-3.1-70b-versatile).
Set `LLM_PROVIDER=groq` and provide a valid API key via `GROQ_API_KEY`
environment variable to activate it.
"""
from __future__ import annotations

import os
from typing import Optional

from groq import Groq


class GroqProvider:
    """StructuredCompletionProvider backed by Groq models."""

    def __init__(self, api_key: Optional[str] = None) -> None:
        self._api_key = api_key or os.environ.get("GROQ_API_KEY")
        if not self._api_key:
            raise RuntimeError("GROQ_API_KEY not configured")
        self._client = Groq(api_key=self._api_key)

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        prompt_version: str,
    ) -> str:
        """Return a JSON string from the Groq model."""
        response = self._client.chat.completions.create(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            model="llama-3.1-70b-versatile",
            temperature=0.0,
            max_tokens=512,
            response_format={"type": "json_object"},
        )
        return response.choices[0].message.content or ""