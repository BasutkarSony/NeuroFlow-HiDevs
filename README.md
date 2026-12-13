# NeuroFlow

NeuroFlow is a modular LLM orchestration platform for retrieval-augmented generation (RAG), document ingestion, model-provider routing, asynchronous evaluation, and operational monitoring.

> **Project status:** The local Docker Compose stack has been exercised in a Codespace, including API health checks and file ingestion through the ARQ worker. CI validates unit/integration tests, frontend build, security checks, database migrations, and container startup/ingestion smoke tests. A live public cloud deployment has **not** been verified. Do not treat the production deployment configuration as a deployed service.

## What is implemented

- FastAPI backend with bearer-token authentication and tenant-scoped resources.
- File and URL ingestion endpoints with asynchronous ARQ processing.
- PostgreSQL with pgvector, Redis-backed queues, and MLflow tracking.
- Configurable retrieval pipeline with sparse PostgreSQL full-text search and optional dense retrieval, metadata retrieval, weighted Reciprocal Rank Fusion, and reranking.
- RAG query processing and Server-Sent Events (SSE) streaming.
- Evaluation job infrastructure, run/pipeline APIs, and fine-tuning job APIs.
- Next.js frontend.
- Prometheus metrics, Grafana dashboards, and Jaeger tracing components in the local Compose stack.
- GitHub Actions CI, dependency/security checks, container build and image scanning.

Some advertised capabilities depend on configured external model providers and are not fully validated end to end. See [Known limitations](#known-limitations).

## Architecture

The main runtime components are the Next.js frontend, FastAPI API, ARQ background worker, PostgreSQL/pgvector, Redis, and MLflow. Prometheus, Grafana, and Jaeger provide monitoring/tracing components in the development Compose stack.

See [System architecture](docs/architecture.md) for subsystem flows and [API contracts](docs/api-contracts.md) for the currently documented API surface.

## Documentation

- [System architecture](docs/architecture.md)
- [API contracts](docs/api-contracts.md)
- [Deployment and operations status](docs/deployment.md)
- [Operations runbook](docs/runbook.md)
- [Architecture decision records](docs/adr/)
- [Retrieval benchmark](evaluation/retrieval_benchmark.md)
- [Data models](docs/data-models.md)

## Repository layout

```text
NeuroFlow-HiDevs/
├── backend/                 # FastAPI application, providers, security, jobs
├── frontend/                # Next.js application
├── pipelines/                # Retrieval and ARQ ingestion/evaluation workers
├── evaluation/               # Ground truth, benchmark runner and quality record
├── infra/                    # Compose, migrations, Nginx, Prometheus, Grafana
├── sdk/                      # Python client SDK
├── tests/                    # Unit, integration and benchmark tests
└── docs/                     # Architecture, API, deployment, ADRs and runbook
```

## Quick start: local Docker Compose

### Prerequisites

- Docker Engine and Docker Compose plugin.
- An LLM provider API key only when you want provider-backed embeddings, image extraction, or generation features.

### Start the stack

```bash
git clone https://github.com/BasutkarSony/NeuroFlow-HiDevs.git
cd NeuroFlow-HiDevs
cp .env.example .env
```

Set non-empty values for `POSTGRES_PASSWORD` and `REDIS_PASSWORD` in `.env`. Replace `JWT_SECRET_KEY` and `AUTH_CLIENT_SECRET` with strong, unique values before using the stack beyond local development. Then run:

```bash
docker compose --env-file .env -f infra/docker-compose.yml config --quiet
docker compose --env-file .env -f infra/docker-compose.yml up --build -d
```

The API is exposed at `http://localhost:8000`; its interactive OpenAPI page is normally available at `http://localhost:8000/docs`. The Compose file also exposes PostgreSQL, Redis, MLflow, Prometheus, Grafana, and Jaeger ports for local development. Do not expose these development ports directly to the public internet.

Check service health:

```bash
curl -fsS http://localhost:8000/health
```

Stop the local stack without deleting persistent volumes:

```bash
docker compose --env-file .env -f infra/docker-compose.yml down
```

### Configuration notes

The Compose stack expects `POSTGRES_PASSWORD` and `REDIS_PASSWORD`. Backend settings also support `JWT_SECRET_KEY`, `AUTH_CLIENT_ID`, `AUTH_CLIENT_SECRET`, and provider-specific API keys. The sample file is a starting point, not a production secret store. Never commit `.env` or real credentials.

Redis in the local Compose stack uses AOF persistence and `noeviction` to avoid silently evicting queued jobs. If Redis reaches its memory limit, writes fail and the API can report a queue submission failure. The ARQ worker retries transient ingestion exceptions and has lease-aware recovery for abandoned jobs.

## API overview

Protected routes require a bearer token. The health endpoint is unauthenticated.

| Method | Path | Purpose |
|---|---|---|
| POST | `/auth/token` | Obtain an access token |
| GET | `/health` | API and dependency health |
| GET | `/metrics` | Prometheus metrics |
| POST | `/ingest` | Queue URL ingestion |
| POST | `/ingest/file` | Queue file ingestion (25 MiB maximum) |
| GET | `/ingest/{document_id}` | Tenant-scoped ingestion status |
| POST | `/query` | Submit a RAG query |
| GET | `/query/{run_id}/stream` | Stream query output |
| GET | `/evaluations/stream` | Stream evaluation events |
| GET | `/evaluations/{run_id}` | Retrieve an evaluation |
| GET / POST / PATCH / DELETE | `/pipelines` and `/pipelines/{pipeline_id}` | Manage named pipelines |
| GET | `/pipelines/{pipeline_id}/runs` | Pipeline run history |
| GET | `/pipelines/{pipeline_id}/analytics` | Pipeline analytics |
| GET / POST | `/finetune/jobs` | List or create fine-tuning jobs |
| GET | `/finetune/jobs/{job_id}` | Retrieve fine-tuning job status |

Refer to [API contracts](docs/api-contracts.md) and the live OpenAPI schema for request/response details. Treat discrepancies between older contract examples and the live application as documentation defects to be corrected against the implementation.

## Evaluation status

The retrieval-v1 ground-truth dataset now contains seven approved query-to-chunk mappings backed by actual chunk UUIDs from a controlled ingestion run. The live sparse retrieval benchmark still needs to be executed against that same tenant/database. Dense/hybrid evaluation requires configured embeddings; generation metrics require the relevant model/evaluator setup.

The authoritative state and numeric values are in [`evaluation/quality_final.json`](evaluation/quality_final.json). Null values mean **not measured**, not zero and not passed. See [Retrieval benchmark](evaluation/retrieval_benchmark.md) for the reproducible procedure.

## Deployment status

The development Compose stack is the verified reference environment. A separate production Compose configuration exists at [`infra/docker-compose.prod.yml`](infra/docker-compose.prod.yml), but the public deployment, TLS issuance, backup/restore, scaling, and production smoke tests have not been demonstrated. Follow [Deployment and operations status](docs/deployment.md) before using that configuration. Do not claim production-ready or deployed until the checklist has been completed and evidence recorded.

## Security

- Keep secrets in environment variables or a managed secret store.
- Use unique strong passwords and signing keys per environment.
- Do not expose PostgreSQL, Redis, MLflow, Prometheus, Grafana, or Jaeger publicly unless access is controlled.
- Use trusted TLS certificates and a reviewed reverse-proxy/security policy for public deployment.
- Back up PostgreSQL and ingestion source storage, and test restores before production.
- Review dependency and image-scan findings before releases.

## Known limitations

- No verified public production URL is recorded in this repository.
- The production Compose file and cloud deployment procedure require end-to-end validation; documentation is not evidence of deployment.
- Retrieval-v1 sparse metrics have not yet been measured; dense/hybrid and generation evaluation have additional provider prerequisites.
- Documents ingested without an embedding provider can be chunked but do not receive vector embeddings.
- Image ingestion requires the configured vision-capable provider path.
- An automated source-file retention/deletion policy for ingestion uploads is not yet established.
- Fine-tuning job APIs do not by themselves prove that an external fine-tuning provider has been configured and successfully run.
- The API contract document contains older illustrative examples; verify behavior against the live OpenAPI schema before relying on every example.

## Contributing and checks

Before submitting a change, run the relevant Python tests, frontend lint/build, and Compose configuration validation. Pull requests are checked by GitHub Actions for tests, lint/type checks, security, migrations, frontend build, container build, and ingestion smoke tests. A passing CI run validates the tested code paths; it does not replace a live deployment or production acceptance test.

## Architecture overview diagram

The architecture is maintained as source in [`docs/architecture.md`](docs/architecture.md). The historical `docs/image.png` is retained for reference only and is not treated as the authoritative architecture diagram.

## Architecture overview diagram

The architecture is maintained as source in [`docs/architecture.md`](docs/architecture.md), including version-controlled Mermaid diagrams that can be reviewed and updated alongside the implementation. The historical `docs/image.png` is retained for reference only and is not the authoritative architecture diagram.
