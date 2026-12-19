from backend.app.rag.evaluation import evaluate_retrieval, ndcg_at_k, precision_at_k, recall_at_k, reciprocal_rank


def test_perfect_ranking_metrics():
    assert precision_at_k([1, 2, 3], [1, 2], 2) == 1.0
    assert recall_at_k([1, 2, 3], [1, 2], 2) == 1.0
    assert reciprocal_rank([1, 2, 3], [1, 2]) == 1.0
    assert ndcg_at_k([1, 2, 3], [1, 2], 2) == 1.0


def test_partial_ranking_metrics():
    assert precision_at_k([9, 8, 1], [1, 2], 2) == 0.0
    assert recall_at_k([9, 8, 1], [1, 2], 3) == 0.5
    assert reciprocal_rank([9, 1, 2], [1, 2]) == 0.5
    assert 0.0 < ndcg_at_k([9, 1, 2], [1, 2], 3) < 1.0


def test_evaluate_retrieval_aggregates_query_metrics():
    dataset = [
        {"query": "gaming laptop", "relevant_ids": [1, 2]},
        {"query": "wireless headphones", "relevant_ids": [3]},
    ]
    results = {
        "gaming laptop": [1, 2, 4],
        "wireless headphones": [8, 3],
    }
    report = evaluate_retrieval(dataset, lambda query: results[query], k=2)

    assert report["dataset_size"] == 2
    # Both queries retrieve every known relevant item within the top 2.
    assert report["metrics"]["recall@2"] == 1.0
    # Reciprocal ranks are 1.0 and 0.5, so MRR is 0.75.
    assert report["metrics"]["mrr"] == 0.75
    assert len(report["queries"]) == 2


def test_empty_dataset_rejected():
    import pytest

    with pytest.raises(ValueError):
        evaluate_retrieval([], lambda query: [], k=5)
