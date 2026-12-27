"""Provider-adapter contract tests. These tests never make network requests."""

from types import SimpleNamespace

import pytest
from app.integrations.llm.gemini_provider import (
    DEFAULT_GEMINI_MODEL,
    GeminiProvider,
)
from app.integrations.llm.groq_provider import DEFAULT_GROQ_MODEL, GroqProvider


class FakeInteractions:
    def __init__(self, output: str) -> None:
        self.output = output
        self.call: dict[str, object] | None = None

    def create(self, **kwargs: object) -> SimpleNamespace:
        self.call = kwargs
        return SimpleNamespace(output_text=self.output)


class FakeGroqCompletions:
    def __init__(self, output: str) -> None:
        self.output = output
        self.call: dict[str, object] | None = None

    def create(self, **kwargs: object) -> SimpleNamespace:
        self.call = kwargs
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=self.output),
                )
            ]
        )


def test_gemini_uses_interactions_api_system_instruction_and_schema() -> None:
    interactions = FakeInteractions('{"intent":"OTHER"}')
    provider = GeminiProvider(
        "synthetic-test-key", client=SimpleNamespace(interactions=interactions)
    )

    result = provider.complete_json(
        system_prompt="trusted system instructions",
        user_prompt='{"customer_text_redacted":"synthetic test"}',
        prompt_version="test-v1",
    )

    assert result == '{"intent":"OTHER"}'
    assert interactions.call is not None
    assert interactions.call["model"] == DEFAULT_GEMINI_MODEL
    assert interactions.call["system_instruction"] == "trusted system instructions"
    assert interactions.call["input"] == '{"customer_text_redacted":"synthetic test"}'
    response_schema = interactions.call["response_format"]
    assert response_schema["type"] == "object"
    assert "properties" in response_schema
    assert interactions.call["generation_config"]["thinking_level"] == "low"
    assert interactions.call["store"] is False


def test_gemini_rejects_missing_key_and_empty_response() -> None:
    with pytest.raises(RuntimeError, match="GEMINI_API_KEY"):
        GeminiProvider("")

    interactions = FakeInteractions("")
    provider = GeminiProvider(
        "synthetic-test-key", client=SimpleNamespace(interactions=interactions)
    )
    with pytest.raises(RuntimeError, match="empty structured response"):
        provider.complete_json(system_prompt="system", user_prompt="synthetic", prompt_version="v1")


def test_groq_uses_active_model_and_json_object_mode() -> None:
    completions = FakeGroqCompletions('{"intent":"OTHER"}')
    client = SimpleNamespace(
        chat=SimpleNamespace(completions=completions),
    )
    provider = GroqProvider("synthetic-test-key", client=client)

    result = provider.complete_json(
        system_prompt="trusted system instructions",
        user_prompt='{"customer_text_redacted":"synthetic test"}',
        prompt_version="test-v1",
    )

    assert result == '{"intent":"OTHER"}'
    assert completions.call is not None
    assert completions.call["model"] == DEFAULT_GROQ_MODEL
    assert completions.call["max_completion_tokens"] == 1024
    assert completions.call["response_format"] == {"type": "json_object"}
    assert completions.call["messages"][0]["role"] == "system"
    assert completions.call["messages"][1]["role"] == "user"


def test_groq_rejects_missing_key_and_empty_response() -> None:
    with pytest.raises(RuntimeError, match="GROQ_API_KEY"):
        GroqProvider("")

    completions = FakeGroqCompletions("")
    provider = GroqProvider(
        "synthetic-test-key",
        client=SimpleNamespace(chat=SimpleNamespace(completions=completions)),
    )
    with pytest.raises(RuntimeError, match="empty structured response"):
        provider.complete_json(system_prompt="system", user_prompt="synthetic", prompt_version="v1")
