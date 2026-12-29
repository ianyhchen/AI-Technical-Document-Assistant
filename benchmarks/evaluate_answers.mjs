import { execFileSync, spawn } from 'node:child_process'
import { readFile, readdir, writeFile } from 'node:fs/promises'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { basename, join } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { presentAnswer } from '../frontend/src/answer.js'
import { generateAnswer, searchDocuments, uploadDocument } from '../frontend/src/api.js'

const root = fileURLToPath(new URL('../', import.meta.url))
const output = process.argv[2] || join(tmpdir(), 'phase4-answer-rerun.json')
const questions = JSON.parse(await readFile(join(root, 'datasets/phase3/queries.json'), 'utf8'))
const answerKey = JSON.parse(await readFile(join(root, 'datasets/phase3/answer-key.json'), 'utf8'))
if (questions.length !== Object.keys(answerKey).length || questions.some(q => !answerKey[q.id]?.length)) {
  throw new Error('The answer key must cover every evaluation question.')
}

const listener = createServer()
await new Promise(resolve => listener.listen(0, '127.0.0.1', resolve))
const port = listener.address().port
await new Promise(resolve => listener.close(resolve))
const api = `http://127.0.0.1:${port}`
const server = spawn('python', ['-c', `
import sys
from contextlib import asynccontextmanager

import uvicorn
from qdrant_client import AsyncQdrantClient
from backend.main import app, lifespan

@asynccontextmanager
async def isolated_lifespan(app):
    async with lifespan(app):
        index = AsyncQdrantClient(":memory:")
        app.state.document_search.store.client = index
        try:
            yield
        finally:
            await index.close()

app.router.lifespan_context = isolated_lifespan
uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
`, String(port)], { cwd: root, stdio: ['ignore', 'ignore', 'inherit'] })
const serverExited = new Promise(resolve => server.once('close', resolve))
const http = globalThis.fetch

try {
  for (let attempt = 0; ; attempt++) {
    if (server.exitCode !== null || attempt === 60) throw new Error('Isolated FastAPI did not start.')
    const health = await http(`${api}/health`).catch(() => null)
    if (health?.ok) break
    await sleep(250)
  }

  const ollama = process.env.OLLAMA_BASE_URL || 'http://localhost:11434'
  async function readLocal(url) {
    const response = await http(url)
    if (!response.ok) throw new Error(`Ollama returned HTTP ${response.status}.`)
    return response.json()
  }
  const [{ version }, { models }] = await Promise.all([
    readLocal(`${ollama}/api/version`),
    readLocal(`${ollama}/api/tags`),
  ])
  const chat = process.env.OLLAMA_DOCUMENT_MODEL || 'qwen3:4b-instruct-2507-q4_K_M'
  const embedding = process.env.OLLAMA_EMBEDDING_MODEL || 'qwen3-embedding:0.6b'
  const modelDigest = (name) => models.find(model =>
    model.name === name || model.name === `${name}:latest`,
  )?.digest ?? null

  let candidates
  let answerRequest
  globalThis.fetch = async (url, options) => {
    const route = url.slice('/api'.length)
    if (route === '/document-answer') answerRequest = JSON.parse(options.body)
    const response = await http(api + route, options)
    if (route === '/search' && response.ok) candidates = await response.clone().json()
    return response
  }

  let chunks = 0
  const documents = {}
  for (const folder of ['datasets/phase2', 'datasets/phase3/corpus']) {
    const directory = join(root, folder)
    for (const name of (await readdir(directory)).sort()) {
      const path = join(directory, name)
      const file = new File([await readFile(path)], basename(path))
      const record = await uploadDocument(file)
      documents[name] = record.document_id
      chunks += record.chunk_count
    }
  }

  const rows = []
  for (const { id, query } of questions) {
    candidates = []
    answerRequest = null
    const excerpts = await searchDocuments(query)
    const raw = excerpts.length ? await generateAnswer(query, excerpts) : null
    const displayed = raw === null
      ? null
      : await presentAnswer(raw.answer, excerpts, raw.citation_numbers)
    rows.push({
      id, question: query,
      retrieved: candidates.map(({ chunk_id, citation, score }) => ({ chunk_id, citation, score })),
      provided: excerpts.map(({ chunk_id, citation, score, text }) => ({ chunk_id, citation, score, text })),
      answer_request: answerRequest,
      raw_answer: raw?.answer ?? null,
      displayed_answer: displayed?.text ?? null,
      model_citation_numbers: displayed?.citedSources ?? [],
    })
    console.log(id, excerpts.length, displayed?.text ? 'answer' : 'empty display')
  }

  const run = {
    settings: {
      recorded_at: new Date().toISOString(),
      app_commit: execFileSync('git', ['rev-parse', 'HEAD'], { cwd: root, encoding: 'utf8' }).trim(),
      answer_pipeline: 'structured document-answer, local Ollama',
      ollama_version: version,
      chat_model: chat,
      chat_digest: modelDigest(chat),
      embedding_model: embedding,
      embedding_digest: modelDigest(embedding),
      vector_store: 'Qdrant client local (memory), cosine',
      document_count: Object.keys(documents).length,
      chunk_count: chunks,
      runs_per_question: 1,
    },
    documents,
    rows,
  }
  await writeFile(output, JSON.stringify(run, null, 2) + '\n')
  console.log(output)
} finally {
  globalThis.fetch = http
  if (server.exitCode === null) server.kill()
  await serverExited
}
