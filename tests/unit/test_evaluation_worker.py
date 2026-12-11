import pytest

from pipelines.ingestion import worker


class FakeDB:
    def __init__(self):
        self.calls = []
        self.row = {
            "id": "11111111-1111-4111-8111-111111111111",
            "query": "What is RAG?",
            "generation": "RAG retrieves relevant context.",
            "retrieved_chunk_ids": ["22222222-2222-4222-8222-222222222222"],
        }

    async def fetchrow(self, sql, *args):
        self.calls.append(("fetchrow", sql, args))
        return self.row

    async def fetchval(self, sql, *args):
        self.calls.append(("fetchval", sql, args))
        return False

    async def fetch(self, sql, *args):
        self.calls.append(("fetch", sql, args))
        return [{"id": self.row["retrieved_chunk_ids"][0], "content": "RAG uses retrieval."}]

    async def execute(self, sql, *args):
        self.calls.append(("execute", sql, args))
        return "UPDATE 1"


@pytest.mark.asyncio
async def test_evaluation_worker_reconstructs_only_tenant_owned_context(monkeypatch):
    db = FakeDB()
    captured = {}

    class FakeJudge:
        def __init__(self, **kwargs):
            captured["router"] = kwargs["model_router"]

        async def evaluate(self, **kwargs):
            captured["evaluation"] = kwargs

    monkeypatch.setattr("evaluation.judge.EvaluationJudge", FakeJudge)
    router = object()
    result = await worker.evaluate_generation(
        {
            "pool": db,
            "model_router": router,
            "job_try": 1,
        },
        "11111111-1111-4111-8111-111111111111",
        "tenant-a",
    )

    assert result == {"status": "completed"}
    assert captured["router"] is router
    assert captured["evaluation"]["client_id"] == "tenant-a"
    assert captured["evaluation"]["chunks"] == ["RAG uses retrieval."]
    chunk_query = next(call[1] for call in db.calls if call[0] == "fetch")
    assert "JOIN documents d ON d.id = c.document_id" in chunk_query
    assert "d.metadata->>'client_id' = $2" in chunk_query


@pytest.mark.asyncio
async def test_evaluation_worker_marks_existing_evaluation_complete():
    db = FakeDB()

    async def exists(sql, *args):
        db.calls.append(("fetchval", sql, args))
        return True

    db.fetchval = exists
    result = await worker.evaluate_generation(
        {"pool": db, "job_try": 1},
        "11111111-1111-4111-8111-111111111111",
        "tenant-a",
    )

    assert result == {"status": "completed", "existing": True}
    assert any(
        call[0] == "execute" and "status = 'completed'" in call[1]
        for call in db.calls
    )


@pytest.mark.asyncio
async def test_evaluation_recovery_uses_deterministic_tenant_scoped_job_ids():
    class RecoveryDB:
        async def fetch(self, sql):
            assert "status = 'queued'" in sql
            return [{"run_id": "run-1", "client_id": "tenant-a"}]

    class Redis:
        def __init__(self):
            self.calls = []

        async def enqueue_job(self, *args, **kwargs):
            self.calls.append((args, kwargs))

    redis = Redis()
    await worker.recover_evaluation_jobs({"pool": RecoveryDB(), "redis": redis})

    assert redis.calls == [
        (
            ("evaluate_generation", "run-1", "tenant-a"),
            {"_job_id": "evaluation:run-1"},
        )
    ]
