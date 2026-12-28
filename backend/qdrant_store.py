from collections.abc import Iterator
from contextlib import contextmanager
from hashlib import sha256

import httpx
from pydantic import ValidationError, computed_field
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

from backend.documents import Chunk
from backend.provider import ProviderResponseError, ProviderTimeout, ProviderUnavailable


class SearchHit(Chunk):
    score: float

    @computed_field
    @property
    def citation(self) -> str:
        parts = [self.filename]
        if self.page is not None:
            parts.append(f"p. {self.page}")
        if self.section:
            parts.append(self.section)
        return " › ".join(parts)


@contextmanager
def _qdrant_errors() -> Iterator[None]:
    try:
        yield
    except ResponseHandlingException as exc:
        if isinstance(exc.source, httpx.TimeoutException):
            raise ProviderTimeout("Qdrant timed out.") from exc
        if isinstance(exc.source, httpx.ConnectError):
            raise ProviderUnavailable("Qdrant is unreachable.") from exc
        raise ProviderResponseError("Qdrant did not return a usable response.") from exc
    except UnexpectedResponse as exc:
        if exc.status_code == 503:
            raise ProviderUnavailable("Qdrant is temporarily unavailable.") from exc
        raise ProviderResponseError("Qdrant rejected the request.") from exc


class QdrantStore:
    def __init__(
        self, client: AsyncQdrantClient, embedding_model: str, prefix: str = "technical_docs"
    ) -> None:
        self.client = client
        model_id = sha256(embedding_model.encode()).hexdigest()[:12]
        self.collection = f"{prefix}_{model_id}"

    async def index(self, chunks: list[Chunk], vectors: list[list[float]]) -> None:
        with _qdrant_errors():
            if not await self.client.collection_exists(self.collection):
                try:
                    await self.client.create_collection(
                        self.collection,
                        vectors_config=models.VectorParams(
                            size=len(vectors[0]), distance=models.Distance.COSINE
                        ),
                    )
                except UnexpectedResponse as exc:
                    # Another upload may create this collection while the request is in flight.
                    if exc.status_code not in (400, 409) or not await self.client.collection_exists(
                        self.collection
                    ):
                        raise
            points = [
                models.PointStruct(id=chunk.chunk_id, vector=vector, payload=chunk.model_dump())
                for chunk, vector in zip(chunks, vectors, strict=True)
            ]
            await self.client.upsert(self.collection, points=points, wait=True)

    async def list_chunks(self) -> list[Chunk]:
        chunks: list[Chunk] = []
        with _qdrant_errors():
            if not await self.client.collection_exists(self.collection):
                return chunks
            offset = None
            while True:
                page, offset = await self.client.scroll(
                    self.collection, offset=offset, limit=256, with_payload=True, with_vectors=False
                )
                try:
                    chunks.extend(Chunk.model_validate(point.payload) for point in page)
                except ValidationError as exc:
                    raise ProviderResponseError("Qdrant returned invalid source metadata.") from exc
                if offset is None:
                    return chunks

    async def search(self, vector: list[float], limit: int) -> list[SearchHit]:
        with _qdrant_errors():
            if not await self.client.collection_exists(self.collection):
                return []
            response = await self.client.query_points(
                self.collection, query=vector, limit=limit, with_payload=True
            )
        try:
            return [
                SearchHit.model_validate({**(point.payload or {}), "score": point.score})
                for point in response.points
            ]
        except ValidationError as exc:
            raise ProviderResponseError("Qdrant returned invalid source metadata.") from exc
