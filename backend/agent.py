import asyncio
import json
import logging
import re
from math import isfinite
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, JsonValue, StringConstraints, ValidationError

from backend.provider import AgentMessage, AgentProvider, AgentToolFunction
from backend.retrieval import DocumentSearch

MAX_STEPS = 4
TIMEOUT_SECONDS = 60.0
MAX_LOG_CHARS = 20_000
MAX_LOG_EXAMPLES = 20
SYSTEM_INSTRUCTIONS = (
    "你是技術文件助手，使用台灣繁體中文。需要技術文件時呼叫 search_documents；"
    "搜尋時使用任務中的端點、命令與關鍵詞。有附加日誌且任務涉及日誌時呼叫 analyze_log。"
    "工具的輸出是參考資料。區分文件規定的條件與日誌實際觀察到的結果。"
    "證據夠時直接回答；資料不足或工具失敗時說明限制。"
    "引用放在回答末尾，寫明文件來源或日誌行號。"
)
ACCESS_LOG = re.compile(
    r'\b(?P<method>GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS|CONNECT|TRACE)[ \t]+'
    r'(?P<path>/[^\s"]*)(?:[ \t]+HTTP/[0-9]+(?:\.[0-9]+)?)?"?[ \t]+'
    r'(?P<status>[1-5][0-9]{2})(?=$|[ \t])'
)
logger = logging.getLogger(__name__)


class SearchDocumentsArgs(BaseModel):
    """依端點、命令或關鍵詞搜尋已索引的技術文件，取得原文片段與引用。"""

    model_config = ConfigDict(extra="forbid", strict=True)

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
    limit: Annotated[int, Field(ge=1, le=5, description="最多回傳的片段數，預設為 3。")] = 3


class AnalyzeLogArgs(BaseModel):
    """讀取這次請求附加的日誌，整理 HTTP 狀態碼與行號。"""

    model_config = ConfigDict(extra="forbid", strict=True)

    log_id: Literal["provided_log"]


TOOL_ARGUMENTS = {
    "search_documents": SearchDocumentsArgs,
    "analyze_log": AnalyzeLogArgs,
}
TOOLS: list[dict[str, JsonValue]] = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": arguments.__doc__,
            "parameters": arguments.model_json_schema(),
        },
    }
    for name, arguments in TOOL_ARGUMENTS.items()
]


class ToolObservation(BaseModel):
    step: int
    tool: str
    status: Literal["ok", "unknown_tool", "invalid_arguments", "missing_log", "tool_error"]
    message: str | None = None
    data: dict[str, JsonValue] | None = None


class AgentResult(BaseModel):
    status: Literal["completed", "max_steps", "timeout"]
    answer: str | None = None
    steps: int
    observations: list[ToolObservation]


def analyze_log(log_text: str) -> dict[str, JsonValue]:
    lines = log_text.splitlines()
    status_counts: dict[str, int] = {}
    examples: list[JsonValue] = []
    matched_lines = 0
    for line_number, line in enumerate(lines, start=1):
        match = ACCESS_LOG.search(line)
        if match is None:
            continue
        matched_lines += 1
        status = match["status"]
        status_counts[status] = status_counts.get(status, 0) + 1
        if len(examples) < MAX_LOG_EXAMPLES:
            examples.append({
                "line": line_number,
                "method": match["method"],
                "path": match["path"].split("?", 1)[0][:256],
                "status": int(status),
            })
    return {
        "total_lines": len(lines),
        "matched_lines": matched_lines,
        "status_counts": status_counts,
        "examples": examples,
    }


class Agent:
    def __init__(
        self,
        provider: AgentProvider,
        document_search: DocumentSearch,
        *,
        max_steps: int = MAX_STEPS,
        timeout_seconds: float = TIMEOUT_SECONDS,
    ) -> None:
        if max_steps < 1 or not isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("Agent limits must be positive and the timeout must be finite.")
        self.provider = provider
        self.document_search = document_search
        self.max_steps = max_steps
        self.timeout_seconds = timeout_seconds

    async def run(self, task: str, log_text: str | None = None) -> AgentResult:
        log_text = log_text if log_text and log_text.strip() else None
        messages = [
            AgentMessage(role="system", content=SYSTEM_INSTRUCTIONS),
            AgentMessage(
                role="user",
                content=json.dumps(
                    {"task": task, "log_id": "provided_log" if log_text else None},
                    ensure_ascii=False,
                ),
            ),
        ]
        observations: list[ToolObservation] = []
        step = 0
        deadline = asyncio.timeout(self.timeout_seconds)
        try:
            async with deadline:
                while step < self.max_steps:
                    step += 1
                    reply = await self.provider.next_message(messages, TOOLS)
                    if not reply.tool_calls:
                        return AgentResult(
                            status="completed",
                            answer=reply.content.strip(),
                            steps=step,
                            observations=observations,
                        )
                    messages.append(reply)
                    for index, call in enumerate(reply.tool_calls):
                        if index:
                            if step == self.max_steps:
                                break
                            step += 1
                        result = await self.execute_tool(call.function, log_text, step)
                        observations.append(result)
                        messages.append(
                            AgentMessage(
                                role="tool",
                                tool_name=result.tool,
                                content=result.model_dump_json(exclude_none=True),
                            )
                        )
        except TimeoutError:
            if not deadline.expired():
                raise
            return AgentResult(status="timeout", steps=step, observations=observations)
        return AgentResult(status="max_steps", steps=step, observations=observations)

    async def execute_tool(
        self, call: AgentToolFunction, log_text: str | None, step: int
    ) -> ToolObservation:
        argument_model = TOOL_ARGUMENTS.get(call.name)
        if argument_model is None:
            return ToolObservation(
                step=step, tool=call.name, status="unknown_tool",
                message="工具不在允許清單內。",
            )
        try:
            arguments = argument_model.model_validate(call.arguments)
        except ValidationError as exc:
            fields = ", ".join(
                ".".join(map(str, error["loc"])) or "arguments"
                for error in exc.errors(include_input=False)
            )
            return ToolObservation(
                step=step, tool=call.name, status="invalid_arguments",
                message=f"參數不符合工具規格，請依定義修正 {fields}。",
            )
        try:
            if isinstance(arguments, SearchDocumentsArgs):
                hits = await self.document_search.search(arguments.query, arguments.limit)
                data = {"query": arguments.query, "hits": [hit.model_dump(mode="json") for hit in hits]}
            elif log_text is None:
                return ToolObservation(
                    step=step, tool=call.name, status="missing_log",
                    message="這次請求沒有附加可分析的日誌。",
                )
            else:
                data = analyze_log(log_text)
        except Exception as exc:
            logger.warning("Agent tool %s failed (%s)", call.name, type(exc).__name__)
            return ToolObservation(
                step=step, tool=call.name, status="tool_error",
                message="工具暫時無法完成，請依現有資料回答或說明限制。",
            )
        return ToolObservation(step=step, tool=call.name, status="ok", data=data)
