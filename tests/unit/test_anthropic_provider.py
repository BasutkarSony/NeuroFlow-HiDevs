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
