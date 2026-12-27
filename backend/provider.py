from typing import Protocol


class LLMProvider(Protocol):
    async def chat(self, message: str) -> str: ...


class EmbeddingProvider(Protocol):
    async def embed(
        self, texts: list[str], *, for_query: bool = False
    ) -> list[list[float]]: ...


class ProviderTimeout(Exception):
    """The provider exceeded an upstream timeout."""


class ProviderUnavailable(Exception):
    """The upstream service or the configured model is unavailable."""


class ProviderResponseError(Exception):
    """The upstream response could not be used."""
