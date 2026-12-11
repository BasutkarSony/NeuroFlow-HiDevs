import pytest

from evaluation.judge import EvaluationJudge


class RecordingDB:
    def __init__(self):
        self.calls = []

    async def execute(self, sql, *args):
        self.calls.append((sql, args))
        return "INSERT 0 1"


@pytest.mark.asyncio
async def test_evaluation_insert_requires_run_owned_by_client():
    db = RecordingDB()
    judge = EvaluationJudge(db=db, model_router=object())

    await judge._save_evaluation(
        {
            "run_id": "11111111-1111-4111-8111-111111111111",
            "faithfulness": 0.9,
            "answer_relevance": 0.8,
            "context_precision": 0.7,
            "context_recall": 0.6,
            "overall_score": 0.77,
        },
        "tenant-a",
    )

    sql, args = db.calls[0]
    assert "FROM pipeline_runs pr" in sql
    assert "pr.id = $1::uuid" in sql
    assert "pr.client_id = $8" in sql
    assert args[0] == "11111111-1111-4111-8111-111111111111"
    assert args[-1] == "tenant-a"


@pytest.mark.asyncio
async def test_training_pair_insert_uses_schema_columns_and_same_tenant_run():
    db = RecordingDB()
    judge = EvaluationJudge(db=db, model_router=object())

    await judge._create_training_pair(
        "11111111-1111-4111-8111-111111111111",
        "tenant-a",
        "What is retrieval?",
        "Retrieval finds relevant information.",
        {"overall_score": 0.91},
    )

    update_sql, update_args = db.calls[0]
    insert_sql, insert_args = db.calls[1]

    assert "WHERE id = $1::uuid" in update_sql
    assert "AND client_id = $2" in update_sql
    assert update_args == (
        "11111111-1111-4111-8111-111111111111",
        "tenant-a",
    )

    assert "user_message" in insert_sql
    assert "assistant_message" in insert_sql
    assert "FROM pipeline_runs pr" in insert_sql
    assert "JOIN pipelines p ON p.id = pr.pipeline_id" in insert_sql
    assert "pr.client_id = $2" in insert_sql
    assert "p.client_id = pr.client_id" in insert_sql
    assert "query," not in insert_sql
    assert "context," not in insert_sql
    assert "answer," not in insert_sql
    assert insert_args == (
        "11111111-1111-4111-8111-111111111111",
        "tenant-a",
        "What is retrieval?",
        "Retrieval finds relevant information.",
        0.91,
    )



@pytest.mark.asyncio
async def test_judge_uses_async_model_router_evaluation_route():
    class FakeRouter:
        def __init__(self):
            self.criteria = None
            self.provider = object()

        async def route(self, criteria):
            self.criteria = criteria
            return self.provider, "judge-model"

    router = FakeRouter()
    judge = EvaluationJudge(db=RecordingDB(), model_router=router)

    provider = await judge._evaluation_model()

    assert provider is router.provider
    assert router.criteria.task_type == "evaluation"
