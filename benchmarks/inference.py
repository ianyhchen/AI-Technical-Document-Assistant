"""Measure a fixed workload against an isolated local Ollama server."""

import argparse
import asyncio
import json
import platform
import random
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

import httpx

from backend.ollama import DEFAULT_DOCUMENT_MODEL

INPUT_LENGTHS = (256, 1024, 4096)
CONCURRENCIES = (1, 2, 4, 8)
CONTEXT_TOKENS = 4608
OUTPUT_TOKENS = 128
SEED = 42
TIMEOUT_SECONDS = 180
MEMORY_INTERVAL_SECONDS = 0.5
PROMPT_SUFFIX = (
    "\nContinue counting consecutive integers from 1 through 1000, separated by commas.\n1, 2, 3,"
)


def prompt_for(serial: int, padding_tokens: int) -> str:
    marker = (serial * 95_173) % 1_000_000
    return f"{marker:06d}" + " note" * padding_tokens + PROMPT_SUFFIX


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    items = sorted(values)
    index = (len(items) - 1) * fraction
    lower = int(index)
    upper = min(lower + 1, len(items) - 1)
    return items[lower] + (items[upper] - items[lower]) * (index - lower)


def distribution(values: list[float]) -> dict:
    return {"n": len(values), "p50": percentile(values, 0.5), "p95": percentile(values, 0.95)}


def request_body(model: str, prompt: str, output_tokens: int) -> dict:
    return {
        "model": model, "prompt": prompt, "raw": True, "think": False,
        "stream": True, "keep_alive": "10m",
        "options": {
            "num_ctx": CONTEXT_TOKENS, "num_predict": output_tokens, "temperature": 0, "seed": SEED,
        },
    }


async def measure_request(client: httpx.AsyncClient, body: dict, expected_input: int) -> dict:
    start = perf_counter()
    arrivals: list[float] = []
    final = {}
    error = None
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            async with client.stream("POST", "/api/generate", json=body) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    received = perf_counter()
                    if not line:
                        continue
                    event = json.loads(line)
                    if not isinstance(event, dict):
                        error = "invalid_stream_event"
                        break
                    if event.get("error"):
                        error = "server_stream_error"
                        break
                    if isinstance(event.get("response"), str) and event["response"]:
                        arrivals.append(received)
                    if event.get("done") is True:
                        final = event
                        break
    except httpx.HTTPStatusError as exc:
        error = f"http_{exc.response.status_code}"
    except (TimeoutError, httpx.TimeoutException):
        error = "timeout"
    except (httpx.RequestError, ValueError) as exc:
        error = type(exc).__name__

    end = perf_counter()
    input_tokens = final.get("prompt_eval_count")
    output_tokens = final.get("eval_count")
    if error is None:
        if not final:
            error = "incomplete_stream"
        elif not arrivals or type(output_tokens) is not int or output_tokens < 1:
            error = "no_output_tokens"
        elif input_tokens != expected_input:
            error = "input_token_count_mismatch"
    ttft = (arrivals[0] - start) * 1000 if arrivals else None
    tpot = (
        (arrivals[-1] - arrivals[0]) * 1000 / (output_tokens - 1)
        if len(arrivals) > 1 and type(output_tokens) is int and output_tokens > 1 else None
    )
    decode_ns = final.get("eval_duration")
    load_ns = final.get("load_duration")
    prefill_ns = final.get("prompt_eval_duration")
    return {
        "error": error, "input_tokens": input_tokens, "output_tokens": output_tokens,
        "done_reason": final.get("done_reason"), "wall_ms": (end - start) * 1000,
        "ttft_ms": ttft, "tpot_ms": tpot, "text_events": len(arrivals),
        "text_event_gap_ms": distribution([(b - a) * 1000 for a, b in zip(arrivals, arrivals[1:])]),
        "model_load_ms": load_ns / 1e6 if type(load_ns) is int else None,
        "prompt_eval_ms": prefill_ns / 1e6 if type(prefill_ns) is int else None,
        "server_decode_tokens_per_second": output_tokens * 1e9 / decode_ns
        if type(output_tokens) is int and type(decode_ns) is int and decode_ns > 0 else None,
    }


async def calibrate(client: httpx.AsyncClient, model: str, target: int, marker: int) -> int:
    padding = target - 32
    for attempt in range(4):
        body = request_body(model, prompt_for(marker + attempt, padding), 1)
        body["stream"] = False
        response = (await client.post("/api/generate", json=body)).raise_for_status().json()
        observed = response["prompt_eval_count"]
        if observed == target:
            return padding
        padding += target - observed
    raise RuntimeError(f"Could not calibrate a {target}-token prompt.")


async def running_model(client: httpx.AsyncClient, model: str) -> dict | None:
    models = (await client.get("/api/ps")).raise_for_status().json()["models"]
    return next((item for item in models if item["name"] == model), None)


async def prepare_cold(client: httpx.AsyncClient, model: str) -> None:
    if await running_model(client, model) is not None:
        body = {"model": model, "prompt": "", "stream": False, "keep_alive": 0}
        (await client.post("/api/generate", json=body)).raise_for_status()
    async with asyncio.timeout(20):
        while await running_model(client, model) is not None:
            await asyncio.sleep(0.2)


async def system_memory() -> dict:
    try:
        process = await asyncio.create_subprocess_exec(
            "vm_stat", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
    except FileNotFoundError:
        return {}
    output, _ = await process.communicate()
    report = output.decode()
    size = re.search(r"page size of (\d+) bytes", report)
    if size is None:
        return {}
    result = {}
    for label, key in (
        ("Pages free", "system_free_bytes"),
        ("Pages wired down", "system_wired_bytes"),
        ("Pages occupied by compressor", "system_compressor_bytes"),
    ):
        value = re.search(rf"^{label}:\s+(\d+)\.", report, re.M)
        if value:
            result[key] = int(size[1]) * int(value[1])
    return result


async def memory_sample(client: httpx.AsyncClient, model: str) -> dict:
    sample = await system_memory()
    try:
        async with asyncio.timeout(2):
            active = await running_model(client, model)
    except (TimeoutError, httpx.HTTPError) as exc:
        return {**sample, "ollama_sample_error": type(exc).__name__}
    return {
        **sample,
        "model_resident": active is not None,
        "ollama_model_size_bytes": active.get("size") if active else 0,
        "ollama_size_vram_bytes": active.get("size_vram") if active else 0,
        "ollama_context_length": active.get("context_length") if active else None,
    }


async def measure_wave(client: httpx.AsyncClient, model: str, target: int, bodies: list[dict]) -> dict:
    before = await memory_sample(client, model)
    samples: list[dict] = []
    done = asyncio.Event()

    async def sample_while_running() -> None:
        while not done.is_set():
            samples.append(await memory_sample(client, model))
            try:
                await asyncio.wait_for(done.wait(), timeout=MEMORY_INTERVAL_SECONDS)
            except TimeoutError:
                pass

    sampler = asyncio.create_task(sample_while_running())
    start = perf_counter()
    try:
        requests = await asyncio.gather(*(measure_request(client, body, target) for body in bodies))
    finally:
        elapsed = perf_counter() - start
        done.set()
        await sampler
    after = await memory_sample(client, model)
    return {
        "wall_seconds": elapsed, "requests": requests,
        "memory_before": before, "memory_during": samples, "memory_after": after,
    }


def summarize(waves: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = {}
    for wave in waves:
        key = wave["input_tokens"], wave["concurrency"], wave["state"]
        groups.setdefault(key, []).append(wave)
    summary = []
    for (target, concurrency, state), batches in sorted(groups.items()):
        requests = [req for wave in batches for req in wave["requests"]]
        successful = [req for req in requests if req["error"] is None]
        memory = [sample for wave in batches for sample in (
            wave["memory_before"], *wave["memory_during"], wave["memory_after"],
        )]
        row = {
            "input_tokens": target, "concurrency": concurrency, "state": state,
            "waves": len(batches), "requests": len(requests), "successful": len(successful),
            "error_rate": (len(requests) - len(successful)) / len(requests),
            "output_tokens": sum(req["output_tokens"] for req in successful),
        }
        row["system_output_tokens_per_second"] = row["output_tokens"] / sum(
            wave["wall_seconds"] for wave in batches
        )
        for metric in (
            "ttft_ms", "tpot_ms", "wall_ms", "model_load_ms", "prompt_eval_ms",
            "output_tokens", "server_decode_tokens_per_second",
        ):
            key = "output_tokens_per_request" if metric == "output_tokens" else metric
            row[key] = distribution([req[metric] for req in successful if req[metric] is not None])
        for field, function in (
            ("ollama_size_vram_bytes", max), ("ollama_context_length", max),
            ("system_wired_bytes", max), ("system_compressor_bytes", max), ("system_free_bytes", min),
        ):
            values = [sample[field] for sample in memory if sample.get(field) is not None]
            row[f"{field}_{function.__name__}"] = function(values) if values else None
        summary.append(row)
    return summary


def hardware() -> dict:
    info = {"architecture": platform.machine(), "macos": platform.mac_ver()[0]}
    if platform.system() == "Darwin":
        result = subprocess.run(
            ["system_profiler", "SPHardwareDataType"], capture_output=True, text=True, timeout=10, check=True
        )
        for label in ("Chip", "Memory"):
            match = re.search(rf"^\s*{label}:\s*(.+)$", result.stdout, re.M)
            if match:
                info[label.lower()] = match[1]
    return info


def save_report(path: Path, settings: dict, waves: list[dict], expected: int) -> None:
    report = {
        "complete": len(waves) == expected, "settings": settings, "summary": summarize(waves), "waves": waves,
    }
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


async def run(args: argparse.Namespace) -> None:
    waves: list[dict] = []
    serial = 0
    started = datetime.now(UTC).isoformat()
    async with httpx.AsyncClient(
        base_url=args.base_url, timeout=httpx.Timeout(TIMEOUT_SECONDS, connect=3), trust_env=False,
        limits=httpx.Limits(max_connections=16, max_keepalive_connections=16),
    ) as client:
        version = (await client.get("/api/version")).raise_for_status().json()["version"]
        models = (await client.get("/api/tags")).raise_for_status().json()["models"]
        model = next((item for item in models if item["name"] == args.model), None)
        if model is None:
            raise RuntimeError(f"Model {args.model!r} is not installed on this server.")
        padding = {
            target: await calibrate(client, args.model, target, 999_900 + index * 10)
            for index, target in enumerate(args.input_lengths)
        }
        settings = {
            "started_at": started, "runtime": "Ollama", "runtime_version": version,
            "model": args.model, "model_digest": model["digest"], "model_details": model["details"],
            "hardware": hardware(), "input_lengths": args.input_lengths, "concurrencies": args.concurrencies,
            "context_tokens": CONTEXT_TOKENS, "output_token_cap": args.output_tokens,
            "parallel_setting": args.server_parallel, "repetitions": args.repetitions,
            "temperature": 0, "seed": SEED, "timeout_seconds": TIMEOUT_SECONDS,
            "memory_interval_seconds": MEMORY_INTERVAL_SECONDS, "prompt_padding": padding,
        }
        cases = [(target, concurrency) for target in args.input_lengths for concurrency in args.concurrencies]
        expected = len(cases) * args.repetitions * 2
        order = random.Random(SEED)
        for repeat in range(1, args.repetitions + 1):
            order.shuffle(cases)
            for target, concurrency in cases:
                await prepare_cold(client, args.model)
                for state in ("cold", "warm"):
                    if state == "warm" and await running_model(client, args.model) is None:
                        raise RuntimeError("Model did not remain resident for the warm wave.")
                    bodies = [
                        request_body(args.model, prompt_for(index, padding[target]), args.output_tokens)
                        for index in range(serial + 1, serial + concurrency + 1)
                    ]
                    serial += concurrency
                    wave = await measure_wave(client, args.model, target, bodies)
                    wave.update(input_tokens=target, concurrency=concurrency, state=state, repeat=repeat)
                    waves.append(wave)
                    save_report(args.output, settings, waves, expected)
                    counts = [req["input_tokens"] for req in wave["requests"]]
                    errors = [req["error"] for req in wave["requests"] if req["error"]]
                    print(f"{len(waves):02}/{expected} {state} input={target} c={concurrency} "
                          f"{wave['wall_seconds']:.2f}s counts={counts} errors={errors}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:11436")
    parser.add_argument("--model", default=DEFAULT_DOCUMENT_MODEL)
    parser.add_argument("--input-lengths", nargs="+", type=int, choices=INPUT_LENGTHS, default=INPUT_LENGTHS)
    parser.add_argument("--concurrencies", nargs="+", type=int, choices=CONCURRENCIES, default=CONCURRENCIES)
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--output-tokens", type=int, default=OUTPUT_TOKENS)
    parser.add_argument("--server-parallel", type=int, default=8, help="record the configured OLLAMA_NUM_PARALLEL")
    parser.add_argument("--output", type=Path, default=Path("benchmarks/phase6-ollama-results.json"))
    args = parser.parse_args()
    if args.repetitions < 1 or args.server_parallel < 1 or not 2 <= args.output_tokens <= 512:
        parser.error("Repetitions and server parallelism must be positive, and output tokens must be 2–512.")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
