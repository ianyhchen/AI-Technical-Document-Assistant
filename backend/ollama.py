from math import isfinite
from typing import Annotated

import httpx
from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, TypeAdapter

from backend.provider import (
    AgentMessage,
    DocumentAnswer,
    ProviderResponseError,
    ProviderTimeout,
    ProviderUnavailable,
)

DEFAULT_EMBEDDING_MODEL = "qwen3-embedding:0.6b"
DEFAULT_DOCUMENT_MODEL = "qwen3:4b-instruct-2507-q4_K_M"
EMBEDDINGS = TypeAdapter(list[list[float]])
NonemptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]

DOCUMENT_INSTRUCTIONS = (
    "你是技術文件問答助手，使用台灣繁體中文。依據參考片段，直接回答問題中的每個部分。"
    "對每個部分寫一個精簡要點，保留來源中精確的命令、數值、否定與條件。只包含與問題直接相關的資訊。"
    "先列支撐該要點的片段編號，再寫正文。資料中已有答案就直接回答，允許同義改寫。"
    "只有每一段都與問題無關時才回傳空陣列。輸出 JSON points。"
)


class AnswerPoint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    source_numbers: Annotated[list[Annotated[int, Field(ge=1)]], Field(min_length=1)]
    text: NonemptyText


class GroundedDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    points: list[AnswerPoint]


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


class OllamaDocumentProvider:
    def __init__(self, client: httpx.AsyncClient, model: str) -> None:
        self.client = client
        self.model = model

    async def answer(self, question: str, excerpts: list[str]) -> DocumentAnswer:
        schema = GroundedDraft.model_json_schema()
        schema["$defs"]["AnswerPoint"]["properties"]["source_numbers"]["items"]["enum"] = list(
            range(1, len(excerpts) + 1)
        )
        evidence = "\n\n".join(
            f"片段 {index}：\n{text}" for index, text in enumerate(excerpts, start=1)
        )
        response = await _post(
            self.client,
            "/api/chat",
            {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": DOCUMENT_INSTRUCTIONS},
                    {
                        "role": "user",
                        "content": f"參考片段：\n{evidence}\n\n問題：{question}",
                    },
                ],
                "format": schema,
                "stream": False,
                "options": {"temperature": 0, "seed": 42, "num_predict": 512, "num_ctx": 4096},
            },
            "The configured Ollama document model is unavailable.",
        )
        try:
            draft = GroundedDraft.model_validate_json(response.json()["message"]["content"])
        except (ValueError, TypeError, KeyError) as exc:
            raise ProviderResponseError("Ollama returned an invalid document answer.") from exc

        paragraphs = [point.text for point in draft.points]
        cited = dict.fromkeys(number for point in draft.points for number in point.source_numbers)
        if any(number > len(excerpts) for number in cited):
            raise ProviderResponseError("Ollama cited an excerpt that was not provided.")
        if not paragraphs:
            paragraphs.append("目前提供的資料不足以回答這個問題。")
        return DocumentAnswer(answer="\n\n".join(paragraphs), citation_numbers=list(cited))


class OllamaAgentProvider:
    def __init__(self, client: httpx.AsyncClient, model: str) -> None:
        self.client = client
        self.model = model

    async def next_message(
        self, messages: list[AgentMessage], tools: list[dict[str, JsonValue]]
    ) -> AgentMessage:
        response = await _post(
            self.client,
            "/api/chat",
            {
                "model": self.model,
                "messages": [message.model_dump(mode="json", exclude_none=True) for message in messages],
                "tools": tools,
                "stream": False,
                "think": False,
                "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 512},
            },
            "The configured Ollama agent model is unavailable.",
        )
        try:
            message = AgentMessage.model_validate(response.json()["message"])
        except (ValueError, TypeError, KeyError) as exc:
            raise ProviderResponseError("Ollama returned an invalid agent response.") from exc
        if message.role != "assistant" or (not message.tool_calls and not message.content.strip()):
            raise ProviderResponseError("Ollama returned an invalid agent response.")
        return message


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
