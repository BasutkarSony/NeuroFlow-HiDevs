from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.api import query as query_api
from backend.security.auth import ClientProfile


class FakeDatabase:
    def __init__(self):
        self.executed = []
        self.created_run = False

    async def fetchrow(self, sql, *args):
        self.created_run = True
        return {"id": "11111111-1111-4111-8111-111111111111"}

    async def execute(self, sql, *args):
        self.executed.append((sql, args))


class FakeRetrieval:
    def __init__(self, **kwargs):
        self.client_id = kwargs["client_id"]

    async def retrieve(self, query, k):
        return {
            "context": "Relevant context",
            "chunks_used": [{"id": "chunk-1"}],
            "sources": [{"document_id": "doc-1"}],
        }


@pytest.fixture
def query_dependencies(monkeypatch):
    db = FakeDatabase()
    monkeypatch.setattr(
        query_api,
        "db_pool",
        SimpleNamespace(get_pool=lambda: db),
    )
    monkeypatch.setattr(query_api, "_get_provider", lambda: object())

    async def allow_prompt(_query, _provider):
        return False

    monkeypatch.setattr(query_api, "classify_prompt_injection", allow_prompt)
    monkeypatch.setattr(query_api, "RetrievalPipeline", FakeRetrieval)
    return db


@pytest.mark.asyncio
async def test_non_streaming_query_returns_generation_and_citations(
    query_dependencies,
    monkeypatch,
):
    db = query_dependencies

    class FakeGenerator:
        def __init__(self, provider, db):
            assert db is not None

        async def generate(self, query, context_result, run_id):
            assert query == "What does the document say?"
            assert run_id == "11111111-1111-4111-8111-111111111111"
            assert context_result["chunks_used"]
            return {
                "run_id": run_id,
                "generation": "The answer is supported. [Source 1]",
                "citations": [{"source": 1, "chunk_id": "chunk-1"}],
                "input_tokens": 12,
                "output_tokens": 8,
                "latency_ms": 42,
            }

    monkeypatch.setattr(query_api, "RAGGenerator", FakeGenerator)

    result = await query_api.query(
        query_api.QueryRequest(
            query="What does the document say?",
            stream=False,
        ),
        current_user=ClientProfile(client_id="tenant-a", scopes=["query"]),
    )

    assert result["generation"] == "The answer is supported. [Source 1]"
    assert result["citations"] == [{"source": 1, "chunk_id": "chunk-1"}]
    assert result["retrieved_chunk_count"] == 1
    assert result["sources"] == [{"document_id": "doc-1"}]
    assert db.created_run is True
    assert db.executed == []


@pytest.mark.asyncio
async def test_non_streaming_generation_failure_marks_run_failed(
    query_dependencies,
    monkeypatch,
):
    db = query_dependencies

    class FailingGenerator:
        def __init__(self, provider, db):
            pass

        async def generate(self, query, context_result, run_id):
            raise RuntimeError("provider internals must not be exposed")

    monkeypatch.setattr(query_api, "RAGGenerator", FailingGenerator)

    with pytest.raises(HTTPException) as exc_info:
        await query_api.query(
            query_api.QueryRequest(query="Summarize this document."),
            current_user=ClientProfile(client_id="tenant-a", scopes=["query"]),
        )

    assert exc_info.value.status_code == 502
    assert exc_info.value.detail["error"] == "generation_failed"
    assert "provider internals" not in str(exc_info.value.detail)
    assert db.executed
    assert "status = 'failed'" in db.executed[0][0]
    assert "client_id = $2" in db.executed[0][0]
    assert db.executed[0][1] == (
        "11111111-1111-4111-8111-111111111111",
        "tenant-a",
    )


@pytest.mark.asyncio
async def test_stream_failure_is_sanitized_and_marks_run_failed(monkeypatch):
    db = FakeDatabase()
    queue = __import__("asyncio").Queue()

    monkeypatch.setattr(query_api, "_provider", None)

    await query_api._run_stream(
        "11111111-1111-4111-8111-111111111111",
        "Summarize this document.",
        {"context": "", "chunks_used": [], "sources": []},
        queue,
        db,
        "tenant-a",
    )

    events = [await queue.get(), await queue.get(), await queue.get()]
    assert events[-2] == {
        "type": "error",
        "message": "The query could not be completed. Please retry.",
    }
    assert events[-1] == {
        "type": "done",
        "run_id": "11111111-1111-4111-8111-111111111111",
    }
    assert db.executed
    assert "client_id = $2" in db.executed[0][0]
    assert db.executed[0][1] == (
        "11111111-1111-4111-8111-111111111111",
        "tenant-a",
    )
