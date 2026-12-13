import pytest

from pipelines.retrieval.context_assembler import ContextAssembler
from pipelines.retrieval.fusion import RetrievalResult


@pytest.mark.parametrize(
    ("metadata", "expected_source", "expected_page"),
    [
        (
            '{"filename": "chunking-strategy.csv", "page_number": 3}',
            "chunking-strategy.csv",
            "3",
        ),
        (
            {"filename": "ingestion-lifecycle.csv", "page": 2},
            "ingestion-lifecycle.csv",
            "2",
        ),
    ],
)
def test_context_assembler_accepts_dict_and_json_string_metadata(
    metadata,
    expected_source,
    expected_page,
):
    chunk = RetrievalResult(
        chunk_id="chunk-1",
        content="The ingestion process stores source metadata.",
        metadata=metadata,
    )

    result = ContextAssembler().assemble([chunk])

    assert result["sources"] == [expected_source]
    assert f"{expected_source}, page {expected_page}" in result["context"]
    assert result["chunks_used"] == [chunk]


@pytest.mark.parametrize("metadata", ["not-json", "[]", None])
def test_context_assembler_falls_back_for_invalid_metadata(metadata):
    chunk = RetrievalResult(
        chunk_id="chunk-2",
        content="A valid chunk without usable metadata.",
        metadata=metadata,
    )

    result = ContextAssembler().assemble([chunk])

    assert result["sources"] == ["document_1"]
    assert "document_1, page ?" in result["context"]
    assert result["chunks_used"] == [chunk]
