from typing import Literal

from pydantic import BaseModel

from backend.documents import chunk_document
from backend.hybrid import bm25_search, reciprocal_rank_fusion
from backend.provider import EmbeddingProvider, ProviderResponseError
from backend.qdrant_store import QdrantStore, SearchHit
from backend.reranking import CrossEncoderReranker, Reranker, rerank_candidates

EMBEDDING_BATCH_SIZE = 16
DEFAULT_CANDIDATE_LIMIT = 20
SearchStrategy = Literal["dense", "bm25", "hybrid", "hybrid_rerank"]


class IndexedDocument(BaseModel):
    document_id: str
    filename: str
    chunk_count: int


class DocumentSearch:
    def __init__(
        self, embedder: EmbeddingProvider, store: QdrantStore, reranker: Reranker | None = None
    ) -> None:
        self.embedder = embedder
        self.store = store
        self.reranker = reranker if reranker is not None else CrossEncoderReranker()

    async def index_document(self, filename: str, data: bytes) -> IndexedDocument:
        chunks = chunk_document(filename, data)
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), EMBEDDING_BATCH_SIZE):
            batch = chunks[start : start + EMBEDDING_BATCH_SIZE]
            vectors.extend(await self.embedder.embed([chunk.text for chunk in batch]))
        if len(vectors) != len(chunks) or any(len(vector) != len(vectors[0]) for vector in vectors):
            raise ProviderResponseError("The document embeddings have inconsistent dimensions.")

        await self.store.index(chunks, vectors)
        return IndexedDocument(
            document_id=chunks[0].document_id, filename=filename, chunk_count=len(chunks)
        )

    async def dense_search(self, query: str, limit: int) -> list[SearchHit]:
        (vector,) = await self.embedder.embed([query], for_query=True)
        return await self.store.search(vector, limit)

    async def lexical_search(self, query: str, limit: int) -> list[SearchHit]:
        return bm25_search(query, await self.store.list_chunks(), limit)

    async def search(
        self,
        query: str,
        limit: int,
        *,
        strategy: SearchStrategy = "dense",
        candidate_limit: int = DEFAULT_CANDIDATE_LIMIT,
    ) -> list[SearchHit]:
        if strategy == "dense":
            return await self.dense_search(query, limit)
        if strategy == "bm25":
            return await self.lexical_search(query, limit)

        depth = max(limit, candidate_limit)
        dense = await self.dense_search(query, depth)
        lexical = await self.lexical_search(query, depth)
        candidates = reciprocal_rank_fusion((dense, lexical))[:depth]
        if strategy == "hybrid_rerank":
            candidates = await rerank_candidates(self.reranker, query, candidates)
        return candidates[:limit]
