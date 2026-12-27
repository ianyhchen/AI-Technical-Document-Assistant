import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import httpx
import pytest
from qdrant_client import AsyncQdrantClient

from backend.main import app, get_document_search
from backend.ollama import DEFAULT_EMBEDDING_MODEL, OllamaEmbedder
from backend.provider import ProviderResponseError, ProviderUnavailable
from backend.qdrant_store import QdrantStore
from backend.retrieval import DocumentSearch

pytestmark = pytest.mark.anyio


@dataclass
class FixedEmbedder:
    calls: list[tuple[list[str], bool]] = field(default_factory=list)

    async def embed(self, texts: list[str], *, for_query: bool = False) -> list[list[float]]:
        self.calls.append((texts, for_query))
        return [[1.0, 0.0] if "服務" in text else [0.0, 1.0] for text in texts]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def search_api() -> AsyncIterator[tuple[httpx.AsyncClient, QdrantStore, FixedEmbedder]]:
    qdrant = AsyncQdrantClient(":memory:")
    store = QdrantStore(qdrant, "test")
    embedder = FixedEmbedder()
    app.dependency_overrides[get_document_search] = lambda: DocumentSearch(embedder, store)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, store, embedder
    finally:
        app.dependency_overrides.pop(get_document_search)
        await qdrant.close()


async def test_search_ranks_chunks_and_returns_payload_and_citation(
    search_api: tuple[httpx.AsyncClient, QdrantStore, FixedEmbedder],
) -> None:
    client, store, embedder = search_api
    payload = {"file": ("manual.md", "## 啟動\n使用 /health 檢查服務。\n## 備份\n每天備份。".encode())}
    first = await client.post("/documents", files=payload)
    second = await client.post("/documents", files=payload)
    assert first.status_code == 200
    assert second.json() == first.json()
    assert first.json()["chunk_count"] == 2
    assert (await store.client.count(store.collection)).count == 2

    response = await client.post("/search", json={"query": " 如何確認服務可用？ ", "limit": 2})
    assert response.status_code == 200
    best, other = response.json()
    assert best["score"] > other["score"]
    assert best["document_id"] == first.json()["document_id"]
    assert best["filename"] == "manual.md"
    assert best["section"] == "啟動"
    assert best["page"] is None
    assert best["citation"] == "manual.md › 啟動"
    assert "/health" in best["text"]
    assert best["chunk_id"] != other["chunk_id"]
    assert embedder.calls[-1] == (["如何確認服務可用？"], True)
    assert embedder.calls[0] == (["## 啟動\n使用 /health 檢查服務。", "## 備份\n每天備份。"], False)


async def test_empty_collection_and_invalid_requests(
    search_api: tuple[httpx.AsyncClient, QdrantStore, FixedEmbedder],
) -> None:
    client, _, _ = search_api
    assert (await client.post("/search", json={"query": "服務"})).json() == []
    assert (await client.post("/search", json={"query": " ", "limit": 0})).status_code == 422
    assert (await client.post("/documents", files={"file": ("bad.csv", b"a,b")})).status_code == 415
    assert (await client.post("/documents", files={"file": ("bad.pdf", b"oops")})).status_code == 422


async def test_inconsistent_embedding_batches_do_not_write_points() -> None:
    class ChangingEmbedder:
        width = 2

        async def embed(self, texts: list[str], *, for_query: bool = False) -> list[list[float]]:
            vectors = [[1.0] * self.width for _ in texts]
            self.width += 1
            return vectors

    qdrant = AsyncQdrantClient(":memory:")
    store = QdrantStore(qdrant, "test")
    service = DocumentSearch(ChangingEmbedder(), store)
    try:
        with pytest.raises(ProviderResponseError, match="dimensions"):
            await service.index_document("long.txt", b"x" * 9_000)
        assert not await qdrant.collection_exists(store.collection)
    finally:
        await qdrant.close()


async def test_ollama_embedding_request_for_chunks_and_query() -> None:
    bodies = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/embed"
        payload = json.loads(request.content)
        bodies.append(payload)
        return httpx.Response(200, json={"embeddings": [[1.0, 0.0] for _ in payload["input"]]})

    async with httpx.AsyncClient(
        base_url="http://localhost:11434", transport=httpx.MockTransport(handle)
    ) as client:
        embedder = OllamaEmbedder(client, DEFAULT_EMBEDDING_MODEL)
        assert await embedder.embed(["one", "two"]) == [[1.0, 0.0], [1.0, 0.0]]
        await embedder.embed(["Where?"], for_query=True)

    assert bodies[0] == {
        "model": DEFAULT_EMBEDDING_MODEL,
        "input": ["one", "two"],
        "truncate": False,
    }
    assert bodies[1]["model"] == bodies[0]["model"]
    assert bodies[1]["input"][0].startswith("Instruct: ")
    assert bodies[1]["input"][0].endswith("\nQuery: Where?")


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        (200, {"embeddings": []}, ProviderResponseError),
        (200, {"embeddings": [[0.0, 0.0]]}, ProviderResponseError),
        (200, {"embeddings": [["bad"]]}, ProviderResponseError),
        (404, {"error": "model not found"}, ProviderUnavailable),
    ],
)
async def test_invalid_embedding_responses(
    status: int, body: dict[str, object], error: type[Exception]
) -> None:
    async with httpx.AsyncClient(
        base_url="http://localhost:11434",
        transport=httpx.MockTransport(lambda request: httpx.Response(status, json=body)),
    ) as client:
        with pytest.raises(error):
            await OllamaEmbedder(client, DEFAULT_EMBEDDING_MODEL).embed(["test"])
