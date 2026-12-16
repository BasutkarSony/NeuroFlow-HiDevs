# Retrieval benchmark corpus v2 (candidate set)

This is a versioned expansion of the v1 controlled corpus. It is deliberately separate from `evaluation/corpus/`, `evaluation/retrieval_test_set.json`, and the committed v1 result artifact. Do not overwrite or relabel v1.

## Contents

- `ingestion-and-chunking.csv`: extraction paths, page construction, chunk strategy selection, token windows, and identifiers.
- `retrieval-and-ranking.csv`: query processing, dense/sparse/metadata candidate sources, reciprocal-rank fusion, depth controls, and reranking.
- `tenant-and-context.csv`: tenant predicates, ground-truth ownership checks, context assembly, and provenance.
- `measurement-and-quality.csv`: metric definitions, dataset validation boundaries, hard negatives, and v1 interpretation.
- `hard-negatives/ingestion-decoys.csv`: CSV import, pagination, indexing batches, and archive identifiers that resemble ingestion/chunking concepts but do not answer the ingestion questions.
- `hard-negatives/retrieval-decoys.csv`: help-center ranking, product recommendations, analytics fusion, and vector capacity topics that resemble retrieval terminology but do not describe the NeuroFlow retrieval implementation.
- `hard-negatives/tenant-decoys.csv`: workspace access, audit provenance, UUID syntax, and chat context topics that are not sufficient proof of tenant-scoped chunk relevance.
- `hard-negatives/measurement-decoys.csv`: business hit rate, support precision, load-test latency, and classification negatives that are not the retrieval metrics under evaluation.
- `candidate_queries.csv`: 24 candidate questions with expected source, evidence anchor, and likely confounder topics. These are candidates, not approved labels.
- `annotation_template.csv`: annotation rows with intentionally blank chunk UUIDs.

## Important status

**No v2 ground truth or benchmark result is claimed.** The candidate questions must be checked against the chunks produced by the target environment. The source CSVs are controlled fixtures derived from the current repository implementation. They are not user documentation or an assertion that every configured provider is active in a deployment.

## Controlled Codespace ingestion record

The eight source fixtures were ingested into the dedicated `neuroflow-v2-benchmark` tenant on 2026-12-15. The observed run completed all eight ingestions and produced 13 stored chunks. The source branch head at ingestion was `d0e8a2aec12b78c7f4d227d24bf779f59a042d29`.

This records ingestion completion only. Chunk-level relevance annotation, independent review, and benchmark execution are still pending. Live document and chunk UUIDs remain outside the repository because they are environment-specific. Do not treat this ingestion record as approval of the 24 candidate queries or their labels.

## Fixture correction after initial ingestion

A review of provisional sparse-retrieval results found that three passages in two proposed decoy files contained information that partially answered candidate questions:
- `DEC-EVAL-04` in `hard-negatives/measurement-decoys.csv` overlapped with V2-Q21.
- `DEC-TEN-02` and `DEC-TEN-03` in `hard-negatives/tenant-decoys.csv` overlapped with V2-Q18.

Those passages were revised on 2026-12-16 in commit `a3c6abae48cbb933d1f8abecede696b4873937c2`. The original 2026-12-15 database ingestion and all diagnostics produced from it still contain the earlier passage text. Re-ingest the revised measurement and tenant decoy fixtures into the same controlled tenant, inspect their newly stored chunks, and refresh the local manifest and provisional annotations before running any new diagnostic. Do not reuse old chunk UUIDs for the revised files. The existing diagnostic metrics are historical observations for the previous fixture contents, not results for the corrected corpus.

## Ingestion and annotation workflow

1. Pull this branch into the controlled Codespace and inspect the diff.
2. Ingest all eight CSV fixtures separately into one dedicated test tenant: the four answer-bearing source fixtures and the four hard-negative decoy fixtures. Keep the ingestion IDs and credentials outside Git.
3. Wait for every ingestion to report complete. Record the exact source commit, tenant ID label (not credentials), ingestion date, extraction/page counts, and configured embedding provider in a local run note.
4. Use a read-only SQL query against the same database to export each stored chunk's UUID, parent document filename, chunk index, content, and metadata. Verify tenant ownership. Do not infer chunk IDs from document IDs, row numbers, or fixture names.
5. Inspect actual chunk text. For every candidate query, mark every chunk that directly supports the answer. Include hard negatives in the corpus, but do not label them relevant merely because they share vocabulary.
6. Remove or rewrite questions whose evidence is missing, ambiguous, or split in a way that cannot be labelled reliably. Add queries only after reviewing the actual stored chunks.
7. Populate `annotation_template.csv` with the real chunk UUIDs, reviewer identity/role, and concise evidence notes. Multiple relevant UUIDs may be separated by semicolons. A second reviewer should check the mappings where possible.
8. Generate a separate v2 JSON dataset only after the annotation template is complete. Use the existing builder with explicit input and output paths:

   ```bash
   python -m evaluation.build_retrieval_dataset \
     --input evaluation/corpus_v2/annotation_template.csv \
     --output evaluation/retrieval_test_set_v2.json
   ```

9. Run offline validation against the v2 JSON. This validates schema and UUID formatting only; the live runner must still verify that every UUID exists and belongs to the selected tenant.
10. Execute sparse-only first. Run dense/hybrid and cross-encoder evaluation only when the embedding provider, stored vectors, and reranker runtime are actually configured. Keep mode-specific output files and all unmeasured metrics null.

### Run the v2 sparse-only benchmark

After the ingestion and annotation steps are complete, create `evaluation/retrieval_v2_ingestion_manifest.json` using observed values from the run. It must include the benchmark identifier and the actual source commit, ingestion date, and corpus counts. For example (replace every null with an observed value; do not guess):

```json
{
  "benchmark": "retrieval-v2",
  "status": "ingested_and_annotated",
  "source_commit": null,
  "ingestion_date": null,
  "corpus": {
    "files": 8,
    "completed_ingestions": null,
    "total_chunks": null
  }
}
```

Once the approved annotation CSV has been converted to `evaluation/retrieval_test_set_v2.json` and offline validation passes, run from the repository root with the API, Postgres, Redis, and required dependencies already started. The one-off `compose run` mounts the host `evaluation/` directory into the container so the reviewed dataset and manifest are visible and the result JSON is written back to the host. It reuses the Compose network and environment without replacing the running API service:

```bash
docker compose --env-file .env -f infra/docker-compose.yml build api
docker compose --env-file .env -f infra/docker-compose.yml up -d api
docker compose --env-file .env -f infra/docker-compose.yml run --rm --no-deps \
  -v "$PWD/evaluation:/app/evaluation" api \
  python -m evaluation.run_sparse_retrieval_benchmark \
  --benchmark-id retrieval-v2 \
  --dataset evaluation/retrieval_test_set_v2.json \
  --source-commit "$(git rev-parse HEAD)" \
  --ingestion-manifest evaluation/retrieval_v2_ingestion_manifest.json \
  --output - > evaluation/retrieval_results_sparse_v2.json
```

The runner verifies that every labelled chunk UUID exists in the selected tenant before calculating metrics. The `--benchmark-id` value must match the manifest's `benchmark` field. The v1 default remains `retrieval-v1`, preserving the existing v1 command and result format.

### Compare retrieval depths

The runner exposes `--k` and `--sparse-k` separately. After the same reviewed v2 dataset and manifest are in place, measure at least `k=3` and `k=10` using separate result files. Keep `sparse-k` fixed at 20 so this comparison changes the returned result depth, not the candidate pool:

```bash
docker compose --env-file .env -f infra/docker-compose.yml run --rm --no-deps \
  -v "$PWD/evaluation:/app/evaluation" api \
  python -m evaluation.run_sparse_retrieval_benchmark \
  --benchmark-id retrieval-v2 \
  --dataset evaluation/retrieval_test_set_v2.json \
  --source-commit "$(git rev-parse HEAD)" \
  --ingestion-manifest evaluation/retrieval_v2_ingestion_manifest.json \
  --k 3 --sparse-k 20 \
  --output evaluation/retrieval_results_sparse_v2_at3.json

docker compose --env-file .env -f infra/docker-compose.yml run --rm --no-deps \
  -v "$PWD/evaluation:/app/evaluation" api \
  python -m evaluation.run_sparse_retrieval_benchmark \
  --benchmark-id retrieval-v2 \
  --dataset evaluation/retrieval_test_set_v2.json \
  --source-commit "$(git rev-parse HEAD)" \
  --ingestion-manifest evaluation/retrieval_v2_ingestion_manifest.json \
  --k 10 --sparse-k 20 \
  --output evaluation/retrieval_results_sparse_v2_at10.json
```

Compare Hit Rate and MRR at each `k`; do not interpret Hit Rate@10 as evidence of precision. Keep the corpus, labels, tenant, and candidate depth fixed across both runs. Record each run's latency separately and treat small-sample P95 as descriptive only.

## Chunking expectations

The CSV extractor emits Markdown table pages in blocks of up to 100 rows when a file has fewer than 1000 rows. The chunker then applies fixed-size splitting to table pages. These fixtures contain one long content row each, so they are intended to exercise multi-chunk splitting; the actual number of stored chunks depends on extraction output and chunker behavior and must be measured after ingestion. No chunk count is asserted here.

## Hard-negative design

The four answer-bearing documents deliberately cover adjacent concepts: extraction versus chunking, query expansion versus metadata filters, tenant ownership versus relevance, and Hit Rate versus precision. The four `hard-negatives/` fixtures add decoy passages about nearby but distinct concepts. They are designed to share vocabulary with candidate questions without supplying the expected answer. During annotation, inspect the actual stored chunks and confirm which decoys are genuinely confusable for each query; do not automatically label every decoy as a hard negative for every question. The candidate query's `hard_negative_topics` field is a review hint, not a relevance label. Keep the relevance labels blank until reviewers have inspected actual chunk content.

## Reproducibility and privacy

Keep v1 untouched. Store v2 source commit, ingestion manifest, dataset, per-query ranks, metrics, and output under versioned v2 names. Never commit bearer tokens, client secrets, database URLs, live ingestion IDs, or tenant-specific document/chunk UUIDs before human review. Only commit approved chunk UUID labels after confirming they are stable for the documented corpus run and safe to publish in this repository.
