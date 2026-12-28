from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class RetrievalMetrics:
    hit_rate: float
    recall: float
    mrr: float


def metrics_at_k(
    cases: Sequence[tuple[Sequence[str], set[str]]], k: int
) -> RetrievalMetrics:
    """Average document-level relevance over chunk rankings."""
    if k < 1 or not cases:
        raise ValueError("Provide a positive k and at least one labeled query.")

    hits = recall = reciprocal_ranks = 0.0
    for ranking, relevant_ids in cases:
        if not relevant_ids:
            raise ValueError("Each query must have at least one relevant document.")
        top = ranking[:k]
        first = next((rank for rank, doc in enumerate(top, 1) if doc in relevant_ids), None)
        if first is not None:
            hits += 1
            reciprocal_ranks += 1 / first
        recall += len(set(top) & relevant_ids) / len(relevant_ids)

    count = len(cases)
    return RetrievalMetrics(hits / count, recall / count, reciprocal_ranks / count)
