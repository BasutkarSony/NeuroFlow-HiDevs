from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.api import finetune as finetune_api
from backend.security.auth import ClientProfile


TENANT_A = ClientProfile(client_id="tenant-a", scopes=["query", "admin"])
TENANT_B = ClientProfile(client_id="tenant-b", scopes=["query", "admin"])


class FakeDB:
    def __init__(self, rows=None, row=None):
        self.rows = rows or []
        self.row = row
        self.calls = []

    async def fetch(self, sql, *args):
        self.calls.append((sql, args))
        return self.rows

    async def fetchrow(self, sql, *args):
        self.calls.append((sql, args))
        return self.row


@pytest.mark.asyncio
async def test_finetune_preview_is_scoped_to_authenticated_tenant(monkeypatch):
    db = FakeDB()
    monkeypatch.setattr(finetune_api, "db_pool", SimpleNamespace(get_pool=lambda: db))

    await finetune_api.preview_training_data(current_user=TENANT_A)

    sql, args = db.calls[0]
    assert "p.client_id = $1" in sql
    assert "pr.client_id = p.client_id" in sql
    assert args == ("tenant-a",)


@pytest.mark.asyncio
async def test_finetune_job_list_is_scoped_to_authenticated_tenant(monkeypatch):
    db = FakeDB()
    monkeypatch.setattr(finetune_api, "db_pool", SimpleNamespace(get_pool=lambda: db))

    await finetune_api.list_finetune_jobs(current_user=TENANT_B)

    sql, args = db.calls[0]
    assert "WHERE client_id = $1" in sql
    assert args == ("tenant-b",)


@pytest.mark.asyncio
async def test_finetune_job_detail_hides_another_tenants_job(monkeypatch):
    db = FakeDB(row=None)
    monkeypatch.setattr(finetune_api, "db_pool", SimpleNamespace(get_pool=lambda: db))

    with pytest.raises(HTTPException) as exc:
        await finetune_api.get_finetune_job(
            "11111111-1111-4111-8111-111111111111",
            current_user=TENANT_B,
        )

    assert exc.value.status_code == 404
    sql, args = db.calls[0]
    assert "client_id = $2" in sql
    assert args == ("11111111-1111-4111-8111-111111111111", "tenant-b")
