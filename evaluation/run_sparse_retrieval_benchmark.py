"""Run a reproducible sparse-only retrieval benchmark against a live NeuroFlow DB.

This runner deliberately avoids embedding providers and cross-encoder downloads.
It validates tenant ownership of every ground-truth chunk before measuring results.
"""

import argparse
import asyncio
import json
import math
import uuid
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any

import asyncpg

from config import get_settings
from pipelines.retrieval.fusion import RetrievalResult
from pipelines.retrieval.pipeline import RetrievalPipeline


class PassThroughReranker:
    """Keep sparse retrieval order unchanged; do not load a cross-encoder model."""

    async def rerank(
        self,
        query: str,
        candidates: list[RetrievalResult],
        top_k: int = 10,
    ) -> list[RetrievalResult]:
        del query
        return candidates[:top_k]


def load_dataset(path: str) -> list[dict[str, Any]]:
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"Reviewed benchmark dataset not found: {path}")
    try:
        data = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Benchmark dataset is not valid JSON: {path}") from exc
    if not isinstance(data, list) or not data:
        raise ValueError("Benchmark dataset must be a non-empty JSON array.")

    validated = []
    for index, item in enumerate(data):
        if not isinstance(item, dict):
            raise ValueError(f"Dataset item {index} must be an object.")
        query = item.get("query")
        ids = item.get("relevant_chunk_ids")
        if not isinstance(query, str) or not query.strip():
            raise ValueError(f"Dataset item {index} has no query.")
        if not isinstance(ids, list) or not ids:
            raise ValueError(f"Dataset item {index} has no relevant_chunk_ids.")
        normalized = []
        for raw_id in ids:
            try:
                normalized.append(str(uuid.UUID(raw_id)))
            except (ValueError, TypeError, AttributeError) as exc:
                raise ValueError(
                    f"Dataset item {index} contains an invalid chunk UUID: {raw_id!r}"
                ) from exc
        if len(set(normalized)) != len(normalized):
            raise ValueError(f"Dataset item {index} contains duplicate chunk UUIDs.")
        validated.append({"query": query.strip(), "relevant_chunk_ids": normalized})
    return validated


def load_ingestion_manifest(path: str, benchmark_id: str) -> dict[str, Any]:
    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(f"Ingestion manifest not found: {path}")
    try:
        manifest = json.loads(source.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Ingestion manifest is not valid JSON: {path}") from exc
    if not isinstance(manifest, dict) or manifest.get("benchmark") != benchmark_id:
        raise ValueError(
            f"Ingestion manifest does not describe {benchmark_id}."
        )
    return manifest


def precision_recall_at_k(
    retrieved_chunk_ids: list[str],
    relevant_chunk_ids: list[str],
    k: int,
) -> tuple[float, float]:
    """Return precision@k and recall@k for one query."""
    if k < 1:
        raise ValueError("k must be greater than zero.")
    relevant = set(relevant_chunk_ids)
    if not relevant:
        raise ValueError("At least one relevant chunk ID is required.")
    retrieved = retrieved_chunk_ids[:k]
    relevant_retrieved = len(set(retrieved) & relevant)
    return relevant_retrieved / k, relevant_retrieved / len(relevant)


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        raise ValueError("Cannot calculate a percentile from no measurements.")
    if not 0 <= fraction <= 1 or any(not math.isfinite(value) for value in values):
        raise ValueError("Invalid percentile input.")
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


async def verify_ground_truth(
    db: asyncpg.Pool,
    dataset: list[dict[str, Any]],
    client_id: str,
) -> None:
    expected = {
        chunk_id
        for item in dataset
        for chunk_id in item["relevant_chunk_ids"]
    }
    rows = await db.fetch(
        """
        SELECT c.id::text AS chunk_id
        FROM chunks AS c
        JOIN documents AS d ON d.id = c.document_id
        WHERE c.id = ANY($1::uuid[])
          AND d.metadata->>'client_id' = $2
        """,
        list(expected),
        client_id,
    )
    found = {row["chunk_id"] for row in rows}
    missing = sorted(expected - found)
    if missing:
        raise ValueError(
            "Ground-truth UUIDs are missing or do not belong to the selected tenant: "
            + ", ".join(missing)
        )


async def run(args: argparse.Namespace) -> dict[str, Any]:
    settings = get_settings()
    client_id = args.client_id or settings.auth_client_id
    dataset = load_dataset(args.dataset)
    ingestion_manifest = load_ingestion_manifest(
        args.ingestion_manifest, args.benchmark_id
    )
    started_at = datetime.now(UTC).isoformat()
    db = await asyncpg.create_pool(
        dsn=settings.postgres_dsn,
        min_size=1,
        max_size=5,
        command_timeout=60,
    )
    try:
        await verify_ground_truth(db, dataset, client_id)
        pipeline = RetrievalPipeline(
            db=db,
            client_id=client_id,
            embedding_provider=None,
            reranker=PassThroughReranker(),
            dense_k=20,
            sparse_k=args.sparse_k,
            metadata_k=20,
            candidate_k=args.sparse_k,
            reranker_candidate_k=args.sparse_k,
            query_expansion=False,
            fusion_k=60,
            fusion_weights=[0.0, 1.0, 0.0],
            token_budget=4000,
        )

        latencies = []
        hits = 0
        reciprocal_ranks = []
        precisions = []
        recalls = []
        details = []
        for item in dataset:
            started = perf_counter()
            result = await pipeline.retrieve(item["query"], k=args.k)
            latencies.append((perf_counter() - started) * 1000)
            chunks = result.get("chunks_used", [])
            relevant = set(item["relevant_chunk_ids"])
            rank = next(
                (
                    position
                    for position, chunk in enumerate(chunks, start=1)
                    if str(chunk.chunk_id) in relevant
                ),
                None,
            )
            if rank is None:
                reciprocal_ranks.append(0.0)
            else:
                hits += 1
                reciprocal_ranks.append(1.0 / rank)
            returned_ids = [str(chunk.chunk_id) for chunk in chunks]
            precision, recall = precision_recall_at_k(
                returned_ids, item["relevant_chunk_ids"], args.k
            )
            precisions.append(precision)
            recalls.append(recall)
            details.append(
                {
                    "query": item["query"],
                    "hit": rank is not None,
                    "rank": rank,
                    "precision_at_k": precision,
                    "recall_at_k": recall,
                    "returned_chunk_ids": returned_ids,
                }
            )

        total = len(dataset)
        return {
            "benchmark": args.benchmark_id,
            "mode": "sparse_only",
            "status": "measured",
            "run_id": str(uuid.uuid4()),
            "started_at": started_at,
            "source_commit": args.source_commit,
            "ingestion_source_commit": ingestion_manifest.get("source_commit"),
            "ingestion_date": ingestion_manifest.get("ingestion_date"),
            "ingestion_manifest": args.ingestion_manifest,
            "corpus": ingestion_manifest.get("corpus"),
            "tenant_client_id": client_id,
            "dataset": args.dataset,
            "test_count": total,
            "k": args.k,
            "retrieval_config": {
                "embedding_provider": None,
                "dense_weight": 0.0,
                "sparse_weight": 1.0,
                "metadata_weight": 0.0,
                "query_expansion": False,
                "reranker": "pass-through (disabled)",
                "sparse_k": args.sparse_k,
            },
            "metrics": {
                "hit_rate_at_k": hits / total,
                "mrr_at_k": sum(reciprocal_ranks) / total,
                "precision_at_k": sum(precisions) / total,
                "recall_at_k": sum(recalls) / total,
                "p95_latency_ms": percentile(latencies, 0.95),
            },
            "details": details,
        }
    finally:
        await db.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark-id", default="retrieval-v1")
    parser.add_argument("--dataset", default="evaluation/retrieval_test_set.json")
    parser.add_argument("--source-commit", required=True)
    parser.add_argument(
        "--ingestion-manifest",
        default="evaluation/retrieval_v1_ingestion_manifest.json",
    )
    parser.add_argument("--client-id", default=None)
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--sparse-k", type=int, default=20)
    parser.add_argument("--output", default="-", help="JSON output path, or - for stdout.")
    args = parser.parse_args()
    if args.k < 1 or args.sparse_k < 1:
        parser.error("--k and --sparse-k must be greater than zero.")
    try:
        result = asyncio.run(run(args))
    except (OSError, ValueError, asyncpg.PostgresError) as exc:
        parser.exit(1, f"Sparse retrieval benchmark failed: {exc}\n")

    rendered = json.dumps(result, indent=2) + "\n"
    if args.output == "-":
        print(rendered, end="")
    else:
        destination = Path(args.output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(rendered, encoding="utf-8")
        print(f"Sparse retrieval results written to {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
