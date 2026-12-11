from types import SimpleNamespace

import pytest

from evaluation.model_adapter import EvaluationModelAdapter


class FakeProvider:
    def __init__(self, responses=None):
        self.responses = list(responses or [])
        self.calls = []

    async def complete(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        return SimpleNamespace(content=self.responses.pop(0))

    async def embed(self, texts):
        return [[float(index + 1)] for index, _ in enumerate(texts)]


@pytest.mark.asyncio
async def test_adapter_extracts_claims_from_json_response():
    provider = FakeProvider(['{"claims":["First claim.","Second claim."]}'])
    adapter = EvaluationModelAdapter(provider)

    assert await adapter.extract_claims("Two factual statements.") == [
        "First claim.",
        "Second claim.",
    ]
    assert provider.calls[0][1] == {"temperature": 0}


@pytest.mark.asyncio
async def test_adapter_normalizes_claim_verdict():
    provider = FakeProvider(['{"verdict":"PARTIAL"}'])
    adapter = EvaluationModelAdapter(provider)

    assert await adapter.check_claim("A claim", "Some context") == "partial"


@pytest.mark.asyncio
async def test_adapter_accepts_fenced_question_json_and_caps_count():
    provider = FakeProvider([chr(96) * 3 + 'json\n{"questions":["Q1","Q2","Q3"]}\n' + chr(96) * 3])
    adapter = EvaluationModelAdapter(provider)

    assert await adapter.generate_questions("An answer", count=2) == ["Q1", "Q2"]


@pytest.mark.asyncio
async def test_adapter_uses_provider_embeddings():
    provider = FakeProvider()
    adapter = EvaluationModelAdapter(provider)

    assert await adapter.embed(["query", "question"]) == [[1.0], [2.0]]


@pytest.mark.asyncio
async def test_adapter_rejects_invalid_verdicts():
    provider = FakeProvider(['{"verdict":"maybe"}'])
    adapter = EvaluationModelAdapter(provider)

    with pytest.raises(ValueError, match="invalid verdict"):
        await adapter.check_claim("A claim", "Some context")


@pytest.mark.asyncio
async def test_adapter_checks_multiple_claims():
    provider = FakeProvider([
        '{"verdict":"yes"}',
        '{"verdict":"no"}',
    ])
    adapter = EvaluationModelAdapter(provider)

    assert await adapter.check_claims(["Supported", "Unsupported"], "Evidence") == [
        "yes",
        "no",
    ]
