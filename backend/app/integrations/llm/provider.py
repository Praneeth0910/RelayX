"""HTTP structured completion provider implementing StructuredCompletionProvider."""

from __future__ import annotations

import httpx
from pydantic import SecretStr

from app.integrations.llm.client import LLMNotConfigured


class HttpStructuredCompletionProvider:
    """Calls an OpenAI-compatible chat-completions endpoint for JSON extraction."""

    def __init__(
        self,
        *,
        api_key: SecretStr | None,
        model: str,
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 15.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if api_key is None or not api_key.get_secret_value().strip():
            raise LLMNotConfigured("LLM_API_KEY is not configured")
        self._api_key = api_key
        self._model = model
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout_seconds
        self._transport = transport

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        prompt_version: str,
    ) -> str:
        with httpx.Client(
            base_url=self._base_url,
            headers={"Authorization": f"Bearer {self._api_key.get_secret_value()}"},
            timeout=self._timeout,
            transport=self._transport,
        ) as client:
            resp = client.post(
                "/chat/completions",
                json={
                    "model": self._model,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            return str(data["choices"][0]["message"]["content"])
