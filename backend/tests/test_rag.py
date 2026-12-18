"""Unit tests for the ChromaDB RAG document preparation and fallback contract."""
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


def test_empty_query_does_not_initialize_chromadb():
    assert semantic_product_ids("", [{"id": 1, "name": "Test"}]) == []


def test_empty_catalog_returns_no_candidates():
    assert semantic_product_ids("wireless headphones", []) == []
