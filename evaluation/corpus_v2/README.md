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

**No human-approved v2 ground truth or publishable benchmark result is claimed.** The candidate questions and all AI-assisted chunk labels remain provisional until independently reviewed against the stored chunks. The source CSVs are controlled fixtures derived from the current repository implementation. They are not user documentation or an assertion that every configured provider is active in a deployment.

## Controlled Codespace ingestion record

The eight source fixtures were ingested into the dedicated `neuroflow-v2-benchmark` tenant on 2026-12-15. The observed run completed all eight ingestions and produced 13 stored chunks. The source branch head at ingestion was `d0e8a2aec12b78c7f4d227d24bf779f59a042d29`.

This records ingestion completion only. The original ingestion is historical and was superseded for diagnostics by a corrected r2 ingestion after the decoy revisions described below. Live document and chunk UUIDs remain outside the repository because they are environment-specific. Do not treat ingestion completion as approval of the 24 candidate queries or their labels.

## Fixture correction after initial ingestion

A review of provisional sparse-retrieval results found that three passages in two proposed decoy files contained information that partially answered candidate questions:
- `DEC-EVAL-04` in `hard-negatives/measurement-decoys.csv` overlapped with V2-Q21.
- `DEC-TEN-02` and `DEC-TEN-03` in `hard-negatives/tenant-decoys.csv` overlapped with V2-Q18.

Those passages were revised on 2026-12-16 in commit `a3c6abae48cbb933d1f8abecede696b4873937c2`. The original 2026-12-15 database ingestion and its diagnostics contain the earlier passage text. The corrected eight-fixture corpus was subsequently re-ingested into the isolated `neuroflow-v2-benchmark-r2` tenant on 2026-12-16 from source commit `6922159153b162cb75740023aa843b1256d1d242`; all eight ingestions completed and produced 13 chunks. The local manifest and provisional annotations were rebuilt from the corrected stored chunks. Environment-specific document and chunk UUIDs remain uncommitted. The r2 ingestion record supersedes the original ingestion for exploratory diagnostics, but does not approve the labels.

## Exploratory diagnostic findings (provisional)

The corrected r2 corpus was used for read-only sparse-ranking diagnostics over the 24 candidate queries. The local dataset and labels were AI-assisted and have not received independent human review; therefore, the following are engineering observations only, not approved benchmark claims.

- Existing sparse ordering: provisional Hit@3 23/24 (0.9583), MRR@3 0.8056; Hit@10 24/24 (1.0000), MRR@10 0.8139.
- Ordering by strict match, then matched query-term count, then PostgreSQL rank improved Q21 from rank 5 to 4, but moved Q18 from rank 2 to 5 and reduced Hit@3 to 22/24. It was rejected.
- PostgreSQL score-first with matched-term coverage as a tie-breaker, and experimental 1%, 5%, and 10% coverage boosts, did not improve the result. Q21 remained at rank 5; Q18 moved from rank 2 to 3; MRR was lower than the existing ordering.
- Decision: retain the current retrieval implementation. No application code or ranking behavior is changed by this corpus PR. Revisit ranking only with independently reviewed labels and a stronger relevance signal.

The diagnostics used sparse-only retrieval with the corrected r2 tenant and a fixed candidate depth. They are not a substitute for independent annotation review, broader evaluation, or a production-quality retrieval benchmark.

## Annotation build guard

`evaluation.build_retrieval_dataset` now fails closed unless every row has:

- a non-empty `reviewer` value;
- non-empty evidence `notes`;
- a reviewer value that is not marked `AI-assisted`, `provisional`, `pending`, or `unreviewed`;
- at least one valid, non-duplicate relevant chunk UUID.

This is a workflow guard, not proof of reviewer identity or independent review quality. Reviewers must still inspect the stored chunk text, verify tenant ownership, and record defensible evidence. The live benchmark runner independently verifies that labelled UUIDs exist in the selected tenant.

V2-Q06 was also narrowed to match the stored fixture evidence: all-table pages use fixed-size; otherwise an `h1` page selects hierarchical; otherwise more than 50 pages select semantic; remaining pages use fixed-size. The empty-page branch is intentionally excluded because it is not documented by the stored fixture chunks.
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
