import logging
import os

import asyncpg
from arq.connections import RedisSettings
from arq.cron import cron
from arq.worker import Retry
from opentelemetry import trace

from config import get_settings
from db.migrations import ensure_schema
from pipelines.ingestion.pipeline import process_document
from pipelines.ingestion.repository import DocumentRepository
from providers.openai_provider import OpenAIProvider


MAX_INGESTION_TRIES = 5
PERMANENT_INGESTION_ERRORS = (
    ValueError,
    TypeError,
    UnicodeError,
    FileNotFoundError,
    PermissionError,
)


async def ingest_job(ctx, document_id: str, file_path: str, source_type: str, client_id: str):
    db = ctx["db"]
    try:
        return await process_document(
            document_id=document_id,
            file_path=file_path,
            source_type=source_type,
            client_id=client_id,
            db=db,
            provider=ctx.get("provider"),
            tracer=ctx.get("tracer"),
        )
    except Exception as exc:
        job_try = int(ctx.get("job_try", 1))
        if (
            not isinstance(exc, PERMANENT_INGESTION_ERRORS)
            and job_try < MAX_INGESTION_TRIES
        ):
            # Short exponential backoff, capped at one minute.
            raise Retry(defer=min(2 ** (job_try - 1), 60)) from exc

        try:
            await db.update_document_status(
                document_id,
                "failed",
                metadata={
                    "error": str(exc)[:500],
                    "attempts": job_try,
                },
            )
        except Exception:
            # Preserve the original ingestion exception; periodic recovery can
            # identify records left in processing state.
            logging.getLogger(__name__).exception(
                "Could not persist final failure for document %s", document_id
            )
        raise


async def recover_ingestion_documents(ctx):
    """Re-enqueue queued requests and documents abandoned beyond the ARQ lease."""
    recoverable = await ctx["db"].recoverable_ingestion_documents()
    logger = logging.getLogger(__name__)
    for document in recoverable:
        metadata = document["metadata"] or {}
        storage_path = metadata.get("storage_path")
        client_id = metadata.get("client_id")
        if not storage_path or not client_id:
            await ctx["db"].update_document_status(
                document["document_id"],
                "failed",
                metadata={"error": "Recovery metadata is missing storage_path or client_id"},
            )
            continue

        # Reuse the original deterministic ID for every retry and recovery
        # enqueue. ARQ then rejects a second live/deferred job for this document,
        # preventing recovery from racing an existing retry with a new job ID.
        job_id = f"ingest:{document['document_id']}"
        try:
            await ctx["redis"].enqueue_job(
                "ingest_job",
                document["document_id"],
                storage_path,
                document["source_type"],
                client_id,
                _job_id=job_id,
            )
        except Exception:
            logger.exception(
                "Could not requeue recovered document %s",
                document["document_id"],
            )




MAX_EVALUATION_TRIES = 5


async def evaluate_generation(ctx, run_id: str, client_id: str):
    """Evaluate a completed run using only its tenant-owned retrieved chunks."""
    import logging

    from evaluation.judge import EvaluationJudge

    db = ctx["pool"]
    job_try = int(ctx.get("job_try", 1))
    try:
        job = await db.fetchrow(
            """
            SELECT pr.id, pr.query, pr.generation, pr.retrieved_chunk_ids
            FROM evaluation_jobs ej
            JOIN pipeline_runs pr ON pr.id = ej.run_id
            WHERE ej.run_id = $1::uuid
              AND ej.client_id = $2
              AND pr.client_id = ej.client_id
              AND pr.status = 'complete'
            """,
            run_id,
            client_id,
        )
        if job is None:
            return {"status": "skipped"}

        already_evaluated = await db.fetchval(
            "SELECT EXISTS (SELECT 1 FROM evaluations WHERE run_id = $1::uuid)",
            run_id,
        )
        if already_evaluated:
            await db.execute(
                """
                UPDATE evaluation_jobs
                SET status = 'completed', completed_at = COALESCE(completed_at, NOW()),
                    updated_at = NOW(), last_error = NULL
                WHERE run_id = $1::uuid AND client_id = $2
                """,
                run_id,
                client_id,
            )
            return {"status": "completed", "existing": True}

        chunk_ids = list(job["retrieved_chunk_ids"] or [])
        chunk_rows = await db.fetch(
            """
            SELECT c.id, c.content
            FROM unnest($1::uuid[]) WITH ORDINALITY AS selected(id, ordinality)
            JOIN chunks c ON c.id = selected.id
            JOIN documents d ON d.id = c.document_id
            WHERE d.metadata->>'client_id' = $2
            ORDER BY selected.ordinality
            """,
            chunk_ids,
            client_id,
        )
        if len(chunk_rows) != len(chunk_ids):
            raise ValueError("Retrieved evaluation context is incomplete for this tenant")

        chunks = [row["content"] for row in chunk_rows]
        context = "\n\n".join(chunks)
        await db.execute(
            """
            UPDATE evaluation_jobs
            SET status = 'running', attempts = GREATEST(attempts, $3),
                updated_at = NOW(), last_error = NULL
            WHERE run_id = $1::uuid AND client_id = $2
            """,
            run_id,
            client_id,
            job_try,
        )

        judge = EvaluationJudge(
            db=db,
            model_router=ctx["model_router"],
            tracer=ctx.get("tracer"),
        )
        await judge.evaluate(
            run_id=run_id,
            client_id=client_id,
            query=job["query"],
            answer=job["generation"] or "",
            context=context,
            chunks=chunks,
        )
        await db.execute(
            """
            UPDATE evaluation_jobs
            SET status = 'completed', completed_at = NOW(), updated_at = NOW(),
                last_error = NULL
            WHERE run_id = $1::uuid AND client_id = $2
            """,
            run_id,
            client_id,
        )
        return {"status": "completed"}
    except Exception as exc:
        await db.execute(
            """
            UPDATE evaluation_jobs
            SET status = $3, attempts = GREATEST(attempts, $4),
                last_error = $5, updated_at = NOW()
            WHERE run_id = $1::uuid AND client_id = $2
            """,
            run_id,
            client_id,
            "failed" if job_try >= MAX_EVALUATION_TRIES else "queued",
            job_try,
            str(exc)[:500],
        )
        if job_try < MAX_EVALUATION_TRIES:
            raise Retry(defer=min(2 ** (job_try - 1), 60)) from exc
        logging.getLogger(__name__).exception(
            "Evaluation permanently failed for run %s", run_id
        )
        raise


async def recover_evaluation_jobs(ctx):
    """Requeue durable evaluation records left queued or abandoned by a worker."""
    rows = await ctx["pool"].fetch(
        """
        SELECT run_id, client_id
        FROM evaluation_jobs
        WHERE status = 'queued'
           OR (status = 'running' AND updated_at < NOW() - INTERVAL '15 minutes')
        ORDER BY created_at ASC
        LIMIT 100
        """
    )
    for row in rows:
        try:
            await ctx["redis"].enqueue_job(
                "evaluate_generation",
                str(row["run_id"]),
                row["client_id"],
                _job_id=f"evaluation:{row['run_id']}",
            )
        except Exception:
            logging.getLogger(__name__).exception(
                "Could not requeue evaluation for run %s", row["run_id"]
            )


async def startup(ctx):
    settings = get_settings()
    pool = await asyncpg.create_pool(
        dsn=settings.postgres_dsn,
        min_size=1,
        max_size=5,
        command_timeout=60,
    )
    await ensure_schema(pool)
    ctx["pool"] = pool
    ctx["db"] = DocumentRepository(pool)
    ctx["tracer"] = trace.get_tracer("neuroflow.ingestion.worker")
    ctx["provider"] = (
        OpenAIProvider(model="gpt-4o-mini", api_key=settings.llm_api_key)
        if settings.llm_api_key
        else None
    )
    ctx["tracer"] = trace.get_tracer("neuroflow.worker")
    if ctx["provider"] is not None:
        from providers.router import ModelRouter

        # Seed a default judge-capable route only when no routing config exists.
        await ctx["redis"].set(
            "router:models",
            '[{"model":"gpt-4o-mini","provider":"openai","capabilities":{"judge":true}}]',
            nx=True,
        )
        ctx["model_router"] = ModelRouter(
            redis_client=ctx["redis"],
            providers={"openai": ctx["provider"]},
        )
    else:
        ctx["model_router"] = None
    await recover_ingestion_documents(ctx)
    await recover_evaluation_jobs(ctx)


async def shutdown(ctx):
    pool = ctx.get("pool")
    if pool is not None:
        await pool.close()


class WorkerSettings:
    functions = [ingest_job, evaluate_generation]
    cron_jobs = [
        cron(recover_ingestion_documents, minute=set(range(60))),
        cron(recover_evaluation_jobs, minute=set(range(60))),
    ]
    # Keep module import side-effect free; runtime settings are loaded in startup().
    redis_settings = RedisSettings(
        host=os.getenv("REDIS_HOST", "localhost"),
        port=int(os.getenv("REDIS_PORT", "6379")),
        password=os.getenv("REDIS_PASSWORD") or None,
        database=0,
    )
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 5
    max_tries = MAX_INGESTION_TRIES
    job_timeout = 900
    keep_result = 3600
