from types import SimpleNamespace

import pytest

from pipelines.generation.generator import RAGGenerator


class RecordingDB:
    def __init__(self):
        self.calls = []

    async def execute(self, sql, *args):
        self.calls.append((sql, args))
        return "INSERT 0 1"


class RecordingRedis:
    def __init__(self):
        self.calls = []

    async def enqueue_job(self, *args, **kwargs):
        self.calls.append((args, kwargs))


@pytest.mark.asyncio
async def test_completed_run_persists_durable_tenant_owned_evaluation_job():
    db = RecordingDB()
    redis = RecordingRedis()
    generator = RAGGenerator(
        provider=object(),
        db=db,
        redis=redis,
        client_id="tenant-a",
    )

    await generator._enqueue_evaluation("11111111-1111-4111-8111-111111111111")

    sql, args = db.calls[0]
    assert "INSERT INTO evaluation_jobs" in sql
    assert "client_id = $2" in sql
    assert args == ("11111111-1111-4111-8111-111111111111", "tenant-a")
    assert redis.calls == [
        (
            (
                "evaluate_generation",
                "11111111-1111-4111-8111-111111111111",
                "tenant-a",
            ),
            {"_job_id": "evaluation:11111111-1111-4111-8111-111111111111"},
        )
    ]


def test_generator_extracts_only_retrieved_chunk_identifiers():
    chunks = [
        SimpleNamespace(chunk_id="chunk-a"),
        {"chunk_id": "chunk-b"},
        {"content": "missing id"},
    ]

    assert RAGGenerator._chunk_ids(chunks) == ["chunk-a", "chunk-b"]


def test_durable_evaluation_migration_adds_tenant_scoped_recovery_table():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    migration = (
        root / "infra/migrations/007_durable_evaluation_jobs.sql"
    ).read_text(encoding="utf-8")

    assert "CREATE TABLE IF NOT EXISTS evaluation_jobs" in migration
    assert "run_id UUID PRIMARY KEY" in migration
    assert "client_id TEXT NOT NULL" in migration
    assert "status IN ('queued', 'running', 'completed', 'failed')" in migration
    assert "evaluation_jobs_recovery_idx" in migration
