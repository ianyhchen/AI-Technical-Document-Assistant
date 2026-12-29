import argparse
import asyncio
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import httpx

from backend.ollama import OllamaDocumentProvider, OllamaProvider
from backend.provider import ProviderResponseError, ProviderTimeout, ProviderUnavailable

ROOT = Path(__file__).resolve().parents[1]
BENCHMARKS = ROOT / "benchmarks"
OLLAMA_URL = "http://127.0.0.1:11434"
RENDER_ANSWERS = r"""
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { pathToFileURL } from 'node:url'
import { presentAnswer } from './frontend/src/answer.js'

const run = JSON.parse(readFileSync(0, 'utf8'))
const original = execFileSync('git', ['show',
  run.settings.legacy_commit + ':frontend/src/answer.js'], { encoding: 'utf8' })
const resolve = createRequire(new URL('./frontend/package.json', import.meta.url)).resolve
const opencc = pathToFileURL(resolve('opencc-js/cn2t')).href
const source = original.replace("'opencc-js/cn2t'", JSON.stringify(opencc))
const legacy = await import('data:text/javascript;base64,' + Buffer.from(source).toString('base64'))

const provided = new Map(run.questions.map(question => [question.id, question.provided]))
for (const group of Object.values(run.groups)) {
  const render = group.flow === 'legacy' ? legacy.presentAnswer : presentAnswer
  for (const row of group.rows) {
    const display = row.answer === null ? { text: '', citedSources: [] }
      : await render(row.answer, provided.get(row.id), row.citation_numbers)
    row.displayed_answer = display.text
    row.displayed_citations = display.citedSources
  }
}
console.log(JSON.stringify(run, null, 2))
"""


async def run_comparison() -> dict:
    legacy = json.loads((BENCHMARKS / "phase4-answer-run.json").read_text())
    structured = json.loads((BENCHMARKS / "phase4-answer-improved-run.json").read_text())
    queries = json.loads((ROOT / "datasets/phase3/queries.json").read_text())
    answer_key = json.loads((ROOT / "datasets/phase3/answer-key.json").read_text())
    questions = [
        {key: row[key] for key in ("id", "question", "provided", "prompt")}
        for row in legacy["rows"]
    ]
    if (
        [(row["id"], row["question"]) for row in questions]
        != [(row["id"], row["query"]) for row in queries]
        or set(answer_key) != {row["id"] for row in questions}
        or len(questions) != 24
        or sum(len(row["provided"]) for row in questions) != 66
        or [row["provided"] for row in questions] != [row["provided"] for row in structured["rows"]]
    ):
        raise ValueError("The saved inputs do not match the original evaluation fixtures.")

    last_response: dict = {}

    async def record_response(response: httpx.Response) -> None:
        if response.request.url.path == "/api/chat" and response.is_success:
            await response.aread()
            last_response.update(response.json())

    models = {"old": legacy["settings"], "new": structured["settings"]}
    groups = {}
    async with httpx.AsyncClient(
        base_url=OLLAMA_URL,
        timeout=httpx.Timeout(120.0, connect=3.0),
        trust_env=False,
        event_hooks={"response": [record_response]},
    ) as client:
        version = (await client.get("/api/version")).raise_for_status().json()["version"]
        tags = (await client.get("/api/tags")).raise_for_status().json()["models"]
        digests = {tag["name"]: tag["digest"] for tag in tags}
        for settings in models.values():
            if digests.get(settings["chat_model"]) != settings["chat_digest"]:
                raise ValueError(f"Installed model digest differs for {settings['chat_model']}.")

        for model_key, settings in models.items():
            model = settings["chat_model"]
            legacy_provider = OllamaProvider(client, model)
            document_provider = OllamaDocumentProvider(client, model)
            for flow in ("legacy", "structured"):
                name = f"{model_key}_model_{flow}"
                rows = []
                for question in questions:
                    last_response.clear()
                    answer, citations, error = None, [], None
                    try:
                        if flow == "legacy":
                            answer = await legacy_provider.chat(question["prompt"].strip())
                        else:
                            result = await document_provider.answer(
                                question["question"].strip(),
                                [item["text"].strip() for item in question["provided"]],
                            )
                            answer, citations = result.answer, result.citation_numbers
                    except (ProviderResponseError, ProviderTimeout, ProviderUnavailable) as exc:
                        error = {"type": type(exc).__name__, "detail": str(exc)}

                    rows.append({
                        "id": question["id"],
                        "answer": answer,
                        "citation_numbers": citations,
                        "error": error,
                        "ollama_content": last_response.get("message", {}).get("content"),
                        "done_reason": last_response.get("done_reason"),
                        "prompt_tokens": last_response.get("prompt_eval_count"),
                        "output_tokens": last_response.get("eval_count"),
                    })
                    print(name, question["id"], error["type"] if error else "ok", flush=True)
                groups[name] = {"model": model, "digest": digests[model], "flow": flow, "rows": rows}

    return {
        "settings": {
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "ollama_version": version,
            "legacy_commit": legacy["settings"]["app_commit"],
            "legacy_options": "Ollama defaults for each model",
            "structured_options": {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 512},
            "runs_per_question_per_group": 1,
            "concurrency": 1,
            "provided_excerpts": 66,
        },
        "questions": questions,
        "groups": groups,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay the same inputs through four answer configurations.")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    run = asyncio.run(run_comparison())
    rendered = subprocess.run(
        ["node", "--input-type=module", "-e", RENDER_ANSWERS],
        cwd=ROOT,
        input=json.dumps(run, ensure_ascii=False),
        capture_output=True,
        check=True,
        encoding="utf-8",
    )
    args.output.write_text(rendered.stdout, encoding="utf-8")


if __name__ == "__main__":
    main()
