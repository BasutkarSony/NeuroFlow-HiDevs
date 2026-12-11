from fastapi import APIRouter, Depends, HTTPException

from db.pool import db_pool
from security.auth import ClientProfile, require_scope

router = APIRouter()


@router.get("/evaluations/stream")
async def evaluation_stream(
    current_user: ClientProfile = Depends(require_scope("query")),
):
    # The current publisher uses one shared Redis channel without tenant
    # identity. Do not expose cross-tenant events until publishers and
    # subscribers use tenant-scoped channels.
    raise HTTPException(
        status_code=503,
        detail="Tenant-scoped evaluation streaming is not available yet.",
    )


@router.get("/evaluations/{run_id}")
async def get_evaluation(
    run_id: str,
    current_user: ClientProfile = Depends(require_scope("query")),
):
    db = db_pool.get_pool()
    row = await db.fetchrow(
        """
        SELECT e.id, e.run_id, e.faithfulness, e.answer_relevance,
               e.context_precision, e.context_recall, e.overall_score,
               e.judge_model, e.user_rating, e.evaluated_at
        FROM evaluations e
        JOIN pipeline_runs pr ON pr.id = e.run_id
        JOIN pipelines p ON p.id = pr.pipeline_id
        WHERE e.run_id = $1::uuid AND p.client_id = $2
        ORDER BY e.evaluated_at DESC
        LIMIT 1
        """,
        run_id,
        current_user.client_id,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    return dict(row)
