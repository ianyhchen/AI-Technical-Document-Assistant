from math import isfinite

import httpx
from pydantic import TypeAdapter

from backend.provider import ProviderResponseError, ProviderTimeout, ProviderUnavailable

DEFAULT_EMBEDDING_MODEL = "qwen3-embedding:0.6b"
EMBEDDINGS = TypeAdapter(list[list[float]])


async def _post(
    client: httpx.AsyncClient, path: str, payload: dict[str, object], model_error: str
) -> httpx.Response:
    try:
        response = await client.post(path, json=payload)
        response.raise_for_status()
        return response
    except httpx.TimeoutException as exc:
        raise ProviderTimeout("Ollama timed out.") from exc
    except httpx.ConnectError as exc:
        raise ProviderUnavailable("Ollama is unreachable.") from exc
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            raise ProviderUnavailable(model_error) from exc
        if exc.response.status_code == 503:
            raise ProviderUnavailable("Ollama is temporarily unavailable.") from exc
        raise ProviderResponseError("Ollama returned an unsuccessful response.") from exc
    except httpx.RequestError as exc:
        raise ProviderResponseError("Ollama did not return a usable response.") from exc


class OllamaProvider:
    def __init__(self, client: httpx.AsyncClient, model: str) -> None:
        self.client = client
        self.model = model

    async def chat(self, message: str) -> str:
        response = await _post(
            self.client,
            "/api/chat",
            {
                "model": self.model,
                "messages": [{"role": "user", "content": message}],
                "stream": False,
            },
            "The configured Ollama model is unavailable.",
        )
        try:
            answer = response.json()["message"]["content"]
        except (ValueError, TypeError, KeyError) as exc:
            raise ProviderResponseError("Ollama returned an invalid chat response.") from exc
        if not isinstance(answer, str) or not answer.strip():
            raise ProviderResponseError("Ollama returned an invalid chat response.")
        return answer


class OllamaEmbedder:
    def __init__(self, client: httpx.AsyncClient, model: str) -> None:
        self.client = client
        self.model = model

    async def embed(self, texts: list[str], *, for_query: bool = False) -> list[list[float]]:
        if for_query and self.model.startswith("qwen3-embedding"):
            texts = [
                "Instruct: Retrieve technical documentation passages that answer the question.\n"
                f"Query: {text}"
                for text in texts
            ]
        response = await _post(
            self.client,
            "/api/embed",
            {"model": self.model, "input": texts, "truncate": False},
            "The configured Ollama embedding model is unavailable.",
        )
        try:
            vectors = EMBEDDINGS.validate_python(response.json()["embeddings"], strict=True)
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderResponseError("Ollama returned invalid embeddings.") from exc

        if len(vectors) != len(texts) or not vectors:
            raise ProviderResponseError("Ollama returned an unexpected number of embeddings.")
        size = len(vectors[0])
        if any(
            len(vector) != size or not any(vector) or not all(map(isfinite, vector))
            for vector in vectors
        ):
            raise ProviderResponseError("Ollama returned invalid embedding vectors.")
        return vectors
