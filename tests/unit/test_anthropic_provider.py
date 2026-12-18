from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from backend.providers.anthropic_provider import AnthropicProvider
from backend.providers.base import ChatMessage


@pytest.mark.asyncio
async def test_complete_maps_anthropic_message_response_and_system_prompt():
    provider = AnthropicProvider(api_key="test-key")
    response = SimpleNamespace(
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        content=[SimpleNamespace(type="text", text="Hello from Claude")],
        stop_reason="end_turn",
    )
    create = AsyncMock(return_value=response)
    provider.client = SimpleNamespace(
        messages=SimpleNamespace(create=create)
    )

    result = await provider.complete(
        [
            ChatMessage(role="system", content="Be concise."),
            ChatMessage(role="user", content="Say hello."),
        ],
        max_tokens=64,
    )

    create.assert_awaited_once_with(
        model="claude-3-5-haiku-latest",
        messages=[{"role": "user", "content": "Say hello."}],
        max_tokens=64,
        system="Be concise.",
    )
    assert result.content == "Hello from Claude"
    assert result.input_tokens == 10
    assert result.output_tokens == 5
    assert result.finish_reason == "end_turn"
    assert result.cost_usd == pytest.approx(0.000028)


@pytest.mark.asyncio
async def test_stream_yields_text_from_anthropic_async_stream():
    provider = AnthropicProvider(api_key="test-key")

    class FakeStream:
        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, traceback):
            return False

        @property
        def text_stream(self):
            async def generate():
                yield "Hello"
                yield " world"

            return generate()

    stream = FakeStream()
    messages = SimpleNamespace(stream=lambda **kwargs: stream)
    provider.client = SimpleNamespace(messages=messages)

    tokens = [
        token
        async for token in provider.stream(
            [ChatMessage(role="user", content="Say hello.")],
            max_tokens=64,
        )
    ]

    assert tokens == ["Hello", " world"]



@pytest.mark.asyncio
async def test_complete_preserves_request_options_after_rate_limit_retry(monkeypatch):
    from backend.providers import anthropic_provider as provider_module

    class FakeRateLimitError(Exception):
        pass

    monkeypatch.setattr(provider_module, "RateLimitError", FakeRateLimitError)
    sleep = AsyncMock()
    monkeypatch.setattr(provider_module.asyncio, "sleep", sleep)

    provider = AnthropicProvider(api_key="test-key")
    response = SimpleNamespace(
        usage=SimpleNamespace(input_tokens=10, output_tokens=5),
        content=[SimpleNamespace(type="text", text="Recovered")],
        stop_reason="end_turn",
    )
    create = AsyncMock(side_effect=[FakeRateLimitError("rate limited"), response])
    provider.client = SimpleNamespace(
        messages=SimpleNamespace(create=create)
    )

    result = await provider.complete(
        [ChatMessage(role="user", content="Retry safely.")],
        max_tokens=64,
        temperature=0.2,
    )

    assert result.content == "Recovered"
    assert create.await_count == 2
    assert create.await_args_list[0].kwargs == create.await_args_list[1].kwargs
    assert create.await_args_list[0].kwargs["max_tokens"] == 64
    assert create.await_args_list[0].kwargs["temperature"] == 0.2
    sleep.assert_awaited_once()
