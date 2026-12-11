from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.api import pipelines as pipeline_api
from backend.api import query as query_api
from backend.api import compare as compare_api
from backend.security.auth import ClientProfile


TENANT_A = ClientProfile(client_id="tenant-a", scopes=["query", "admin"])
TENANT_B = ClientProfile(client_id="tenant-b", scopes=["query", "admin"])


class FakeDB:
    def __init__(self, row=None):
        self.row = row
        self.calls = []

    async def fetch(self, sql, *args):
        self.calls.append((sql, args))
        return []

    async def fetchrow(self, sql, *args):
        self.calls.append((sql, args))
        return self.row

    async def execute(self, sql, *args):
        self.calls.append((sql, args))
        return "UPDATE 1"


@pytest.mark.asyncio
async def test_pipeline_list_is_scoped_to_authenticated_tenant(monkeypatch):
    db = FakeDB()
    monkeypatch.setattr(pipeline_api, "db_pool", SimpleNamespace(get_pool=lambda: db))

    await pipeline_api.list_pipelines(current_user=TENANT_A)

    sql, args = db.calls[0]
    assert "p.client_id = $1" in sql
    assert args == ("tenant-a",)


@pytest.mark.asyncio
async def test_pipeline_detail_hides_another_tenants_pipeline(monkeypatch):
    db = FakeDB(row=None)
    monkeypatch.setattr(pipeline_api, "db_pool", SimpleNamespace(get_pool=lambda: db))

    with pytest.raises(HTTPException) as exc:
        await pipeline_api.get_pipeline(
            "11111111-1111-4111-8111-111111111111",
            current_user=TENANT_B,
        )

    assert exc.value.status_code == 404
    assert db.calls[0][1] == ("11111111-1111-4111-8111-111111111111", "tenant-b")
    assert "p.client_id = $2" in db.calls[0][0]
    assert "pr.client_id = p.client_id" in db.calls[0][0]


@pytest.mark.asyncio
async def test_pipeline_query_configuration_is_tenant_scoped(monkeypatch):
    db = FakeDB(row=None)

    async def allow_query(_query, _provider):
        return False

    monkeypatch.setattr(query_api, "_get_provider", lambda: object())
    monkeypatch.setattr(query_api, "classify_prompt_injection", allow_query)
    monkeypatch.setattr(query_api, "db_pool", SimpleNamespace(get_pool=lambda: db))

    with pytest.raises(HTTPException) as exc:
        await query_api.query(
            query_api.QueryRequest(
                query="Summarize this document.",
                pipeline_id="11111111-1111-4111-8111-111111111111",
            ),
            current_user=TENANT_B,
        )

    assert exc.value.status_code == 404
    assert "client_id = $2" in db.calls[0][0]
    assert db.calls[0][1][-1] == "tenant-b"


@pytest.mark.asyncio
async def test_comparison_pipeline_lookup_is_tenant_scoped(monkeypatch):
    db = FakeDB(row=None)
    monkeypatch.setattr(compare_api, "db_pool", SimpleNamespace(get_pool=lambda: db))

    with pytest.raises(HTTPException) as exc:
        await compare_api._run_pipeline(
            "11111111-1111-4111-8111-111111111111",
            "Compare these pipelines.",
            "tenant-b",
        )

    assert exc.value.status_code == 404
    assert "client_id = $2" in db.calls[0][0]
    assert db.calls[0][1] == (
        "11111111-1111-4111-8111-111111111111",
        "tenant-b",
    )


def test_pipeline_schema_and_upgrade_migration_add_tenant_ownership():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    schema = (root / "infra/init/001_schema.sql").read_text(encoding="utf-8")
    migration = (
        root / "infra/migrations/004_tenant_owned_pipelines.sql"
    ).read_text(encoding="utf-8")

    pipelines = schema.split("CREATE TABLE pipelines", 1)[1].split(");", 1)[0]
    assert "client_id TEXT" in pipelines
    assert "ADD COLUMN IF NOT EXISTS client_id TEXT" in migration
    assert "ON pipelines (client_id, name)" in migration


@pytest.mark.asyncio
async def test_ingestion_rejects_pipeline_owned_by_another_tenant(monkeypatch):
    from backend.api import ingest as ingest_api

    db = FakeDB(row=False)

    async def fetchval(sql, *args):
        db.calls.append((sql, args))
        return False

    monkeypatch.setattr(
        ingest_api,
        "db_pool",
        SimpleNamespace(get_pool=lambda: SimpleNamespace(fetchval=fetchval)),
    )

    with pytest.raises(HTTPException) as exc:
        await ingest_api._validate_pipeline_owner(
            "11111111-1111-4111-8111-111111111111",
            "tenant-b",
        )

    assert exc.value.status_code == 404
    assert "client_id = $2" in db.calls[0][0]
    assert db.calls[0][1][-1] == "tenant-b"



@pytest.mark.asyncio
async def test_comparison_run_update_and_evaluation_lookup_are_tenant_scoped(monkeypatch):
    class ComparisonDB(FakeDB):
        def __init__(self):
            super().__init__()
            self.rows = [
                {"name": "pipeline-a", "version": 1},
                {"id": "22222222-2222-4222-8222-222222222222"},
                None,
            ]

        async def fetchrow(self, sql, *args):
            self.calls.append((sql, args))
            return self.rows.pop(0)

    db = ComparisonDB()
    monkeypatch.setattr(compare_api, "db_pool", SimpleNamespace(get_pool=lambda: db))

    result = await compare_api._run_pipeline(
        "11111111-1111-4111-8111-111111111111",
        "Compare these pipelines.",
        "tenant-b",
    )

    update_sql, update_args = db.calls[2]
    evaluation_sql, evaluation_args = db.calls[3]

    assert "AND client_id = $4" in update_sql
    assert update_args[-1] == "tenant-b"
    assert "JOIN pipeline_runs pr ON pr.id = e.run_id" in evaluation_sql
    assert "pr.client_id = $2" in evaluation_sql
    assert evaluation_args == (
        "22222222-2222-4222-8222-222222222222",
        "tenant-b",
    )
    assert result["eval_score"] is None
