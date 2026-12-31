from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pytest

from backend.main import app, get_document_provider, get_provider
from backend.provider import DocumentAnswer, ProviderResponseError, ProviderTimeout, ProviderUnavailable

pytestmark = pytest.mark.anyio


@dataclass
class FakeProvider:
    messages: list[str] = field(default_factory=list)
    error: Exception | None = None

    async def chat(self, message: str) -> str:
        self.messages.append(message)
        if self.error:
            raise self.error
        return "A model answer."


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def api() -> AsyncIterator[tuple[httpx.AsyncClient, FakeProvider]]:
    provider = FakeProvider()
    app.dependency_overrides[get_provider] = lambda: provider
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client, provider
    finally:
        app.dependency_overrides.pop(get_provider)


async def test_health_reports_api_liveness(api: tuple[httpx.AsyncClient, FakeProvider]) -> None:
    client, provider = api
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert provider.messages == []


async def test_evaluation_serves_the_saved_report(
    api: tuple[httpx.AsyncClient, FakeProvider],
) -> None:
    client, provider = api
    response = await client.get("/evaluation")
    assert response.status_code == 200
    report = response.json()
    assert report["settings"]["top_k"] == [1, 3, 5]
    assert set(report["metrics"]) == {"dense", "bm25", "hybrid", "hybrid_rerank"}
    assert provider.messages == []


async def test_evaluation_reports_a_missing_file(
    api: tuple[httpx.AsyncClient, FakeProvider], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = api
    monkeypatch.setattr("backend.main.EVALUATION_REPORT", tmp_path / "not-found.json")
    assert (await client.get("/evaluation")).status_code == 404


async def test_benchmark_serves_summary_without_raw_requests(
    api: tuple[httpx.AsyncClient, FakeProvider], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, provider = api
    report = tmp_path / "benchmark.json"
    monkeypatch.setattr("backend.main.BENCHMARK_REPORT", report)
    assert (await client.get("/benchmark")).status_code == 404
    report.write_text('{"complete":true,"settings":{},"summary":[],"waves":[{"raw":"request"}]}')
    response = await client.get("/benchmark")
    assert response.status_code == 200
    assert response.json() == {"complete": True, "settings": {}, "summary": []}
    assert provider.messages == []


async def test_chat_returns_provider_answer(api: tuple[httpx.AsyncClient, FakeProvider]) -> None:
    client, provider = api
    response = await client.post("/chat", json={"message": " Hello "})
    assert response.status_code == 200
    assert response.json() == {"answer": "A model answer."}
    assert provider.messages == ["Hello"]


async def test_document_answer_returns_text_and_citations_separately(
    api: tuple[httpx.AsyncClient, FakeProvider],
) -> None:
    client, _ = api

    class FakeDocumentProvider:
        async def answer(self, question: str, excerpts: list[str]) -> DocumentAnswer:
            assert question == "如何查狀態？"
            assert excerpts == ["請求 GET /health"]
            return DocumentAnswer(answer="請求 GET /health。", citation_numbers=[1])

    app.dependency_overrides[get_document_provider] = FakeDocumentProvider
    try:
        result = await client.post(
            "/document-answer", json={"question": "如何查狀態？", "excerpts": ["請求 GET /health"]}
        )
        assert result.status_code == 200
        assert result.json() == {"answer": "請求 GET /health。", "citation_numbers": [1]}
        empty = await client.post("/document-answer", json={"question": "問題", "excerpts": []})
        assert empty.status_code == 422
    finally:
        app.dependency_overrides.pop(get_document_provider)


@pytest.mark.parametrize("payload", [{}, {"message": "  "}, {"message": 123}])
async def test_chat_rejects_invalid_input(
    api: tuple[httpx.AsyncClient, FakeProvider], payload: dict[str, object]
) -> None:
    client, provider = api
    response = await client.post("/chat", json=payload)
    assert response.status_code == 422
    assert provider.messages == []


@pytest.mark.parametrize(
    ("error", "status", "detail"),
    [
        (ProviderTimeout("Ollama timed out."), 504, "Ollama timed out."),
        (ProviderUnavailable("Ollama is unreachable."), 503, "Ollama is unreachable."),
        (
            ProviderUnavailable("The configured Ollama model is unavailable."),
            503,
            "The configured Ollama model is unavailable.",
        ),
        (
            ProviderResponseError("Ollama returned an invalid chat response."),
            502,
            "Ollama returned an invalid chat response.",
        ),
    ],
)
async def test_chat_maps_provider_failures(
    api: tuple[httpx.AsyncClient, FakeProvider], error: Exception, status: int, detail: str
) -> None:
    client, provider = api
    provider.error = error
    response = await client.post("/chat", json={"message": "Hello"})
    assert response.status_code == status
    assert response.json() == {"detail": detail}
    assert provider.messages == ["Hello"]
