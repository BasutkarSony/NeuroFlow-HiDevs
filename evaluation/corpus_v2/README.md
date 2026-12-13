# Retrieval benchmark corpus v2 (candidate set)

This is a versioned expansion of the v1 controlled corpus. It is deliberately separate from `evaluation/corpus/`, `evaluation/retrieval_test_set.json`, and the committed v1 result artifact. Do not overwrite or relabel v1.

## Contents

- `ingestion-and-chunking.csv`: extraction paths, page construction, chunk strategy selection, token windows, and identifiers.
- `retrieval-and-ranking.csv`: query processing, dense/sparse/metadata candidate sources, reciprocal-rank fusion, depth controls, and reranking.
- `tenant-and-context.csv`: tenant predicates, ground-truth ownership checks, context assembly, and provenance.
- `measurement-and-quality.csv`: metric definitions, dataset validation boundaries, hard negatives, and v1 interpretation.
- `candidate_queries.csv`: 24 candidate questions with expected source, evidence anchor, and likely confounder topics. These are candidates, not approved labels.
- `annotation_template.csv`: annotation rows with intentionally blank chunk UUIDs.

## Important status

**No v2 ground truth or benchmark result is claimed.** The candidate questions must be checked against the chunks produced by the target environment. The source CSVs are controlled fixtures derived from the current repository implementation. They are not user documentation or an assertion that every configured provider is active in a deployment.

## Ingestion and annotation workflow

1. Pull this branch into the controlled Codespace and inspect the diff.
2. Ingest each of the four CSV files separately into one dedicated test tenant. Keep the ingestion IDs and credentials outside Git.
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

## Chunking expectations

The CSV extractor emits Markdown table pages in blocks of up to 100 rows when a file has fewer than 1000 rows. The chunker then applies fixed-size splitting to table pages. These fixtures contain one long content row each, so they are intended to exercise multi-chunk splitting; the actual number of stored chunks depends on extraction output and chunker behavior and must be measured after ingestion. No chunk count is asserted here.

## Hard-negative design

The four documents deliberately cover adjacent concepts: extraction versus chunking, query expansion versus metadata filters, tenant ownership versus relevance, and Hit Rate versus precision. During annotation, identify chunks that share key terms but do not answer the question. The candidate query's `hard_negative_topics` field is a review hint, not a relevance label.

## Reproducibility and privacy

Keep v1 untouched. Store v2 source commit, ingestion manifest, dataset, per-query ranks, metrics, and output under versioned v2 names. Never commit bearer tokens, client secrets, database URLs, live ingestion IDs, or tenant-specific document/chunk UUIDs before human review. Only commit approved chunk UUID labels after confirming they are stable for the documented corpus run and safe to publish in this repository.
