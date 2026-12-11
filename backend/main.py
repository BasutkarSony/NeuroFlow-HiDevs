from contextlib import asynccontextmanager

from arq import create_pool
from arq.connections import RedisSettings

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import Response
from monitoring.metrics import (
    queries_total,
    ingestion_docs_total,
    llm_calls_total,
    circuit_breaker_trips_total,
    retrieval_latency,
    generation_latency,
    llm_cost,
    eval_faithfulness,
    eval_overall,
)
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest


def _initialize_metrics():
    queries_total.labels(pipeline_id="default", status="success")
    queries_total.labels(pipeline_id="default", status="error")
    ingestion_docs_total.labels(source_type="unknown")
    llm_calls_total.labels(provider="unknown", model="unknown", task_type="unknown")
    circuit_breaker_trips_total.labels(provider="unknown")
    retrieval_latency.labels(strategy="hybrid")
    generation_latency.labels(model="unknown")
    llm_cost.labels(model="unknown")
    eval_faithfulness.labels(pipeline_id="default")
    eval_overall.labels(pipeline_id="default")


from api.compare import router as compare_router
from api.evaluations import router as evaluations_router
from api.finetune import router as finetune_router
from api.ingest import router as ingest_router
from api.pipelines import router as pipelines_router
from api.query import configure_provider
from api.query import router as query_router
from api.rating import router as rating_router
from config import get_settings
from db.health import check_all
from db.migrations import ensure_schema
from db.pool import db_pool
from jobs.retention import create_scheduler
from providers.openai_provider import OpenAIProvider
from security.auth import (
    TokenRequest,
    _create_access_token,
    authenticate_client,
    get_current_user,
)

settings = get_settings()
tracer = trace.get_tracer(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage shared infrastructure resources."""
    pool = await db_pool.create()
    scheduler = None
    ingestion_queue = None
    try:
        await ensure_schema(pool)
        # This deployment currently authenticates one configured client.
        # Adopt pre-ownership pipelines to that client exactly once; future
        # pipeline creation always writes its owner explicitly.
        await pool.execute(
            "UPDATE pipelines SET client_id = $1 WHERE client_id IS NULL",
            settings.auth_client_id,
        )
        await pool.execute(
            """
            UPDATE pipeline_runs pr
            SET client_id = COALESCE(p.client_id, $1)
            FROM pipelines p
            WHERE pr.pipeline_id = p.id
              AND pr.client_id IS NULL
            """,
            settings.auth_client_id,
        )
        await pool.execute(
            "UPDATE pipeline_runs SET client_id = $1 WHERE client_id IS NULL",
            settings.auth_client_id,
        )
        await pool.execute(
            "UPDATE finetune_jobs SET client_id = $1 WHERE client_id IS NULL",
            settings.auth_client_id,
        )
        configure_provider(
            OpenAIProvider(
                model="gpt-4o-mini",
                api_key=settings.llm_api_key,
            )
            if settings.llm_api_key
            else None
        )
        ingestion_queue = await create_pool(
            RedisSettings(
                host=settings.redis_host,
                port=settings.redis_port,
                password=settings.redis_password,
                database=0,
            )
        )
        app.state.ingestion_queue = ingestion_queue
        scheduler = create_scheduler(pool)
        scheduler.start()
        yield
    finally:
        if scheduler is not None:
            scheduler.shutdown(wait=False)
        if ingestion_queue is not None:
            await ingestion_queue.aclose()
        await db_pool.close()


_initialize_metrics()

app = FastAPI(
    title=settings.app_name,
    description="Production multi-modal LLM orchestration platform.",
    version="1.0.0",
    lifespan=lifespan,
    dependencies=[Depends(get_current_user)],
)


FastAPIInstrumentor.instrument_app(app)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    """Add baseline security headers to every response."""
    import uuid

    response = await call_next(request)

    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["Content-Security-Policy"] = "default-src 'self'"
    response.headers["X-Request-ID"] = str(uuid.uuid4())

    return response


@app.post("/auth/token")
async def create_token(request: TokenRequest) -> dict:
    """Issue a JWT access token for a configured client."""
    profile = authenticate_client(
        request.client_id,
        request.client_secret,
    )

    if profile is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid client credentials",
        )

    access_token = _create_access_token(
        profile.client_id,
        profile.scopes,
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": 3600,
    }


@app.get("/health")
async def health() -> dict:
    """Check PostgreSQL, Redis, and MLflow connectivity."""
    pool = db_pool.get_pool()

    checks = await check_all(pool)

    status = "ok" if all(checks.values()) else "degraded"

    return {
        "status": status,
        "checks": checks,
    }


@app.get("/metrics")
async def metrics() -> Response:
    """Expose Prometheus metrics."""
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )


@app.get("/")
async def root() -> dict:
    """Return basic API information."""
    return {
        "name": settings.app_name,
        "version": "1.0.0",
        "status": "running",
    }


app.include_router(query_router)
app.include_router(evaluations_router)

app.include_router(rating_router)

app.include_router(finetune_router)
app.include_router(pipelines_router)
app.include_router(compare_router)
app.include_router(ingest_router)


_OPENAPI_META = {
    "/": ("Admin", "Return basic API information."),
    "/auth/token": (
        "Admin",
        "Issue a bearer access token using valid client credentials. "
        "Returns 401 for invalid credentials.",
    ),
    "/health": (
        "Admin",
        "Check PostgreSQL, Redis, and MLflow health for readiness and incident diagnosis.",
    ),
    "/metrics": ("Admin", "Expose Prometheus metrics for monitoring."),
    "/ingest/file": (
        "Ingestion",
        "Queue multipart file ingestion. Files are limited to 25 MiB; "
        "invalid uploads return 400 or 413.",
    ),
    "/ingest": ("Ingestion", "Queue URL or ingestion requests. Invalid requests return 400."),
    "/query": (
        "Query",
        "Run a retrieval query. Streaming returns a run ID for the SSE stream; "
        "validation or prompt-injection failures return 400.",
    ),
    "/evaluations": (
        "Evaluation",
        "Retrieve or stream evaluation results. A missing evaluation returns 404.",
    ),
    "/pipelines/compare": ("Evaluation", "Compare two pipelines on the same query."),
    "/pipelines": ("Admin", "Create, list, inspect, update, delete, and analyze pipelines."),
    "/finetune": ("Fine-Tuning", "Preview training data and manage fine-tuning jobs."),
    "/runs": ("Evaluation", "Submit and retrieve user ratings for pipeline runs."),
}

_original_openapi = app.openapi


def _custom_openapi():
    if getattr(app, "_task19_openapi", None):
        return app._task19_openapi
    schema = _original_openapi()
    for _path, _operations in schema.get("paths", {}).items():
        _matches = [k for k in _OPENAPI_META if _path == k or _path.startswith(k + "/")]
        if not _matches:
            continue
        _key = max(_matches, key=len)
        _tag, _description = _OPENAPI_META[_key]
        for _method, _operation in _operations.items():
            if not isinstance(_operation, dict):
                continue
            _operation["tags"] = [_tag]
            _operation["description"] = _description
            if not _operation.get("summary"):
                _operation["summary"] = (
                    _path.strip("/").replace("/", " ").replace("_", " ").title() or "NeuroFlow API"
                )
            for _response in _operation.get("responses", {}).values():
                if isinstance(_response, dict):
                    _response["description"] = "Successful response."
    app._task19_openapi = schema
    return schema


app.openapi = _custom_openapi
