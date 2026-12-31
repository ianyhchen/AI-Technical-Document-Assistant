import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from math import isfinite
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from qdrant_client import AsyncQdrantClient

from backend.agent import MAX_LOG_CHARS, Agent, AgentResult
from backend.documents import InvalidDocument, TooManyChunks, UnsupportedDocument
from backend.ollama import (
    DEFAULT_DOCUMENT_MODEL,
    DEFAULT_EMBEDDING_MODEL,
    OllamaAgentProvider,
    OllamaDocumentProvider,
    OllamaEmbedder,
    OllamaProvider,
)
from backend.provider import (
    DocumentAnswer,
    DocumentAnswerProvider,
    LLMProvider,
    ProviderResponseError,
    ProviderTimeout,
    ProviderUnavailable,
)
from backend.qdrant_store import QdrantStore, SearchHit
from backend.reranking import DEFAULT_RERANKER_MODEL, CrossEncoderReranker
from backend.retrieval import (
    DEFAULT_CANDIDATE_LIMIT,
    DocumentSearch,
    IndexedDocument,
    SearchStrategy,
)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024
EVALUATION_REPORT = Path(__file__).resolve().parents[1] / "benchmarks" / "phase3-results.json"
BENCHMARK_REPORT = EVALUATION_REPORT.with_name("phase6-ollama-results.json")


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
        app.state.document_provider = OllamaDocumentProvider(
            client, model=os.getenv("OLLAMA_DOCUMENT_MODEL", DEFAULT_DOCUMENT_MODEL)
        )
        embedding_model = os.getenv("OLLAMA_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
        qdrant = AsyncQdrantClient(
            url=os.getenv("QDRANT_URL", "http://localhost:6333"),
            timeout=10,
            check_compatibility=False,
            trust_env=False,
        )
        try:
            app.state.document_search = DocumentSearch(
                OllamaEmbedder(client, embedding_model),
                QdrantStore(
                    qdrant,
                    embedding_model,
                    prefix=os.getenv("QDRANT_COLLECTION_PREFIX", "technical_docs"),
                ),
                CrossEncoderReranker(
                    model=os.getenv("RERANKER_MODEL", DEFAULT_RERANKER_MODEL),
                    revision=os.getenv("RERANKER_REVISION") or None,
                ),
            )
            app.state.agent = Agent(
                OllamaAgentProvider(client, model=os.getenv("OLLAMA_AGENT_MODEL", DEFAULT_DOCUMENT_MODEL)),
                app.state.document_search,
            )
            yield
        finally:
            await qdrant.close()


app = FastAPI(title="Technical AI Assistant", lifespan=lifespan)


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class ChatResponse(BaseModel):
    answer: str


class DocumentAnswerRequest(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    excerpts: Annotated[
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]],
        Field(min_length=1, max_length=3),
    ]


class AgentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    task: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000)]
    log_text: Annotated[str, StringConstraints(max_length=MAX_LOG_CHARS)] | None = None


class SearchRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
    limit: Annotated[int, Field(ge=1, le=50)] = 5
    strategy: SearchStrategy = "dense"
    candidate_limit: Annotated[int, Field(ge=1, le=100)] = DEFAULT_CANDIDATE_LIMIT


def get_provider(request: Request) -> LLMProvider:
    return request.app.state.provider


def get_document_provider(request: Request) -> DocumentAnswerProvider:
    return request.app.state.document_provider


def get_document_search(request: Request) -> DocumentSearch:
    return request.app.state.document_search


def get_agent(request: Request) -> Agent:
    return request.app.state.agent


@app.exception_handler(ProviderTimeout)
@app.exception_handler(ProviderUnavailable)
@app.exception_handler(ProviderResponseError)
async def provider_error(_: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, ProviderTimeout):
        status_code = 504
    elif isinstance(exc, ProviderUnavailable):
        status_code = 503
    else:
        status_code = 502
    return JSONResponse(status_code=status_code, content={"detail": str(exc)})


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/evaluation")
def evaluation() -> FileResponse:
    if not EVALUATION_REPORT.is_file():
        raise HTTPException(status_code=404, detail="The evaluation report is not available.")
    return FileResponse(EVALUATION_REPORT, media_type="application/json")


@app.get("/benchmark")
def benchmark() -> dict:
    try:
        report = json.loads(BENCHMARK_REPORT.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="The inference benchmark report is not available.") from exc
    return {key: report[key] for key in ("complete", "settings", "summary")}


@app.post("/chat")
async def chat(
    request: ChatRequest, provider: Annotated[LLMProvider, Depends(get_provider)]
) -> ChatResponse:
    return ChatResponse(answer=await provider.chat(request.message))


@app.post("/document-answer")
async def answer_document(
    request: DocumentAnswerRequest,
    provider: Annotated[DocumentAnswerProvider, Depends(get_document_provider)],
) -> DocumentAnswer:
    return await provider.answer(request.question, request.excerpts)


@app.post("/agent", responses={504: {"model": AgentResult}})
async def run_agent(
    request: AgentRequest, response: Response, agent: Annotated[Agent, Depends(get_agent)]
) -> AgentResult:
    result = await agent.run(request.task, request.log_text)
    if result.status == "timeout":
        response.status_code = 504
    return result


@app.post("/documents")
async def index_document(
    file: Annotated[UploadFile, File()],
    document_search: Annotated[DocumentSearch, Depends(get_document_search)],
) -> IndexedDocument:
    filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Upload a document no larger than 10 MiB.")

    try:
        return await document_search.index_document(filename, data)
    except UnsupportedDocument as exc:
        raise HTTPException(status_code=415, detail=str(exc)) from exc
    except TooManyChunks as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except InvalidDocument as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/search")
async def search_documents(
    request: SearchRequest,
    document_search: Annotated[DocumentSearch, Depends(get_document_search)],
) -> list[SearchHit]:
    return await document_search.search(
        request.query,
        request.limit,
        strategy=request.strategy,
        candidate_limit=request.candidate_limit,
    )
