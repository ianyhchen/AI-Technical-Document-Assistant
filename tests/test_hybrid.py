import asyncio

import httpx
import pytest
from qdrant_client import AsyncQdrantClient

from backend.evaluation import metrics_at_k
from backend.hybrid import bm25_search, reciprocal_rank_fusion, tokenize
from backend.main import app, get_document_search
from backend.provider import ProviderResponseError
from backend.qdrant_store import QdrantStore, SearchHit
from backend.reranking import rerank_candidates
from backend.retrieval import DocumentSearch


def hit(chunk_id: str, text: str, score: float = 0) -> SearchHit:
    return SearchHit(
        chunk_id=chunk_id,
        document_id=chunk_id,
        filename=chunk_id + ".txt",
        page=None,
        section=None,
        text=text,
        score=score,
    )


def test_bm25_preserves_identifiers_and_matches_chinese() -> None:
    assert tokenize("HTTP 503 /chat OLLAMA_MODEL 模型") == [
        "http", "503", "/chat", "ollama_model", "模", "型", "模型",
    ]
    a = hit("a", "修復模型錯誤時請檢查 OLLAMA_MODEL。")
    b = hit("b", "HTTP 503 表示服務不可用。")
    assert [h.chunk_id for h in bm25_search("OLLAMA_MODEL 模型", [b, a], 5)] == ["a"]


def test_rrf_uses_rank_even_when_scores_use_different_scales() -> None:
    a = hit("a", "A", 900)
    b = hit("b", "B", 0.9)
    c = hit("c", "C", 0.7)
    fused = reciprocal_rank_fusion(([b, c], [c, a, b]))
    assert [h.chunk_id for h in fused] == ["c", "b", "a"]
    assert [h.score for h in fused] == pytest.approx([1 / 62 + 1 / 61, 1 / 61 + 1 / 63, 1 / 62])


def test_metrics_use_chunk_rank_and_count_relevant_documents_once() -> None:
    cases = [(["other", "a", "a", "b"], {"a", "b"}), (["other"], {"x"})]
    scores = metrics_at_k(cases, 3)
    assert (scores.hit_rate, scores.recall, scores.mrr) == (0.5, 0.25, 0.25)
    assert metrics_at_k(cases, 4).recall == 0.5


def test_reranker_rejects_invalid_number_of_scores() -> None:
    class BadReranker:
        async def scores(self, query: str, passages: list[str]) -> list[float]:
            return []

    with pytest.raises(ProviderResponseError, match="invalid scores"):
        asyncio.run(rerank_candidates(BadReranker(), "test", [hit("a", "A")]))


def test_search_api_reranks_only_the_fused_window() -> None:
    class Embedder:
        query_calls = 0

        async def embed(self, texts: list[str], *, for_query: bool = False) -> list[list[float]]:
            self.query_calls += for_query
            return [[0.0, 1.0] if "gamma" in text else [1.0, 0.0] for text in texts]

    class ReversingReranker:
        seen: list[str]

        async def scores(self, query: str, passages: list[str]) -> list[float]:
            self.seen = passages
            return [float(rank) for rank, _ in enumerate(passages)]

    async def exercise() -> None:
        qdrant = AsyncQdrantClient(":memory:")
        reranker = ReversingReranker()
        embedder = Embedder()
        service = DocumentSearch(embedder, QdrantStore(qdrant, "fake"), reranker)
        app.dependency_overrides[get_document_search] = lambda: service
        try:
            for name, data in [
                ("a.txt", b"alpha"),
                ("b.txt", b"alpha beta"),
                ("c.txt", b"alpha gamma"),
            ]:
                await service.index_document(name, data)
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://test"
            ) as client:
                payload = {"query": "alpha", "limit": 2, "candidate_limit": 2}
                assert (await client.post("/search", json={**payload, "strategy": "bm25"})).is_success
                assert embedder.query_calls == 0
                fused = (
                    await client.post("/search", json={**payload, "strategy": "hybrid"})
                ).raise_for_status().json()
                reranked = (
                    await client.post("/search", json={**payload, "strategy": "hybrid_rerank"})
                ).raise_for_status().json()
                assert reranker.seen == [entry["text"] for entry in fused]
                assert [entry["chunk_id"] for entry in reranked] == [
                    entry["chunk_id"] for entry in reversed(fused)
                ]
                assert len(reranked) == 2
        finally:
            app.dependency_overrides.pop(get_document_search)
            await qdrant.close()

    asyncio.run(exercise())
