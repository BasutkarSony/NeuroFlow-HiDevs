# NeuroFlow Retrieval Benchmark

## Current status

**Sparse-only retrieval v1: measured.** The approved seven-query dataset was executed against the controlled seven-chunk corpus on 2026-12-13. The measured result is committed in [`retrieval_results_sparse_v1.json`](retrieval_results_sparse_v1.json).

| Metric | Measured result | Target | Status |
|---|---:|---:|---|
| Hit Rate@10 | 1.0000 (100%) | >0.80 | Meets target |
| MRR@10 | 0.9048 (90.48%) | >0.60 | Meets target |
| P95 retrieval latency | 148.32 ms | <4000 ms | Meets target |

Run ID: `87ef68fb-37e6-491a-857f-27d9f0c72062`  
Benchmark source commit: `ae930ee8fdbd3e7f42dee2209ee512c553cca7fb`  
Ingestion source commit: `39f60a4013ed85ab0a5aa5e2421c852d30e5bdb9`  
Corpus: 7 CSV files, 7 completed ingestions, 1 chunk per file (7 chunks total).  
Dataset: `evaluation/retrieval_test_set.json` (7 approved queries).

### Interpretation and limitations

All seven queries retrieved their approved relevant chunk within the top 10. Six relevant chunks ranked first; one ranked third, producing MRR@10 of 0.9048.

This is a **small controlled sparse-retrieval baseline**, not evidence of production-scale retrieval quality. The corpus contains only seven chunks, and the broad-query fallback can return several or all corpus chunks. Hit Rate@10 therefore demonstrates recall on this fixture but does not establish precision, ranking quality on a large corpus, or generalization to unseen documents. The measured latency is retrieval-only for this run; it is not end-to-end answer latency.

The run used no embedding provider, dense weight 0, sparse weight 1, metadata weight 0, query expansion disabled, and a pass-through reranker. Dense/hybrid retrieval, cross-encoder reranking, and generation evaluation were not measured. Their metrics remain null.

## Ranking-quality metrics

New benchmark runs also report:

- **Precision@K:** relevant unique chunks returned in the top K divided by K. This penalizes broad retrieval that returns many irrelevant chunks.
- **Recall@K:** relevant unique chunks returned in the top K divided by the number of labelled relevant chunks for that query.
- **Hit Rate@K:** fraction of queries with at least one relevant chunk in the top K.
- **MRR@K:** mean reciprocal rank of the first relevant chunk.

Precision and recall are macro-averaged across queries. Precision uses K as its denominator even when fewer than K chunks are returned. Existing committed v1 results predate these metrics; do not backfill or estimate them. Rerun the live benchmark against the same approved dataset to obtain measured values.

## Target metrics

| Metric | Target |
|---|---:|
| Retrieval Hit Rate@10 | >0.80 |
| Retrieval MRR@10 | >0.60 |
| Faithfulness | >0.78 |
| Answer Relevance | >0.75 |
| Context Precision | >0.72 |
| Overall Evaluation Score | >0.75 |
| P95 query latency | <4000 ms |

The sparse-only results meet the numeric retrieval targets on this controlled fixture. Do not interpret that as the overall evaluation targets being met.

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

## Reproduce the sparse benchmark

The live sparse-only runner is available at `evaluation/run_sparse_retrieval_benchmark.py`. It connects to the configured PostgreSQL database, verifies that every ground-truth chunk UUID exists and belongs to the selected tenant, disables embeddings and query expansion, sets dense/metadata fusion weights to zero, and uses a pass-through reranker so no cross-encoder model is downloaded or initialized.

After pulling the current main branch and rebuilding the API image, run from the repository root:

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

The output records the run ID, source commit, ingestion source commit, corpus metadata, sparse-only configuration, per-query ranks, Hit Rate@K, MRR@K, and P95 retrieval latency. Do not overwrite the committed reference result without preserving the prior run.

## Remaining work

1. **Completed:** Ingest the seven controlled CSV fixtures and export actual chunk UUIDs.
2. **Completed:** User approval of all seven query-to-chunk relevance mappings.
3. **Completed:** Commit the reproducible ground-truth JSON dataset.
4. **Completed:** Implement and execute the sparse-only benchmark; commit its measured output.
5. **Next:** Expand the evaluation corpus and query set to test ranking quality and precision beyond a seven-chunk fixture; include hard negatives and more varied natural-language queries.
6. Run dense/hybrid retrieval only after confirming an embedding provider and stored vectors are available.
7. Measure cross-encoder reranking separately when its model/runtime prerequisites are available.
8. Run generation evaluation and end-to-end latency measurement only when the required model/provider is configured.
9. Keep every unmeasured metric null. Update this document and `evaluation/quality_final.json` only with reproducible measurements.

No overall evaluation or production-readiness claim is made from this sparse-only baseline.
