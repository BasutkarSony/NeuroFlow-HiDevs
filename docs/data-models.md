# Data model reference

This page is a guide to the principal persisted entities. The live database schema and migrations are authoritative; this document must be updated with each schema migration that changes these entities.

## Core persistence

| Entity/table | Purpose | Key relationships / notes |
|---|---|---|
| `documents` | Ingested source record and lifecycle status | Owns chunks; tenant ownership is stored in document metadata (`client_id`); source location, type, hash and processing status support ingestion and deduplication. |
| `chunks` | Extracted and chunked content used for retrieval | Belongs to a document; `id` is the chunk UUID used by retrieval evaluation labels; stores content and provenance/metadata; may have an embedding when a provider is configured. |
| `pipelines` | Named retrieval/generation pipeline configuration | Tenant-owned; defines retrieval, generation and evaluation settings. |
| `pipeline_runs` | Execution history for a pipeline | Belongs to a pipeline and tenant; records run state and metrics/metadata. |
| `evaluations` | Quality evaluation associated with a generated run | Stores evaluation results and provenance; asynchronous work is queued separately. |
| `evaluation_jobs` | Durable evaluation work tracking | Used to recover and process evaluation work asynchronously. |
| `finetune_jobs` | Fine-tuning job requests/status | Tenant-owned; provider/model execution requires configured infrastructure. |

## Tenant boundaries

- Tenant identity is derived from the authenticated API client.
- Document ownership is associated through `documents.metadata->>'client_id'`.
- Ingestion status, duplicate detection, pipeline resources and other tenant-owned records must be scoped to the requesting client.
- Retrieval benchmark ground truth uses real `chunks.id` UUIDs, not document IDs or generated placeholders.

## Migration history

The checked-in SQL migrations under `infra/migrations/` are the versioned change history. Review those migrations before relying on an exact column list or attempting manual schema changes.

## Important operational notes

- The application database role in the local Compose stack is `neuroflow`, not `postgres`.
- PostgreSQL is also used as MLflow's backend store (database `mlflow`).
- Uploaded source files are stored outside PostgreSQL in the configured ingestion storage path and must be included in backup/retention planning.
- Do not assume that vector data exists for every chunk: ingestion without a configured embedding provider can produce chunks with no embedding.
