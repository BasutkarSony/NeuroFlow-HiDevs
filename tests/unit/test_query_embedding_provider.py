from types import SimpleNamespace

import pytest

from backend.api import query as query_api
from backend.security.auth import ClientProfile


class FakeDatabase:
    async def fetchrow(self, sql, *args):
        return {"id": "11111111-1111-4111-8111-111111111111"}


@pytest.mark.asyncio
async def test_query_passes_configured_provider_to_retrieval_pipeline(monkeypatch):
    provider = object()
    captured = {}

    async def allow_query(_query, _provider):
        assert _provider is provider
        return False

    class FakeRetrievalPipeline:
        def __init__(self, **kwargs):
            captured.update(kwargs)

        async def retrieve(self, query, k):
            return {"context": "", "chunks_used": [], "sources": []}

    class FakeGenerator:
        def __init__(self, provider, db):
            captured["generation_provider"] = provider

        async def generate(self, query, context_result, run_id):
            return {"run_id": run_id, "generation": "", "citations": []}

    monkeypatch.setattr(query_api, "_get_provider", lambda: provider)
    monkeypatch.setattr(query_api, "classify_prompt_injection", allow_query)
    monkeypatch.setattr(
        query_api,
        "db_pool",
        SimpleNamespace(get_pool=lambda: FakeDatabase()),
    )
    monkeypatch.setattr(query_api, "RetrievalPipeline", FakeRetrievalPipeline)
    monkeypatch.setattr(query_api, "RAGGenerator", FakeGenerator)

    result = await query_api.query(
        query_api.QueryRequest(query="Explain hybrid retrieval."),
        current_user=ClientProfile(client_id="test-client", scopes=["query"]),
    )

    assert result["run_id"] == "11111111-1111-4111-8111-111111111111"
    assert captured["embedding_provider"] is provider
    assert captured["generation_provider"] is provider
    assert captured["client_id"] == "test-client"
