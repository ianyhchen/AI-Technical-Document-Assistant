import re
from collections import Counter
from math import log1p
from typing import Iterable

from backend.documents import Chunk
from backend.qdrant_store import SearchHit

BM25_K1 = 1.2
BM25_B = 0.75
RRF_CONSTANT = 60
TERMS = re.compile(r"/?[a-z0-9]+(?:[._:/-][a-z0-9]+)*|[\u3400-\u9fff]+")


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    for term in TERMS.findall(text.casefold()):
        if term[0].isascii():
            tokens.append(term)
        else:
            tokens.extend(term)
            tokens.extend(term[i : i + 2] for i in range(len(term) - 1))
    return tokens


def bm25_search(query: str, chunks: list[Chunk], limit: int) -> list[SearchHit]:
    terms = sorted(set(tokenize(query)))
    if not chunks or not terms:
        return []

    counts = [Counter(tokenize(chunk.text)) for chunk in chunks]
    lengths = [counter.total() for counter in counts]
    average_length = sum(lengths) / len(chunks)
    if not average_length:
        return []

    idf = {}
    for term in terms:
        frequency = sum(term in counter for counter in counts)
        idf[term] = log1p((len(chunks) - frequency + 0.5) / (frequency + 0.5))

    hits = []
    for chunk, counter, length in zip(chunks, counts, lengths, strict=True):
        norm = BM25_K1 * (1 - BM25_B + BM25_B * length / average_length)
        score = sum(
            idf[term] * counter[term] * (BM25_K1 + 1) / (counter[term] + norm)
            for term in terms
            if term in counter
        )
        if score > 0:
            hits.append(SearchHit.model_validate({**chunk.model_dump(), "score": score}))
    return sorted(hits, key=lambda hit: (-hit.score, hit.chunk_id))[:limit]


def reciprocal_rank_fusion(
    rankings: Iterable[list[SearchHit]], *, constant: int = RRF_CONSTANT
) -> list[SearchHit]:
    if constant < 0:
        raise ValueError("RRF constant must be nonnegative.")
    hits: dict[str, SearchHit] = {}
    scores: dict[str, float] = {}
    for ranking in rankings:
        seen: set[str] = set()
        for rank, hit in enumerate(ranking, start=1):
            if hit.chunk_id in seen:
                continue
            seen.add(hit.chunk_id)
            hits.setdefault(hit.chunk_id, hit)
            scores[hit.chunk_id] = scores.get(hit.chunk_id, 0.0) + 1 / (constant + rank)

    return [
        hits[chunk_id].model_copy(update={"score": scores[chunk_id]})
        for chunk_id in sorted(hits, key=lambda chunk_id: (-scores[chunk_id], chunk_id))
    ]
