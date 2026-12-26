import asyncio
import json
from collections.abc import Callable

import httpx
import pytest

from backend.ollama import OllamaProvider
from backend.provider import ProviderResponseError, ProviderTimeout, ProviderUnavailable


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
