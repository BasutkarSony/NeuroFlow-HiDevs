# NeuroFlow Retrieval Benchmark

## Final Status

Status: Not measurable.

The repository does not contain a reviewed retrieval ground-truth dataset with real `relevant_chunk_ids`, so final retrieval quality cannot be calculated without inventing evidence. The values in `evaluation/quality_final.json` therefore remain null.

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

Use `evaluation/retrieval_annotation_template.csv` to record the query, expected source, supporting fact, actual relevant chunk UUIDs, reviewer, and notes. The template's blank ID fields are intentional until ingestion and annotation have taken place.

The controlled corpus and ingestion/annotation procedure are documented in [`evaluation/corpus/README.md`](corpus/README.md).

## Build the JSON dataset from reviewed annotations

The annotation template is the source of truth for human review. After every row has been reviewed and populated with actual chunk UUIDs, convert it into the benchmark JSON format with:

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

## Required next benchmark

1. Ingest each CSV in the controlled corpus into a running NeuroFlow environment.
2. Wait for each ingestion to complete and confirm non-zero chunk counts.
3. Collect actual `chunks.id` UUIDs from the same database.
4. Have a reviewer verify every query-to-chunk relevance label.
5. Version the approved JSON dataset.
6. Run sparse-only and, when embeddings are available, dense/hybrid retrieval benchmarks.
7. Run generation evaluation and latency measurement under a documented environment.
8. Update `evaluation/quality_final.json` only with measured values and link reproducible result artifacts.

No target is marked as achieved until it is supported by reproducible benchmark evidence.
