import argparse
import json
import math
import time
import uuid
from pathlib import Path
from typing import Any


def validate_dataset(dataset: Any) -> list[dict[str, Any]]:
    """Validate manually labelled examples against the UUID chunk-ID schema."""
    if not isinstance(dataset, list) or not dataset:
        raise ValueError("The retrieval evaluation dataset must be a non-empty list.")

    validated = []
    for index, item in enumerate(dataset):
        if not isinstance(item, dict):
            raise ValueError(f"Dataset item {index} must be an object.")

        query = item.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError(f"Dataset item {index} must contain a non-empty query.")

        relevant_ids = item.get("relevant_chunk_ids")
        if not isinstance(relevant_ids, list) or not relevant_ids:
            raise ValueError(
                f"Dataset item {index} must contain non-empty relevant_chunk_ids."
            )

        normalized_ids = []
        for chunk_id in relevant_ids:
            if not isinstance(chunk_id, str) or not chunk_id.strip():
                raise ValueError(
                    f"Dataset item {index} relevant_chunk_ids must contain UUID strings."
                )
            try:
                normalized_ids.append(str(uuid.UUID(chunk_id)))
            except ValueError as exc:
                raise ValueError(
                    f"Dataset item {index} contains an invalid chunk UUID: {chunk_id!r}."
                ) from exc

        if len(set(normalized_ids)) != len(normalized_ids):
            raise ValueError(
                f"Dataset item {index} contains duplicate relevant chunk UUIDs."
            )

        validated_item = dict(item)
        validated_item["relevant_chunk_ids"] = normalized_ids
        validated.append(validated_item)

    return validated


async def benchmark(
    pipeline,
    dataset: list[dict[str, Any]],
    k: int = 10,
) -> dict[str, Any]:
    if k < 1:
        raise ValueError("k must be greater than zero.")

    dataset = validate_dataset(dataset)
    hits = 0
    reciprocal_ranks = []
    precisions = []
    recalls = []
    latencies = []

    for item in dataset:
        started = time.perf_counter()
        result = await pipeline.retrieve(item["query"], k=k)
        latencies.append((time.perf_counter() - started) * 1000)

        if not isinstance(result, dict) or not isinstance(result.get("chunks_used"), list):
            raise ValueError("Retrieval pipeline must return a chunks_used list.")

        chunks = result["chunks_used"][:k]
        if any(not hasattr(chunk, "chunk_id") for chunk in chunks):
            raise ValueError("Every retrieved chunk must expose a chunk_id.")

        relevant = set(item["relevant_chunk_ids"])
        retrieved_ids = [str(chunk.chunk_id) for chunk in chunks]
        rank = next(
            (
                index
                for index, chunk_id in enumerate(retrieved_ids, start=1)
                if chunk_id in relevant
            ),
            None,
        )
        retrieved_relevant = set(retrieved_ids) & relevant

        if rank is not None:
            hits += 1
            reciprocal_ranks.append(1.0 / rank)
        else:
            reciprocal_ranks.append(0.0)

        precisions.append(len(retrieved_relevant) / k)
        recalls.append(len(retrieved_relevant) / len(relevant))

    total = len(dataset)
    return {
        "test_count": total,
        "k": k,
        "hit_rate_at_k": hits / total,
        "mrr_at_k": sum(reciprocal_ranks) / total,
        "precision_at_k": sum(precisions) / total,
        "recall_at_k": sum(recalls) / total,
        "p95_latency_ms": percentile(latencies, 0.95),
    }


def percentile(values: list[float], p: float) -> float:
    if not 0.0 <= p <= 1.0:
        raise ValueError("p must be between 0 and 1.")
    if not values:
        return 0.0
    if any(not math.isfinite(value) for value in values):
        raise ValueError("Percentile values must all be finite.")

    ordered = sorted(values)
    position = (len(ordered) - 1) * p
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower

    return ordered[lower] + (ordered[upper] - ordered[lower]) * fraction


def load_dataset(
    path: str = "evaluation/retrieval_test_set.json",
) -> list[dict[str, Any]]:
    file = Path(path)
    if not file.is_file():
        raise FileNotFoundError(f"Retrieval dataset not found: {path}")

    try:
        dataset = json.loads(file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Retrieval dataset is not valid JSON: {path}") from exc

    return validate_dataset(dataset)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate manually labelled NeuroFlow retrieval benchmark data."
    )
    parser.add_argument(
        "--dataset",
        default="evaluation/retrieval_test_set.json",
        help="Path to the reviewed retrieval ground-truth JSON dataset.",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate the dataset without running retrieval or claiming quality scores.",
    )
    args = parser.parse_args(argv)

    if not args.validate_only:
        parser.error(
            "Only offline dataset validation is available from this command. "
            "Run benchmark() with a configured RetrievalPipeline in a controlled "
            "environment to measure retrieval quality."
        )

    try:
        dataset = load_dataset(args.dataset)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Retrieval benchmark validation failed: {exc}\n")

    print(
        f"Validated {len(dataset)} reviewed retrieval examples "
        f"with {sum(len(item['relevant_chunk_ids']) for item in dataset)} "
        "relevant chunk labels."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
