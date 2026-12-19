"""Offline evaluation metrics for Trovi product retrieval."""
from __future__ import annotations
from typing import Any, Callable, Iterable, Mapping, Sequence
import math

def precision_at_k(ranked_ids: Sequence[Any], relevant_ids: Iterable[Any], k: int) -> float:
    if k <= 0: raise ValueError("k must be greater than zero")
    relevant = set(map(str, relevant_ids))
    ranked = list(map(str, ranked_ids[:k]))
    return sum(x in relevant for x in ranked) / k

def recall_at_k(ranked_ids: Sequence[Any], relevant_ids: Iterable[Any], k: int) -> float:
    if k <= 0: raise ValueError("k must be greater than zero")
    relevant = set(map(str, relevant_ids))
    return len(set(map(str, ranked_ids[:k])) & relevant) / len(relevant) if relevant else 0.0

def reciprocal_rank(ranked_ids: Sequence[Any], relevant_ids: Iterable[Any]) -> float:
    relevant = set(map(str, relevant_ids))
    for rank, item in enumerate(ranked_ids, 1):
        if str(item) in relevant: return 1.0 / rank
    return 0.0

def ndcg_at_k(ranked_ids: Sequence[Any], relevant_ids: Iterable[Any], k: int) -> float:
    if k <= 0: raise ValueError("k must be greater than zero")
    relevant = set(map(str, relevant_ids))
    if not relevant: return 0.0
    dcg = sum(1.0 / math.log2(rank + 1) for rank, item in enumerate(ranked_ids[:k], 1) if str(item) in relevant)
    ideal = sum(1.0 / math.log2(rank + 1) for rank in range(1, min(len(relevant), k) + 1))
    return dcg / ideal if ideal else 0.0

def evaluate_retrieval(dataset: Sequence[Mapping[str, Any]], retrieve: Callable[[str], Sequence[Any]], k: int = 5) -> dict[str, Any]:
    """Evaluate a retriever against manually reviewed query/relevant-ID examples."""
    if k <= 0: raise ValueError("k must be greater than zero")
    if not dataset: raise ValueError("evaluation dataset cannot be empty")
    rows = []
    for index, item in enumerate(dataset):
        query = str(item.get("query") or "").strip()
        relevant = item.get("relevant_ids") or []
        if not query or not relevant: raise ValueError(f"dataset item {index} needs query and relevant_ids")
        ranked = list(retrieve(query) or [])
        rows.append({
            "query": query,
            "relevant_ids": list(map(str, relevant)),
            "retrieved_ids": list(map(str, ranked[:k])),
            f"precision@{k}": precision_at_k(ranked, relevant, k),
            f"recall@{k}": recall_at_k(ranked, relevant, k),
            "mrr": reciprocal_rank(ranked, relevant),
            f"ndcg@{k}": ndcg_at_k(ranked, relevant, k),
        })
    keys = [f"precision@{k}", f"recall@{k}", "mrr", f"ndcg@{k}"]
    return {
        "dataset_size": len(rows), "k": k,
        "metrics": {key: round(sum(row[key] for row in rows) / len(rows), 4) for key in keys},
        "queries": rows,
        "note": "Retrieval metrics only. Faithfulness and answer relevance need a separate reviewed answer-evaluation dataset.",
    }
