# NeuroFlow Retrieval Benchmark

## Final Status

Status: Ground truth approved and generated; live sparse retrieval measurement pending.

The controlled corpus was ingested in the local NeuroFlow environment on 2026-12-13. Seven real database chunk UUIDs were exported, one for each CSV fixture. The user approved all seven evidence-backed query-to-chunk mappings on 2026-12-13. The reviewed annotations are recorded in `evaluation/retrieval_annotation_template.csv`, and the reproducible dataset is committed at `evaluation/retrieval_test_set.json`.

No retrieval or generation scores are claimed yet. The values in `evaluation/quality_final.json` therefore remain null until the live benchmark produces measured results.

## Target Metrics

| Metric | Target |
|---|---:|
| Retrieval Hit Rate @10 | >0.80 |
| Retrieval MRR @10 | >0.60 |
| Faithfulness | >0.78 |
| Answer Relevance | >0.75 |
| Context Precision | >0.72 |
| Overall Evaluation Score | >0.75 |
| P95 Query Latency | <4000 ms |

## Improvements Implemented

- Configurable retrieval candidate depth
- Configurable reranker candidate depth
- Weighted Reciprocal Rank Fusion
- Configurable query expansion
- Pipeline configuration consumed by the query API

## Ground-truth requirements

The database defines `chunks.id` as a UUID. Every `relevant_chunk_ids` entry is an actual chunk UUID collected from the database after corpus ingestion and approved by the user. Document UUIDs, invented values, and guessed labels are not valid substitutes.

Use `evaluation/retrieval_annotation_template.csv` as the human-readable record of each query, expected source, supporting fact, actual relevant chunk UUID, reviewer status, and approval note. The controlled corpus and ingestion/annotation procedure are documented in [`evaluation/corpus/README.md`](corpus/README.md).

## Rebuild the JSON dataset

The approved annotation template is the source of truth. Rebuild the JSON file with:

```bash
python -m evaluation.build_retrieval_dataset \
  --input evaluation/retrieval_annotation_template.csv \
  --output evaluation/retrieval_test_set.json
```

The builder rejects missing labels, duplicate query IDs, malformed or repeated chunk UUIDs, and missing required columns. It never invents chunk IDs.

## Validate the approved dataset

Run the offline schema check:

```bash
python -m tests.benchmarks.retrieval_benchmark --validate-only
```

A different dataset path can be supplied with `--dataset`. The validator rejects empty datasets, missing labels, malformed UUIDs, and duplicate relevant IDs. It does not run retrieval and does not produce quality scores.

## Run a measured sparse benchmark

A live sparse-only runner is available at `evaluation/run_sparse_retrieval_benchmark.py`. It connects to the configured PostgreSQL database, verifies that every ground-truth chunk UUID exists and belongs to the selected tenant, disables embeddings and query expansion, sets dense/metadata fusion weights to zero, and uses a pass-through reranker so no cross-encoder model is downloaded or initialized.

After pulling the approved dataset and rebuilding the API image, run from the repository root:

```bash
docker compose --env-file .env -f infra/docker-compose.yml build api
docker compose --env-file .env -f infra/docker-compose.yml up -d api
docker compose --env-file .env -f infra/docker-compose.yml exec -T api \
  python -m evaluation.run_sparse_retrieval_benchmark \
  --dataset evaluation/retrieval_test_set.json \
  --source-commit "$(git rev-parse HEAD)" \
  --ingestion-manifest evaluation/retrieval_v1_ingestion_manifest.json \
  --output - > evaluation/retrieval_results_sparse_v1.json
```

The command writes measured JSON to the host-side output file. It does not call the generation API or alter database records. The output records the run ID, source commit, ingestion source commit, corpus metadata, sparse-only configuration, per-query ranks, Hit Rate@K, MRR@K, and P95 retrieval latency.

## Remaining benchmark work

1. **Completed:** Ingest all seven CSV fixtures into the controlled local environment; each completed with one chunk.
2. **Completed:** Export the seven actual `chunks.id` UUIDs from the same database.
3. **Completed:** User approval of all seven query-to-chunk relevance mappings.
4. **Completed:** Generate and commit `evaluation/retrieval_test_set.json`.
5. **Next:** Rebuild the API image with the sparse runner included and execute the measured sparse benchmark using the command above.
6. Run dense/hybrid only after confirming an embedding provider and vectors are available.
7. Run generation evaluation and latency measurement only when their model/provider prerequisites are configured.
8. Update `evaluation/quality_final.json` only with measured values and link reproducible result artifacts.

No target is marked as achieved until it is supported by reproducible benchmark evidence.
