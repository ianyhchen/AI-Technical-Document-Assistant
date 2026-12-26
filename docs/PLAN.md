# Development Plan

## Project

AI Technical Document Assistant

## Target Features

- Local LLM document Q&A
- Dense and hybrid retrieval
- Cross-encoder reranking
- Retrieval evaluation
- Simple AI Agent
- Basic OCR extraction
- Inference benchmark
- Vue 3 demo UI

## Recommended Stack

- Python 3.12
- FastAPI
- Vue 3 + Vite
- Qdrant
- Ollama
- vLLM-Metal or MLX LM
- PyMuPDF
- Sentence Transformers
- pytest
- Docker Compose only for Qdrant

## Phase 0 — Repository Bootstrap

Estimated time: 30–45 minutes

Tasks:

- Inspect the repository
- Create the basic directory structure
- Create backend and frontend placeholders
- Create `.env.example`
- Create README
- Confirm Python, Node.js, Docker, and Ollama availability

Acceptance criteria:

- Repository structure is clear
- Basic commands are documented
- No application feature is implemented yet

## Phase 1 — LLM Provider and Basic API

Estimated time: 2–3 hours

Tasks:

- Create an LLM provider interface
- Implement Ollama provider
- Add a basic `/health` endpoint
- Add a basic `/chat` endpoint
- Support non-streaming response first
- Add timeout and error handling
- Add pytest tests

Acceptance criteria:

- Backend starts locally
- Ollama can be called through FastAPI
- Provider failures return clear errors
- Tests pass

## Phase 2 — Document Ingestion and Dense Retrieval

Estimated time: 3–4 hours

Tasks:

- Support Markdown and text files
- Add PDF extraction with PyMuPDF
- Implement chunking
- Preserve source filename, page, section, and chunk ID
- Generate embeddings
- Store vectors in Qdrant
- Implement dense search

Acceptance criteria:

- A document can be indexed
- A query returns source chunks
- Metadata is preserved
- Retrieval results include document citations

## Phase 3 — Hybrid Search, Reranking, and Evaluation

Estimated time: 5 hours

Tasks:

- Add BM25 or equivalent sparse retrieval
- Implement Reciprocal Rank Fusion
- Add cross-encoder reranking
- Create 20–30 labeled evaluation questions
- Implement Hit Rate@K
- Implement Recall@K
- Implement MRR@K
- Compare dense, hybrid, and reranked retrieval

Acceptance criteria:

- Retrieval strategies can be compared
- Metrics are calculated from labeled data
- Results are saved as JSON or CSV
- No benchmark result is hardcoded

## Phase 4 — Minimal Vue UI

Estimated time: 3 hours

Tasks:

- Create Vue 3 + Vite frontend
- Add Chat view
- Add document upload control
- Display answer and source citations
- Add Evaluation view
- Add Benchmark view placeholder
- Add loading and error states

Acceptance criteria:

- Frontend runs locally
- User can submit a question
- Answer and sources are visible
- Evaluation results can be displayed

## Phase 5 — Simple Agent and OCR

Estimated time: 2–3 hours

Tasks:

- Implement a bounded Agent Loop
- Add `search_documents` tool
- Add `analyze_log` tool
- Validate tool arguments
- Add max steps and timeout
- Add one OCR or structured extraction example

Acceptance criteria:

- Agent can call at least one tool
- Invalid arguments are rejected
- Agent cannot run indefinitely
- Tool results are included in the final answer

## Phase 6 — Inference Benchmark

Estimated time: 5–6 hours

Tasks:

- Benchmark Ollama
- Attempt vLLM-Metal or MLX LM
- Test different input lengths
- Test concurrency 1, 2, 4, and 8
- Record TTFT
- Record TPOT
- Record tokens per second
- Record memory observations
- Compare cold and warm requests

Acceptance criteria:

- Benchmark process is reproducible
- Configuration is recorded
- Results are stored in JSON or CSV
- Limitations are documented

## Phase 7 — Integration and Documentation

Estimated time: 2–3 hours

Tasks:

- Run the full demo
- Fix major integration problems
- Update README
- Update architecture diagram
- Update `docs/STATUS.md`
- Add a short technical summary
- Verify frontend build and backend tests

Acceptance criteria:

- A complete local demo can be shown
- Main commands are documented
- Known limitations are explicit
- No fake measurements remain