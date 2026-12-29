from typing import Protocol

from pydantic import BaseModel


class LLMProvider(Protocol):
    async def chat(self, message: str) -> str: ...


class DocumentAnswer(BaseModel):
    answer: str
    citation_numbers: list[int]


class DocumentAnswerProvider(Protocol):
    async def answer(self, question: str, excerpts: list[str]) -> DocumentAnswer: ...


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
