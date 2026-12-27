from pydantic import BaseModel

from backend.documents import chunk_document
from backend.provider import EmbeddingProvider, ProviderResponseError
from backend.qdrant_store import QdrantStore, SearchHit

EMBEDDING_BATCH_SIZE = 16


class IndexedDocument(BaseModel):
    document_id: str
    filename: str
    chunk_count: int


class DocumentSearch:
    def __init__(self, embedder: EmbeddingProvider, store: QdrantStore) -> None:
        self.embedder = embedder
        self.store = store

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

    async def search(self, query: str, limit: int) -> list[SearchHit]:
        (vector,) = await self.embedder.embed([query], for_query=True)
        return await self.store.search(vector, limit)
