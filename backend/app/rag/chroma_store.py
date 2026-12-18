"""Persistent ChromaDB-backed semantic retrieval for Trovi's product catalog.

SQLite remains the source of truth for product details, prices, stock and filters.
ChromaDB supplies ranked candidate IDs; final records are always reloaded from SQL.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List

logger = logging.getLogger("trovi.rag")
_LOCK = threading.RLock()
_CLIENT = None
_COLLECTION = None
_LAST_SYNC_AT = 0.0


def _persist_directory() -> str:
    configured = os.getenv("CHROMA_PERSIST_DIRECTORY")
    if configured:
        return os.path.abspath(configured)
    return os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "..", "data", "chroma")
    )


def _document(product: Dict[str, Any]) -> str:
    """Build a searchable document from verified catalog fields."""
    attributes: Any = product.get("attributes") or {}
    if isinstance(attributes, str):
        try:
            attributes = json.loads(attributes)
        except (TypeError, ValueError):
            pass
    fields = [
        f"Product: {product.get('name', '')}",
        f"Brand: {product.get('brand', '')}",
        f"Category: {product.get('category', '')}",
        f"Subcategory: {product.get('subcategory', '')}",
        f"Description: {product.get('description', '') or ''}",
        f"Specifications: {product.get('specifications', '') or ''}",
        f"Attributes: {json.dumps(attributes, ensure_ascii=False, sort_keys=True, default=str)}",
        f"Badge: {product.get('badge', '') or ''}",
        f"Organic: {'yes' if product.get('is_organic') else 'no'}",
    ]
    return "\n".join(value for value in fields if value.strip())


def _metadata(product: Dict[str, Any], digest: str) -> Dict[str, str]:
    return {
        "content_hash": digest,
        "name": str(product.get("name") or "")[:500],
        "category": str(product.get("category") or "")[:200],
        "brand": str(product.get("brand") or "")[:200],
    }


def _get_collection():
    """Initialize ChromaDB lazily so importing the API does not download models."""
    global _CLIENT, _COLLECTION
    if _COLLECTION is None:
        import chromadb

        Path(_persist_directory()).mkdir(parents=True, exist_ok=True)
        _CLIENT = chromadb.PersistentClient(path=_persist_directory())
        _COLLECTION = _CLIENT.get_or_create_collection(
            name=os.getenv("CHROMA_COLLECTION_NAME", "trovi_products"),
            metadata={"hnsw:space": "cosine"},
        )
    return _COLLECTION


def _sync_catalog(collection, products: Iterable[Dict[str, Any]]) -> int:
    """Index new/changed products and remove records deleted from the SQL catalog."""
    product_list = [p for p in products if p.get("id") is not None]
    existing = collection.get(include=["metadatas"])
    existing_ids = set(existing.get("ids") or [])
    existing_metadata = existing.get("metadatas") or []
    known_hashes = {
        product_id: (metadata or {}).get("content_hash")
        for product_id, metadata in zip(existing.get("ids") or [], existing_metadata)
    }

    changed_ids: List[str] = []
    changed_documents: List[str] = []
    changed_metadatas: List[Dict[str, str]] = []
    current_ids = set()

    for product in product_list:
        product_id = str(product["id"])
        current_ids.add(product_id)
        document = _document(product)
        digest = hashlib.sha256(document.encode("utf-8")).hexdigest()
        if known_hashes.get(product_id) == digest:
            continue
        changed_ids.append(product_id)
        changed_documents.append(document)
        changed_metadatas.append(_metadata(product, digest))

    if changed_ids:
        collection.upsert(
            ids=changed_ids,
            documents=changed_documents,
            metadatas=changed_metadatas,
        )

    stale_ids = existing_ids - current_ids
    if stale_ids:
        collection.delete(ids=sorted(stale_ids))
    return len(current_ids)


def semantic_product_ids(
    query: str,
    products: List[Dict[str, Any]],
    top_k: int | None = None,
) -> List[int]:
    """Return product IDs ranked by semantic similarity to a shopper's query.

    ChromaDB/embedding errors are intentionally raised to the caller, which can
    fall back to Trovi's existing SQL keyword search.
    """
    clean_query = (query or "").strip()
    if not clean_query or not products:
        return []

    configured_top_k = top_k or int(os.getenv("CHROMA_TOP_K", "30"))
    max_distance = float(os.getenv("CHROMA_MAX_DISTANCE", "0.75"))
    sync_interval = max(0, int(os.getenv("CHROMA_SYNC_INTERVAL_SECONDS", "60")))
    global _LAST_SYNC_AT
    with _LOCK:
        collection = _get_collection()
        now = time.monotonic()
        if not _LAST_SYNC_AT or now - _LAST_SYNC_AT >= sync_interval:
            _sync_catalog(collection, products)
            _LAST_SYNC_AT = now
        count = collection.count()
        if count == 0:
            return []
        result = collection.query(
            query_texts=[clean_query],
            n_results=min(max(1, configured_top_k), count),
            include=["distances"],
        )

    ranked_ids: List[int] = []
    raw_ids = (result.get("ids") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]
    for index, raw_id in enumerate(raw_ids):
        distance = distances[index] if index < len(distances) else None
        if distance is not None and float(distance) > max_distance:
            continue
        try:
            ranked_ids.append(int(raw_id))
        except (TypeError, ValueError):
            logger.warning("Ignoring non-numeric Chroma product ID: %r", raw_id)
    return ranked_ids
