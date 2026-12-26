import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from math import isfinite
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, StringConstraints

from backend.ollama import OllamaProvider
from backend.provider import (
    LLMProvider,
    ProviderResponseError,
    ProviderTimeout,
    ProviderUnavailable,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    read_timeout = float(os.getenv("OLLAMA_READ_TIMEOUT_SECONDS", "120"))
    if not isfinite(read_timeout) or read_timeout <= 0:
        raise ValueError("OLLAMA_READ_TIMEOUT_SECONDS must be positive and finite.")

    timeout = httpx.Timeout(read_timeout, connect=3.0)
    async with httpx.AsyncClient(
        base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
        timeout=timeout,
        trust_env=False,
    ) as client:
        app.state.provider = OllamaProvider(
            client, model=os.getenv("OLLAMA_MODEL", "qwen2.5:0.5b")
        )
        yield


app = FastAPI(title="Technical AI Assistant", lifespan=lifespan)


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ChatResponse(BaseModel):
    answer: str


def get_provider(request: Request) -> LLMProvider:
    return request.app.state.provider


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/chat")
async def chat(
    request: ChatRequest, provider: Annotated[LLMProvider, Depends(get_provider)]
) -> ChatResponse:
    try:
        answer = await provider.chat(request.message)
    except ProviderTimeout as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except ProviderUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ProviderResponseError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return ChatResponse(answer=answer)
