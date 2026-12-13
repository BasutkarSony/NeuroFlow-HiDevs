# NeuroFlow Retrieval Benchmark

## Final Status

Status: Ground-truth candidates collected; human review pending; metrics not measurable.

The controlled corpus was ingested in the local NeuroFlow environment on 2026-12-13. Seven real database chunk UUIDs were exported, one for each CSV fixture, and added to the annotation template as evidence-backed candidate labels. These labels are not yet human-approved: reviewer fields remain blank and each row records that sign-off is pending. The benchmark JSON has deliberately not been generated, and no retrieval or generation scores are claimed. The values in `evaluation/quality_final.json` therefore remain null.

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

The database defines `chunks.id` as a UUID. Every `relevant_chunk_ids` entry must therefore be an actual chunk UUID collected from the database after corpus ingestion and approved by a human reviewer. Document UUIDs, invented values, and guessed labels are not valid substitutes.

Use `evaluation/retrieval_annotation_template.csv` to record the query, expected source, supporting fact, actual relevant chunk UUIDs, reviewer, and notes. The template contains actual chunk UUID candidates collected after ingestion. They remain provisional until a reviewer signs off.

The controlled corpus and ingestion/annotation procedure are documented in [`evaluation/corpus/README.md`](corpus/README.md).

## Build the JSON dataset from reviewed annotations

The annotation template is the source of truth for human review. Candidate chunk UUIDs are now populated from the completed ingestion export. A reviewer must inspect each stored chunk, confirm or correct each mapping, and fill the reviewer/notes fields before converting the CSV into benchmark JSON with:

```bash
python -m evaluation.build_retrieval_dataset \
  --input evaluation/retrieval_annotation_template.csv \
  --output evaluation/retrieval_test_set.json
```

The builder rejects missing labels, duplicate query IDs, malformed or repeated chunk UUIDs, and missing required columns. It never invents chunk IDs. It creates the JSON file only after the complete CSV passes validation.

## Validate a reviewed dataset

After annotation, export the reviewed labels to `evaluation/retrieval_test_set.json`:

```json
[
  {
    "query": "What is the maximum supported file upload size?",
    "relevant_chunk_ids": ["<actual-chunk-uuid>"]
  }
]
```

Replace the placeholder with the real UUID returned by the database. Then run the offline schema check:

```bash
python -m tests.benchmarks.retrieval_benchmark --validate-only
```

A different dataset path can be supplied with `--dataset`. The validator rejects empty datasets, missing labels, malformed UUIDs, and duplicate relevant IDs. It does not run retrieval and does not produce quality scores.

## Run a measured benchmark

The asynchronous `benchmark(pipeline, dataset, k=10)` function in `tests/benchmarks/retrieval_benchmark.py` measures Hit Rate@K, MRR@K, and P95 retrieval latency when supplied with a configured `RetrievalPipeline` and reviewed dataset. Run it only in a controlled environment with the target corpus ingested and the intended tenant, embedding provider, and reranker configuration selected. Record the source commit and configuration with the result.

The repository currently has no live API URL or credentials wired into a standalone benchmark command. The CI workflow therefore validates the benchmark logic with unit tests; it does not claim live retrieval metrics.

## Sparse-only benchmark runner

A live sparse-only runner is available at `evaluation/run_sparse_retrieval_benchmark.py`. It connects to the configured PostgreSQL database, verifies that every ground-truth chunk UUID exists and belongs to the selected tenant, disables embeddings and query expansion, sets dense/metadata fusion weights to zero, and uses a pass-through reranker so no cross-encoder model is downloaded or initialized.

After the human reviewer signs off the annotation CSV and the JSON dataset has been generated, rebuild the API image so the evaluation tooling is included, then run from the repository root:

```bash
docker compose --env-file .env -f infra/docker-compose.yml build api
docker compose --env-file .env -f infra/docker-compose.yml up -d api
docker compose --env-file .env -f infra/docker-compose.yml exec -T api \
  python -m evaluation.run_sparse_retrieval_benchmark \
  --dataset evaluation/retrieval_test_set.json \
  --source-commit "$(git rev-parse HEAD)" \
  --output - > evaluation/retrieval_results_sparse_v1.json
```

The command writes measured JSON to the host-side output file. It does not call the generation API or alter database records. The output records the run ID, source commit, sparse-only configuration, per-query ranks, Hit Rate@K, MRR@K, and P95 retrieval latency.

## Required next benchmark

1. **Completed:** Ingest all seven CSV fixtures into the controlled local environment; each completed with one chunk.
2. **Completed:** Export the seven actual `chunks.id` UUIDs from the same database.
3. **In progress:** Have a reviewer inspect the stored content and confirm or correct all seven candidate relevance mappings in the annotation template.
4. Generate and validate `evaluation/retrieval_test_set.json` only after reviewer sign-off.
5. Rebuild the API image with the sparse runner included and execute the measured sparse benchmark using the documented command above.
6. Run dense/hybrid only after confirming an embedding provider and vectors are available.
7. Run generation evaluation and latency measurement only when their model/provider prerequisites are configured.
8. Update `evaluation/quality_final.json` only with measured values and link reproducible result artifacts.

No target is marked as achieved until it is supported by reproducible benchmark evidence.
