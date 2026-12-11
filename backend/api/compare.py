import asyncio
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from db.pool import db_pool
from security.auth import ClientProfile, require_scope


router = APIRouter(prefix="/pipelines")


class CompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(
        description="Query used for both pipelines.", examples=["Compare retrieval quality."]
    )
    pipeline_a_id: str = Field(
        description="UUID of the first pipeline.", examples=["00000000-0000-0000-0000-000000000001"]
    )
    pipeline_b_id: str = Field(
        description="UUID of the second pipeline.",
        examples=["00000000-0000-0000-0000-000000000002"],
    )


async def _run_pipeline(
    pipeline_id: str,
    query: str,
    client_id: str,
) -> dict[str, Any]:
    db = db_pool.get_pool()

    started = time.perf_counter()

    pipeline = await db.fetchrow(
        """
        SELECT id, name, config, version, status
        FROM pipelines
        WHERE id = $1::uuid
          AND status != 'archived'
          AND client_id = $2
        """,
        pipeline_id,
        client_id,
    )

    if pipeline is None:
        raise HTTPException(status_code=404, detail="Pipeline not found")

    # Record the run immediately so every comparison has a run_id.
    run = await db.fetchrow(
        """
        INSERT INTO pipeline_runs (
            pipeline_id,
            client_id,
            pipeline_version,
            query,
            status
        )
        VALUES ($1::uuid, $2, $3, $4, 'running')
        RETURNING id
        """,
        pipeline_id,
        client_id,
        pipeline["version"],
        query,
    )

    run_id = str(run["id"])

    # The actual generation service can be connected here as the
    # generation pipeline evolves. Keep the comparison contract stable.
    generation = f"Pipeline {pipeline['name']} received query: {query}"

    total_latency = int((time.perf_counter() - started) * 1000)

    await db.execute(
        """
        UPDATE pipeline_runs
        SET generation = $1,
            latency_ms = $2,
            status = 'complete'
        WHERE id = $3::uuid
          AND client_id = $4
        """,
        generation,
        total_latency,
        run_id,
        client_id,
    )

    evaluation = await db.fetchrow(
        """
        SELECT e.overall_score
        FROM evaluations e
        JOIN pipeline_runs pr ON pr.id = e.run_id
        WHERE e.run_id = $1::uuid
          AND pr.client_id = $2
        ORDER BY e.evaluated_at DESC
        LIMIT 1
        """,
        run_id,
        client_id,
    )

    return {
        "run_id": run_id,
        "generation": generation,
        "retrieval_latency_ms": 0,
        "total_latency_ms": total_latency,
        "chunks_used": 0,
        "eval_score": (float(evaluation["overall_score"]) if evaluation else None),
    }


@router.post("/compare")
async def compare_pipelines(
    request: CompareRequest,
    current_user: ClientProfile = Depends(require_scope("query")),
):
    pipeline_a, pipeline_b = await asyncio.gather(
        _run_pipeline(
            request.pipeline_a_id,
            request.query,
            current_user.client_id,
        ),
        _run_pipeline(
            request.pipeline_b_id,
            request.query,
            current_user.client_id,
        ),
    )

    return {
        "query": request.query,
        "pipeline_a": pipeline_a,
        "pipeline_b": pipeline_b,
    }
