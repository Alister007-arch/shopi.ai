"""Unit tests for ChromaDB RAG indexing and retrieval contracts."""
from backend.app.rag import chroma_store
from backend.app.rag.chroma_store import _document, semantic_product_ids


def test_document_contains_catalog_context():
    product = {
        "id": 7,
        "name": "Noise Cancelling Headphones",
        "brand": "SonicWave",
        "category": "electronics",
        "subcategory": "audio",
        "description": "Wireless over-ear headphones for travel.",
        "specifications": "Active noise cancellation; 30-hour battery",
        "attributes": {"connectivity": "Bluetooth"},
        "badge": "Best Seller",
        "is_organic": False,
    }
    document = _document(product)
    assert "Noise Cancelling Headphones" in document
    assert "Active noise cancellation" in document
    assert "Bluetooth" in document
    assert "electronics" in document


def test_document_handles_json_attributes():
    document = _document({"id": 1, "name": "Laptop", "attributes": '{"ram":"32GB"}'})
    assert "32GB" in document


def test_empty_query_does_not_initialize_chromadb(monkeypatch):
    monkeypatch.setattr(chroma_store, "_get_collection", lambda: (_ for _ in ()).throw(AssertionError("must not initialize")))
    assert semantic_product_ids("", [{"id": 1, "name": "Test"}]) == []


def test_empty_catalog_returns_no_candidates(monkeypatch):
    monkeypatch.setattr(chroma_store, "_get_collection", lambda: (_ for _ in ()).throw(AssertionError("must not initialize")))
    assert semantic_product_ids("wireless headphones", []) == []


class FakeCollection:
    def count(self):
        return 3

    def query(self, **kwargs):
        assert kwargs["query_texts"] == ["wireless headphones"]
        return {"ids": [["7", "8", "9"]], "distances": [[0.12, 0.74, 0.91]]}


def test_semantic_retrieval_applies_configured_distance_threshold(monkeypatch):
    collection = FakeCollection()
    sync_calls = []
    monkeypatch.setattr(chroma_store, "_get_collection", lambda: collection)
    monkeypatch.setattr(chroma_store, "_sync_catalog", lambda c, products: sync_calls.append(len(products)))
    monkeypatch.setattr(chroma_store, "_LAST_SYNC_AT", 0.0)
    monkeypatch.setenv("CHROMA_MAX_DISTANCE", "0.75")
    monkeypatch.setenv("CHROMA_SYNC_INTERVAL_SECONDS", "60")

    result = semantic_product_ids(
        "wireless headphones",
        [{"id": 7}, {"id": 8}, {"id": 9}],
        top_k=3,
    )

    assert result == [7, 8]
    assert sync_calls == [3]


def test_semantic_index_sync_is_cached_between_searches(monkeypatch):
    collection = FakeCollection()
    sync_calls = []
    monkeypatch.setattr(chroma_store, "_get_collection", lambda: collection)
    monkeypatch.setattr(chroma_store, "_sync_catalog", lambda c, products: sync_calls.append(len(products)))
    monkeypatch.setattr(chroma_store, "_LAST_SYNC_AT", 999999999.0)
    monkeypatch.setenv("CHROMA_SYNC_INTERVAL_SECONDS", "60")

    semantic_product_ids("wireless headphones", [{"id": 7}], top_k=1)

    assert sync_calls == []
