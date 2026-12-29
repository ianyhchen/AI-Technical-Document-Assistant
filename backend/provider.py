from typing import Annotated, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints


class LLMProvider(Protocol):
    async def chat(self, message: str) -> str: ...


class DocumentAnswer(BaseModel):
    answer: str
    citation_numbers: list[int]


class DocumentAnswerProvider(Protocol):
    async def answer(self, question: str, excerpts: list[str]) -> DocumentAnswer: ...


class AgentToolFunction(BaseModel):
    model_config = ConfigDict(strict=True)

    name: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    arguments: JsonValue = None


class AgentToolCall(BaseModel):
    function: AgentToolFunction


class AgentMessage(BaseModel):
    model_config = ConfigDict(strict=True)

    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: Annotated[list[AgentToolCall], Field(max_length=8)] | None = None
    tool_name: str | None = None


class AgentProvider(Protocol):
    async def next_message(
        self, messages: list[AgentMessage], tools: list[dict[str, JsonValue]]
    ) -> AgentMessage: ...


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
