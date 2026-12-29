import asyncio
import json
from collections.abc import Sequence
from pathlib import Path

import httpx
import pytest
from pydantic import JsonValue

from backend.agent import MAX_LOG_CHARS, Agent, analyze_log
from backend.main import app, get_agent
from backend.ollama import OllamaAgentProvider
from backend.provider import AgentMessage, AgentToolCall, AgentToolFunction, ProviderUnavailable
from backend.qdrant_store import SearchHit

pytestmark = pytest.mark.anyio
LOG_TEXT = (Path(__file__).resolve().parents[1] / "datasets/phase5/api-health.txt").read_text()


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


class SearchStub:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.calls: list[tuple[str, int]] = []
        self.error = error

    async def search(self, query: str, limit: int) -> list[SearchHit]:
        self.calls.append((query, limit))
        if self.error:
            raise self.error
        return [SearchHit(
            chunk_id="chunk-1", document_id="doc-1", filename="deployment.md", page=None,
            section="服務啟動", text="GET /health 回傳 200 即代表就緒。", score=0.9,
        )]


class ModelStub:
    def __init__(self, replies: Sequence[AgentMessage]) -> None:
        self.replies = iter(replies)
        self.histories: list[list[AgentMessage]] = []

    async def next_message(
        self, messages: list[AgentMessage], tools: list[dict[str, JsonValue]]
    ) -> AgentMessage:
        self.histories.append(messages.copy())
        return next(self.replies)


def propose(name: str, arguments: JsonValue) -> AgentMessage:
    return AgentMessage(
        role="assistant", tool_calls=[AgentToolCall(function=AgentToolFunction(name=name, arguments=arguments))]
    )


async def request_agent(agent: Agent, payload: dict[str, JsonValue]) -> httpx.Response:
    app.dependency_overrides[get_agent] = lambda: agent
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            return await client.post("/agent", json=payload)
    finally:
        app.dependency_overrides.pop(get_agent)


@pytest.mark.parametrize("as_batch", [False, True])
async def test_agent_endpoint_passes_both_tool_observations_to_ollama(as_batch: bool) -> None:
    search_call = propose("search_documents", {"query": "API 就緒條件", "limit": 2})
    log_call = propose("analyze_log", {"log_id": "provided_log"})
    final = AgentMessage(role="assistant", content="文件要求 200。日誌有兩筆 503。")
    if as_batch:
        batch = AgentMessage(role="assistant", tool_calls=search_call.tool_calls + log_call.tool_calls)
        replies = iter([batch, final])
    else:
        replies = iter([search_call, log_call, final])
    requests: list[dict] = []

    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/chat"
        payload = json.loads(request.content)
        requests.append(payload)
        return httpx.Response(200, json={"message": next(replies).model_dump(exclude_none=True)})

    search = SearchStub()
    async with httpx.AsyncClient(
        base_url="http://ollama", transport=httpx.MockTransport(handle)
    ) as ollama:
        api_response = await request_agent(
            Agent(OllamaAgentProvider(ollama, model="test-model"), search),
            {"task": "依文件和日誌判斷 API 是否就緒", "log_text": LOG_TEXT},
        )
    assert api_response.status_code == 200
    body = api_response.json()
    assert (body["status"], body["steps"], body["answer"]) == ("completed", 3, final.content)
    assert search.calls == [("API 就緒條件", 2)]
    assert [item["tool"] for item in body["observations"]] == ["search_documents", "analyze_log"]
    assert body["observations"][0]["data"]["hits"][0]["citation"] == "deployment.md › 服務啟動"
    assert body["observations"][1]["data"]["status_counts"] == {"503": 2}
    expected_turns = 2 if as_batch else 3
    assert [request["model"] for request in requests] == ["test-model"] * expected_turns
    assert [request["stream"] for request in requests] == [False] * expected_turns
    assert [item["function"]["name"] for item in requests[0]["tools"]] == ["search_documents", "analyze_log"]
    assert requests[0]["tools"][0]["function"]["parameters"]["properties"]["limit"]["maximum"] == 5
    assert "Application startup complete" not in requests[0]["messages"][1]["content"]
    history = requests[-1]["messages"]
    roles = ["system", "user", "assistant", "tool"]
    if not as_batch:
        roles.append("assistant")
    assert [item["role"] for item in history] == [*roles, "tool"]
    assert history[2]["tool_calls"][0]["function"]["arguments"]["limit"] == 2
    assert history[3]["tool_name"] == "search_documents"
    assert history[-1]["tool_name"] == "analyze_log"
    assert json.loads(history[-1]["content"])["data"]["examples"][0]["line"] == 2


@pytest.mark.parametrize(
    ("name", "arguments", "status"),
    [
        ("restart_service", {}, "unknown_tool"),
        ("search_documents", {"query": "health", "limit": 100}, "invalid_arguments"),
        ("search_documents", {"query": "health", "limit": "2"}, "invalid_arguments"),
        ("search_documents", {"query": "health", "limit": True}, "invalid_arguments"),
        ("search_documents", {"query": "health", "limit": 2, "extra": True}, "invalid_arguments"),
        ("search_documents", "health", "invalid_arguments"),
        ("analyze_log", {"log_id": "/tmp/other.log"}, "invalid_arguments"),
    ],
)
async def test_invalid_proposals_do_not_run_and_allow_a_corrected_call(
    name: str, arguments: JsonValue, status: str
) -> None:
    search = SearchStub()
    model = ModelStub([
        propose(name, arguments),
        propose("search_documents", {"query": " health ", "limit": 2}),
        AgentMessage(role="assistant", content="完成。"),
    ])
    result = await Agent(model, search).run("查文件")
    assert result.status == "completed"
    assert result.steps == 3
    assert [item.status for item in result.observations] == [status, "ok"]
    assert json.loads(model.histories[1][-1].content)["status"] == status
    assert search.calls == [("health", 2)]


async def test_tool_execution_error_and_missing_log_are_observations() -> None:
    search = SearchStub(error=ProviderUnavailable("hidden upstream detail"))
    model = ModelStub([
        propose("search_documents", {"query": "health", "limit": 2}),
        propose("analyze_log", {"log_id": "provided_log"}),
        AgentMessage(role="assistant", content="無法確認。"),
    ])
    result = await Agent(model, search).run("查文件和日誌")
    assert [item.status for item in result.observations] == ["tool_error", "missing_log"]
    assert "hidden upstream detail" not in result.model_dump_json()
    assert json.loads(model.histories[2][-1].content)["status"] == "missing_log"


async def test_agent_counts_each_batched_tool_call_and_stops_at_max_steps() -> None:
    search = SearchStub()
    first = propose("search_documents", {"query": "health", "limit": 2})
    second = propose("analyze_log", {"log_id": "provided_log"})
    third = propose("search_documents", {"query": "second search", "limit": 2})
    batch = AgentMessage(role="assistant", tool_calls=first.tool_calls + second.tool_calls + third.tool_calls)
    model = ModelStub([batch])
    result = await Agent(model, search, max_steps=2).run("查文件和日誌", LOG_TEXT)
    assert result.status == "max_steps"
    assert result.answer is None
    assert result.steps == 2
    assert search.calls == [("health", 2)]
    assert [item.tool for item in result.observations] == ["search_documents", "analyze_log"]
    assert [item.step for item in result.observations] == [1, 2]
    assert len(model.histories) == 1


@pytest.mark.parametrize("stall_in_tool", [False, True])
async def test_agent_timeout_cancels_pending_work_and_preserves_observations(stall_in_tool: bool) -> None:
    cancelled = asyncio.Event()

    async def block() -> None:
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    class SlowSearch(SearchStub):
        async def search(self, query: str, limit: int) -> list[SearchHit]:
            await block()
            return []

    class SlowModel(ModelStub):
        async def next_message(
            self, messages: list[AgentMessage], tools: list[dict[str, JsonValue]]
        ) -> AgentMessage:
            if len(self.histories) == 1 and not stall_in_tool:
                await block()
            return await super().next_message(messages, tools)

    model = SlowModel([
        propose("analyze_log", {"log_id": "provided_log"}),
        propose("search_documents", {"query": "health", "limit": 2}),
    ])
    response = await request_agent(
        Agent(model, SlowSearch(), timeout_seconds=0.03),
        {"task": "讀日誌並查文件", "log_text": LOG_TEXT},
    )
    assert response.status_code == 504
    payload = response.json()
    assert (payload["status"], payload["steps"], payload["answer"]) == ("timeout", 2, None)
    assert [row["tool"] for row in payload["observations"]] == ["analyze_log"]
    assert cancelled.is_set()


async def test_agent_endpoint_rejects_oversized_log_before_calling_model() -> None:
    model = ModelStub([])
    response = await request_agent(
        Agent(model, SearchStub()), {"task": "讀日誌", "log_text": "x" * (MAX_LOG_CHARS + 1)}
    )
    assert response.status_code == 422
    assert model.histories == []


async def test_agent_endpoint_maps_malformed_model_response_to_502() -> None:
    def handle(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"message": {"role": "assistant", "content": " "}})

    async with httpx.AsyncClient(
        base_url="http://ollama", transport=httpx.MockTransport(handle)
    ) as ollama:
        response = await request_agent(
            Agent(OllamaAgentProvider(ollama, model="test-model"), SearchStub()), {"task": "查文件"}
        )
    assert response.status_code == 502


def test_analyze_log_counts_real_matches_and_limits_examples() -> None:
    log = "\n".join(["unstructured 503", ""] + [
        f'INFO "GET /health?trace=example HTTP/1.1" {code} response'
        for code in [200] + [503] * 21
    ])
    data = analyze_log(log)
    assert data["total_lines"] == 24
    assert data["matched_lines"] == 22
    assert data["status_counts"] == {"200": 1, "503": 21}
    assert len(data["examples"]) == 20
    assert data["examples"][0] == {"line": 3, "method": "GET", "path": "/health", "status": 200}
