import json

import httpx
import pytest

from benchmarks.inference import measure_request, summarize

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


async def test_stream_timing_uses_content_events_and_server_token_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events = [
        {"response": "", "done": False},
        {"response": "1, ", "done": False},
        {"response": "2", "done": False},
        {"response": "", "done": True, "prompt_eval_count": 256, "eval_count": 3, "eval_duration": 60_000_000},
    ]
    times = iter([0.0, 0.1, 0.4, 0.5, 0.6, 0.65])
    monkeypatch.setattr("benchmarks.inference.perf_counter", lambda: next(times))

    def handle(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="\n".join(map(json.dumps, events)) + "\n")

    async with httpx.AsyncClient(base_url="http://local", transport=httpx.MockTransport(handle)) as client:
        result = await measure_request(client, {}, 256)
    assert result["error"] is None
    assert result["text_events"] == 2
    assert result["ttft_ms"] == pytest.approx(400)
    assert result["tpot_ms"] == pytest.approx(50)
    assert result["text_event_gap_ms"]["p50"] == pytest.approx(100)
    assert result["server_decode_tokens_per_second"] == pytest.approx(50)


@pytest.mark.parametrize(
    ("http_status", "events", "expected"),
    [
        (503, [], "http_503"),
        (200, [{"response": "partial"}], "incomplete_stream"),
        (200, [{"response": "1", "done": True, "prompt_eval_count": 255, "eval_count": 1}],
         "input_token_count_mismatch"),
    ],
)
async def test_wave_preserves_request_failures(http_status: int, events: list[dict], expected: str) -> None:
    def handle(_: httpx.Request) -> httpx.Response:
        return httpx.Response(http_status, text="\n".join(map(json.dumps, events)))

    async with httpx.AsyncClient(base_url="http://local", transport=httpx.MockTransport(handle)) as client:
        result = await measure_request(client, {}, 256)
    assert result["error"] == expected


def test_batch_throughput_uses_all_measured_wall_time() -> None:
    success = {
        "error": None, "output_tokens": 128, "ttft_ms": 400, "tpot_ms": 20, "wall_ms": 3000,
        "model_load_ms": 30, "prompt_eval_ms": 80, "server_decode_tokens_per_second": 50,
    }
    common = {
        "input_tokens": 256, "concurrency": 2, "state": "cold",
        "memory_before": {"ollama_size_vram_bytes": 0},
        "memory_during": [{"ollama_size_vram_bytes": 25}],
        "memory_after": {"ollama_size_vram_bytes": 24},
    }
    (result,) = summarize([
        {**common, "requests": [success, success], "wall_seconds": 3},
        {**common, "requests": [success, {"error": "timeout"}], "wall_seconds": 7},
    ])
    assert result["error_rate"] == 0.25
    assert result["system_output_tokens_per_second"] == pytest.approx(384 / 10)
    assert result["ttft_ms"] == {"n": 3, "p50": 400, "p95": 400}
    assert result["ollama_size_vram_bytes_max"] == 25
