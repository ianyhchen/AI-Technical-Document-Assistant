import asyncio
import json
from collections.abc import Callable

import httpx
import pytest

from backend.ollama import OllamaDocumentProvider, OllamaProvider
from backend.provider import DocumentAnswer, ProviderResponseError, ProviderTimeout, ProviderUnavailable


def call_ollama(handler: Callable[[httpx.Request], httpx.Response]) -> str:
    async def chat() -> str:
        async with httpx.AsyncClient(
            base_url="http://localhost:11434", transport=httpx.MockTransport(handler)
        ) as client:
            return await OllamaProvider(client, model="test-model").chat("Hello")

    return asyncio.run(chat())


def test_ollama_sends_and_parses_non_streaming_chat() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/chat"
        assert json.loads(request.content) == {
            "model": "test-model",
            "messages": [{"role": "user", "content": "Hello"}],
            "stream": False,
        }
        return httpx.Response(200, json={"message": {"content": "Hi"}, "done": True})

    assert call_ollama(handle) == "Hi"


@pytest.mark.parametrize(
    ("upstream_error", "provider_error"),
    [
        (httpx.ReadTimeout, ProviderTimeout),
        (httpx.ConnectTimeout, ProviderTimeout),
        (httpx.ConnectError, ProviderUnavailable),
        (httpx.RemoteProtocolError, ProviderResponseError),
    ],
)
def test_ollama_translates_network_errors_without_retry(
    upstream_error: type[httpx.RequestError], provider_error: type[Exception]
) -> None:
    attempts = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise upstream_error("Internal upstream detail", request=request)

    with pytest.raises(provider_error) as error:
        call_ollama(handle)

    assert attempts == 1
    assert "Internal upstream detail" not in str(error.value)


@pytest.mark.parametrize(
    ("status", "error_type", "detail"),
    [
        (404, ProviderUnavailable, "The configured Ollama model is unavailable."),
        (503, ProviderUnavailable, "Ollama is temporarily unavailable."),
        (500, ProviderResponseError, "Ollama returned an unsuccessful response."),
    ],
)
def test_ollama_translates_unsuccessful_responses(
    status: int, error_type: type[Exception], detail: str
) -> None:
    with pytest.raises(error_type) as error:
        call_ollama(lambda request: httpx.Response(status, json={"error": "Internal detail"}))
    assert str(error.value) == detail


@pytest.mark.parametrize(
    "body",
    ["not JSON", "{}", '{"message":null}', '{"message":{"content":1}}', '{"message":{"content":" "}}'],
)
def test_ollama_rejects_unusable_answers(body: str) -> None:
    with pytest.raises(ProviderResponseError, match="invalid chat response"):
        call_ollama(lambda request: httpx.Response(200, text=body))


def call_document_model(handler: Callable[[httpx.Request], httpx.Response]) -> DocumentAnswer:
    async def answer() -> DocumentAnswer:
        async with httpx.AsyncClient(
            base_url="http://localhost:11434", transport=httpx.MockTransport(handler)
        ) as client:
            return await OllamaDocumentProvider(client, model="test-document-model").answer(
                "如何檢查狀態？備份怎麼驗證？", ["使用 GET /health。", "HTTP 200 表示就緒。"]
            )

    return asyncio.run(answer())


def test_document_answer_uses_numbered_evidence_and_collects_citations() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert request.url.path == "/api/chat"
        assert body["model"] == "test-document-model"
        assert body["stream"] is False
        assert body["messages"][0]["role"] == "system"
        assert body["messages"][1]["content"] == (
            "參考片段：\n片段 1：\n使用 GET /health。\n\n"
            "片段 2：\nHTTP 200 表示就緒。\n\n問題：如何檢查狀態？備份怎麼驗證？"
        )
        items = body["format"]["$defs"]["AnswerPoint"]["properties"]["source_numbers"]["items"]
        assert items["enum"] == [1, 2]
        draft = {
            "points": [
                {"text": "請求 GET /health。", "source_numbers": [1]},
                {"text": "回傳 HTTP 200 表示就緒。", "source_numbers": [2, 1]},
            ],
        }
        return httpx.Response(200, json={"message": {"content": json.dumps(draft)}})

    result = call_document_model(handle)
    assert result.answer == "請求 GET /health。\n\n回傳 HTTP 200 表示就緒。"
    assert result.citation_numbers == [1, 2]


@pytest.mark.parametrize(
    "content",
    [
        "不是 JSON",
        '{"points":[{"text":"Bad reference","source_numbers":[3]}]}',
        '{"points":[{"text":"No reference","source_numbers":[]}]}',
    ],
)
def test_document_answer_rejects_invalid_structure_or_citations(content: str) -> None:
    with pytest.raises(ProviderResponseError):
        call_document_model(
            lambda request: httpx.Response(200, json={"message": {"content": content}})
        )


def test_document_answer_reports_insufficient_evidence_without_citations() -> None:
    result = call_document_model(
        lambda request: httpx.Response(200, json={"message": {"content": '{"points":[]}'}})
    )
    assert result.answer == "目前提供的資料不足以回答這個問題。"
    assert result.citation_numbers == []
