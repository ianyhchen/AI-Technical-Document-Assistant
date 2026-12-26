import httpx

from backend.provider import ProviderResponseError, ProviderTimeout, ProviderUnavailable


class OllamaProvider:
    def __init__(self, client: httpx.AsyncClient, model: str) -> None:
        self.client = client
        self.model = model

    async def chat(self, message: str) -> str:
        try:
            response = await self.client.post(
                "/api/chat",
                json={
                    "model": self.model,
                    "messages": [{"role": "user", "content": message}],
                    "stream": False,
                },
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise ProviderTimeout("Ollama timed out.") from exc
        except httpx.ConnectError as exc:
            raise ProviderUnavailable("Ollama is unreachable.") from exc
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                raise ProviderUnavailable("The configured Ollama model is unavailable.") from exc
            if exc.response.status_code == 503:
                raise ProviderUnavailable("Ollama is temporarily unavailable.") from exc
            raise ProviderResponseError("Ollama returned an unsuccessful response.") from exc
        except httpx.RequestError as exc:
            raise ProviderResponseError("Ollama did not return a usable response.") from exc

        try:
            answer = response.json()["message"]["content"]
        except (ValueError, TypeError, KeyError) as exc:
            raise ProviderResponseError("Ollama returned an invalid chat response.") from exc
        if not isinstance(answer, str) or not answer.strip():
            raise ProviderResponseError("Ollama returned an invalid chat response.")
        return answer
