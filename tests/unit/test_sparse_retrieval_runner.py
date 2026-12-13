import asyncio
import json
from types import SimpleNamespace

import pytest

from evaluation.run_sparse_retrieval_benchmark import (
    PassThroughReranker,
    load_dataset,
    load_ingestion_manifest,
    percentile,
)

CHUNK_ID = "20fe968e-34d5-4af8-b678-caf81f3efe93"


def test_load_dataset_accepts_real_uuid_labels(tmp_path):
    path = tmp_path / "dataset.json"
    expected = [{"query": "chunking overlap", "relevant_chunk_ids": [CHUNK_ID]}]
    path.write_text(json.dumps(expected), encoding="utf-8")
    assert load_dataset(str(path)) == expected


@pytest.mark.parametrize(
    "content",
    [
        "[]",
        '[{"query":"missing ids","relevant_chunk_ids":[]}]',
        '[{"query":"bad uuid","relevant_chunk_ids":["not-a-uuid"]}]',
        '[{"query":"","relevant_chunk_ids":["' + CHUNK_ID + '"]}]',
    ],
)
def test_load_dataset_rejects_invalid_input(tmp_path, content):
    path = tmp_path / "dataset.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        load_dataset(str(path))


def test_load_dataset_rejects_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_dataset(str(tmp_path / "missing.json"))


def test_sparse_runner_percentile_interpolates():
    assert percentile([10.0, 20.0, 30.0, 40.0], 0.95) == pytest.approx(38.5)


def test_pass_through_reranker_preserves_sparse_order():
    reranker = PassThroughReranker()
    candidates = [
        SimpleNamespace(chunk_id="first"),
        SimpleNamespace(chunk_id="second"),
    ]
    result = asyncio.run(reranker.rerank("query", candidates, top_k=1))
    assert [item.chunk_id for item in result] == ["first"]


def test_load_ingestion_manifest_accepts_matching_benchmark_id(tmp_path):
    path = tmp_path / "manifest.json"
    payload = {"benchmark": "retrieval-v1", "source_commit": "abc"}
    path.write_text(json.dumps(payload), encoding="utf-8")
    manifest = load_ingestion_manifest(str(path), "retrieval-v1")
    assert manifest["source_commit"] == "abc"


def test_load_ingestion_manifest_rejects_wrong_benchmark(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"benchmark": "other"}), encoding="utf-8")
    with pytest.raises(ValueError, match="retrieval-v1"):
        load_ingestion_manifest(str(path), "retrieval-v1")


def test_load_ingestion_manifest_accepts_retrieval_v2(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(
        json.dumps({"benchmark": "retrieval-v2", "status": "pending"}),
        encoding="utf-8",
    )

    manifest = load_ingestion_manifest(str(path), "retrieval-v2")
    assert manifest["benchmark"] == "retrieval-v2"


def test_load_ingestion_manifest_rejects_v1_manifest_for_v2_run(tmp_path):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({"benchmark": "retrieval-v1"}), encoding="utf-8")

    with pytest.raises(ValueError, match="does not describe retrieval-v2"):
        load_ingestion_manifest(str(path), "retrieval-v2")
