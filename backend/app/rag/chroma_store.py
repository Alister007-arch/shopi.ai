"""Persistent ChromaDB-backed semantic retrieval for Trovi's product catalog.

The SQL catalog remains the source of truth for prices, stock, ratings and filters.
ChromaDB only supplies semantic candidate IDs; final product data is always reloaded
from SQLite before it is shown to the shopper.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from pathlib import Path
from typing import Any, Dict, Iterable, List

logger = logging.getLogger("trovi.rag")

_LOCK = threading.RLock()
_CLIENT = None
_COLLECTION = None


def _persist_directory() -> str:
    configured = os.getenv("CHROMA_PERSIST_DIRECTORY")
    if configured:
        return os.path.abspath(configured)
    return os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "..", "data", "chroma")
    )


def _document(product: Dict[str, Any]) -> str:
    """Create a rich searchable document from verified catalog fields."""
    attributes = product.get("attributes") or {}
    if isinstance(attributes, str):
        try:
            attributes = json.loads(attributes)
        except (TypeError, ValueError):
            pass
    parts = [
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
    return "\n".join(part for part in parts if part.strip())


def _get_collection():
    """Initialize the persistent collection lazily so app import stays lightweight."""
    global _CLIENT, _COLLECTION
    if _COLLECTION is not None:
        return _COLLECTION

    import chromadb

    Path(_persist_directory()).mkdir(parents=True, exist_ok=True)
    _CLIENT = chromadb.PersistentClient(path=_persist_directory())
    collection_name = os.getenv("CHROMA_COLLECTION_NAME", "trovi_products")
    _COLLECTION = _CLIENT.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )
    return _COLLECTION


def _sync_catalog(collection, products: Iterable[Dict[str, Any]]) -> int:
    """Upsert changed products and remove deleted catalog records."""
    product_list = list(products)
    existing = collection.get(include=["metadatas"])
    existing_ids = set(existing.get("ids") or [])
    existing_metadata = existing.get("metadatas") or []
    known_hashes = {
        product_id: (metadata or {}).get("content_hash")
        for product_id, metadata in zip(existing.get("ids") or [], existing_metadata)
    }

    ids: List[str] = []
    documents: List[str] = []
    metadatas: List[Dict[str, Any]] = []
    for product in product_list:
        product_id = str(product.get("id", "")).strip()
        if not product_id:
            continue
        document = _document(product)
        digest = hashlib.sha256(document.encode("utf-8")).hexdigest()
        ids.append(product_id)
        if known_hashes.get(product_id) == digest:
            continue
        documents.append(document)
        metadatas.append({
            "content_hash": digest,
            "name": str(product.get("name") or "")[:500],
            "category": str(product.get("category") or "")[:200],
            "brand": str(product.get("brand") or "")[:200],
        })

    changed_ids = [
        str(product.get("id", "")).strip()
        for product in product_list
        if str(product.get("id", "")).strip()
        and known_hashes.get(str(product.get("id", "")).strip())
        != hashlib.sha256(_document(product).encode("utf-8")).hexdigest()
    ]
    if changed_ids:
        changed_documents = []
        changed_metadatas = []
        for product in product_list:
            product_id = str(product.get("id", "")).strip()
            if product_id in set(changed_ids):
                document = _document(product)
                digest = hashlib.sha256(document.encode("utf-8")).hexdigest()
                changed_documents.append(document)
                changed_metadatas.append({
                    "content_hash": digest,
                    "name": str(product.get("name") or "")[:500],
                    "category": str(product.get("category") or "")[:200],
                    "brand": str(product.get("brand") or "")[:200],
                })
        collection.upsert(
            ids=changed_ids,
            documents=changed_documents,
            metadatas=changed_metadatas,
        )

    stale_ids = existing_ids - set(ids)
    if stale_ids:
        collection.delete(ids=sorted(stale_ids))
    return len(ids)


def semantic_product_ids(
    query: str,
    products: List[Dict[str, Any]],
    top_k: int = 30,
) -> List[int]:
    """Return ranked catalog IDs for a natural-language query.

    Raises on Chroma/embedding failures so the caller can transparently fall back
    to the existing deterministic SQL search.
    """
    clean_query = (query or "").strip()
    if not clean_query or not products:
        return []

    with _LOCK:
        collection = _get_collection()
        _sync_catalog(collection, products)
        if collection.count() == 0:
            return []
        result = collection.query(
            query_texts=[clean_query],
            n_results=min(max(1, int(top_k)), collection.count()),
            include=["metadatas", "distances"],
        )

    ranked = []
    for raw_id in (result.get("ids") or [[]])[0]:
        try:
            ranked.append(int(raw_id))
        except (TypeError, ValueError):
            logger.warning("Ignoring non-numeric Chroma product ID: %r", raw_id)
    return ranked
