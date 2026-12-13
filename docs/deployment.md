# Deployment and Operations Status

## Executive status

**Verified:** The local development Docker Compose stack has been run in a Codespace. The API, PostgreSQL, Redis and MLflow were observed healthy/up; the ARQ worker was observed running. The CI container job exercises API startup and a file-ingestion request through the ARQ worker.

**Not verified:** A public production deployment, production domain, managed TLS certificate, production backup/restore, production load test, or end-to-end production acceptance run. No production URL is registered in this repository.

This document distinguishes configuration from demonstrated runtime evidence. A Compose file or a checklist is not proof that a service has been deployed.

## Deployment options

### Option A — Local/Codespace development (verified reference)

Compose file: `infra/docker-compose.yml`

Required environment variables:
- `POSTGRES_PASSWORD`
- `REDIS_PASSWORD`
- `JWT_SECRET_KEY` (replace the development default)
- `AUTH_CLIENT_SECRET` (replace the development default)

Optional provider/configuration values include `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, and the OTLP settings. Actual settings consumed by the application are defined in `backend/config.py`; do not blindly copy every name from an old environment template into a cloud service.

From the repository root:

```bash
cp .env.example .env
# Set strong, non-empty secrets in .env before starting.
docker compose --env-file .env -f infra/docker-compose.yml config --quiet
docker compose --env-file .env -f infra/docker-compose.yml up --build -d
curl -fsS http://localhost:8000/health
```

The local API listens on port 8000. Local Compose also exposes infrastructure/observability ports for development. Restrict them to the developer machine or private network.

To stop services while preserving named volumes:

```bash
docker compose --env-file .env -f infra/docker-compose.yml down
```

Do not add `-v` unless intentionally destroying local database, Redis, Grafana and ingestion data.

### Option B — Production Docker Compose (configuration exists; not production-verified)

Compose file: `infra/docker-compose.prod.yml`

The file is intended for a single Docker host with a reverse proxy. Before relying on it, the production file must be validated against the actual application settings, entrypoints, storage mounts, image build targets, TLS certificate lifecycle, persistent volumes, and restore strategy.

Current repository findings:
- The production worker command is `python -m worker`, which resolves to `backend/worker.py`; that file is currently a placeholder sleep loop, **not** the ARQ ingestion worker. Do not use the present production worker service for real ingestion.
- The production Redis configuration does not match the tested local queue configuration: AOF persistence is absent and `allkeys-lru` can evict queue data under memory pressure. Queue data must not be silently evicted.
- The API and worker services do not mount the shared ingestion-data volume used by the local stack.
- The Nginx configuration requires `infra/nginx/certs/server.crt` and `server.key`; the repository contains a certificate file, but no matching private key was found. A production TLS keypair must be provisioned securely outside Git.
- The frontend uses Next.js standalone output and the Dockerfile has a `runtime` target. Verify its build configuration and health/readiness in the target environment.
- Replicas, resource limits, read-only filesystems, and dropped capabilities need an actual production smoke test; Compose support and runtime behavior depend on the chosen deployment mode.

**Do not use this production Compose file for a public deployment until these blockers are fixed and the checklist below is signed off.** Do not generate or commit private keys/certificates.

## Cloud deployment (Railway or equivalent)

No provider-specific deployment has been completed or verified in the repository. For a managed platform, deploy the components as separately configured services rather than assuming the local Compose networking will carry over:

1. Provision managed PostgreSQL with the required pgvector extension and take a restorable backup.
2. Provision Redis with persistence and a no-eviction policy appropriate for queue workloads.
3. Deploy the API from `backend/Dockerfile` with the application settings from `backend/config.py`.
4. Deploy the actual ARQ worker using the command `python -m arq pipelines.ingestion.worker.WorkerSettings`, sharing durable ingestion storage with the API (or move uploaded sources to object storage).
5. Deploy MLflow with a persistent backend store and artifact storage; don't rely on ephemeral container filesystems.
6. Deploy the Next.js frontend from `frontend/Dockerfile` and confirm its API routing works in the target network.
7. Set secrets using the provider's secret manager. Never commit credentials, generated keys, or production certificates.
8. Configure TLS/domain, health checks, network restrictions, logging, alerts, backups, and rollback before accepting traffic.

The list is a deployment plan, not evidence that those steps have already happened.

## Production environment configuration

Use `backend/config.py` as the authoritative list for backend settings. At minimum provide non-default values for:
- `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`
- `REDIS_HOST`, `REDIS_PORT`, `REDIS_PASSWORD`
- `JWT_SECRET_KEY`, `AUTH_CLIENT_ID`, `AUTH_CLIENT_SECRET`
- `INGESTION_STORAGE_PATH` where source uploads are persisted
- `MLFLOW_HOST`, `MLFLOW_PORT`
- Provider keys required by the capabilities being enabled

Ensure the API and worker resolve the same PostgreSQL, Redis, MLflow and ingestion storage resources. Configure retention, encryption at rest, network policy, and backups at the infrastructure layer as appropriate.

## Acceptance checklist

Mark an item complete only after attaching test output, deployment logs, a monitoring screenshot/export, or another reproducible piece of evidence.

### Build and configuration
- [x] Local Compose configuration validation is part of CI.
- [x] CI builds the API/worker image and scans it for critical vulnerabilities.
- [ ] Production Compose configuration validated with the real deployment environment.
- [ ] Production worker starts the ARQ `WorkerSettings` entrypoint (current prod file is blocked by placeholder `backend/worker.py`).
- [ ] API and worker share durable ingestion source storage.
- [ ] Redis queue persistence and eviction policy validated for production workload.
- [ ] Frontend build and API routing verified in the production network.

### Security and operations
- [ ] Production secrets replaced with unique managed secrets; no development defaults.
- [ ] Trusted TLS certificate and private key provisioned outside Git.
- [ ] Public ports restricted; database/cache/observability consoles not internet-exposed.
- [ ] PostgreSQL backup schedule and restore drill verified.
- [ ] Ingestion source backup/retention and restore policy verified.
- [ ] Logs, traces, metrics, dashboards and actionable alerts verified.
- [ ] Rollback to a previous immutable image verified.
- [ ] Resource limits and scaling behavior tested.

### End-to-end acceptance
- [ ] `GET /health` returns healthy through the public ingress.
- [ ] Authenticated file upload returns queued and reaches complete.
- [ ] Ingestion status is tenant-scoped and reports a non-zero chunk count.
- [ ] A query retrieves the ingested evidence and returns a grounded answer.
- [ ] SSE stream completes through the public ingress.
- [ ] Evaluation result is persisted and retrievable.
- [ ] MLflow UI/API is reachable only by authorized operators.
- [ ] Prometheus scrape and Grafana dashboards show live service data.
- [ ] Load test completed at the agreed workload with P95/error-rate results recorded.

## Rollback

1. Identify the last known-good immutable API/frontend image tags.
2. Re-deploy those tags without deleting persistent volumes.
3. Apply a database rollback only when the migration has a reviewed down-migration and restore plan; do not blindly reverse schema changes.
4. Verify API health, worker processing, query behavior and data access.
5. Record the incident, affected release, and follow-up actions.

## Deployment record

| Field | Value |
|---|---|
| Deployment provider | Not recorded |
| Environment | Local/Codespace reference stack verified; public production not verified |
| Public URL | Not configured |
| Production release/image tag | Not recorded |
| TLS certificate issuer/expiry | Not recorded |
| Last backup/restore drill | Not recorded |
| Production acceptance run | Pending |

Update this table only from actual deployment evidence.
