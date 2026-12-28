import argparse
import asyncio
import json
import os
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import httpx
from qdrant_client import AsyncQdrantClient

from backend.documents import CHUNK_OVERLAP, CHUNK_SIZE
from backend.evaluation import metrics_at_k
from backend.hybrid import BM25_B, BM25_K1, RRF_CONSTANT, reciprocal_rank_fusion
from backend.ollama import DEFAULT_EMBEDDING_MODEL, OllamaEmbedder
from backend.qdrant_store import QdrantStore
from backend.reranking import CrossEncoderReranker, rerank_candidates
from backend.retrieval import DocumentSearch

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "datasets" / "phase3"
TOP_K = (1, 3, 5)
CANDIDATE_LIMIT = 8


async def evaluate() -> dict:
    questions = json.loads((DATASET / "queries.json").read_text())
    files = sorted((ROOT / "datasets" / "phase2").iterdir()) + sorted(
        (DATASET / "corpus").iterdir()
    )
    embedding_model = os.getenv("OLLAMA_EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL)
    reranker = CrossEncoderReranker()
    qdrant = AsyncQdrantClient(":memory:")
    try:
        async with httpx.AsyncClient(
            base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            timeout=120,
            trust_env=False,
        ) as ollama:
            version = (await ollama.get("/api/version")).raise_for_status().json()["version"]
            tags = (await ollama.get("/api/tags")).raise_for_status().json()["models"]
            model_digest = next(tag["digest"] for tag in tags if tag["name"] == embedding_model)
            store = QdrantStore(qdrant, embedding_model)
            search = DocumentSearch(OllamaEmbedder(ollama, embedding_model), store, reranker)
            documents = {}
            for path in files:
                document = await search.index_document(path.name, path.read_bytes())
                documents[path.name] = document.document_id

            chunks = {chunk.chunk_id: chunk for chunk in await store.list_chunks()}
            cases: dict[str, list[tuple[list[str], set[str]]]] = {
                name: [] for name in ("dense", "bm25", "hybrid", "hybrid_rerank")
            }
            rows = []
            for question in questions:
                query = question["query"]
                relevant = {documents[name] for name in question["relevant"]}
                dense = await search.dense_search(query, CANDIDATE_LIMIT)
                lexical = await search.lexical_search(query, CANDIDATE_LIMIT)
                fused = reciprocal_rank_fusion((dense, lexical))[:CANDIDATE_LIMIT]
                reranked = await rerank_candidates(reranker, query, fused)
                rankings = {}
                for name, hits in zip(cases, (dense, lexical, fused, reranked), strict=True):
                    cases[name].append(([hit.document_id for hit in hits], relevant))
                    rankings[name] = [hit.chunk_id for hit in hits]
                rows.append(
                    {
                        **question,
                        "relevant_document_ids": sorted(relevant),
                        "rankings": rankings,
                        "rerank_candidate_recall": (
                            len({hit.document_id for hit in fused} & relevant) / len(relevant)
                        ),
                    }
                )
    finally:
        await qdrant.close()

    return {
        "settings": {
            "ollama_version": version,
            "embedding_model": embedding_model,
            "embedding_digest": model_digest,
            "reranker_model": reranker.model,
            "reranker_revision": reranker.revision,
            "reranker_device": "cpu",
            "vector_store": "Qdrant client local (memory), cosine",
            "chunk_size": CHUNK_SIZE,
            "chunk_overlap": CHUNK_OVERLAP,
            "candidate_limit": CANDIDATE_LIMIT,
            "rrf_constant": RRF_CONSTANT,
            "bm25_k1": BM25_K1,
            "bm25_b": BM25_B,
            "top_k": TOP_K,
            "question_count": len(questions),
            "questions_by_kind": dict(Counter(question["kind"] for question in questions)),
            "document_count": len(documents),
            "chunk_count": len(chunks),
        },
        "metrics": {
            name: {str(k): asdict(metrics_at_k(samples, k)) for k in TOP_K}
            for name, samples in cases.items()
        },
        "documents": documents,
        "chunks": {
            chunk_id: {
                "filename": chunk.filename,
                "document_id": chunk.document_id,
                "section": chunk.section,
            }
            for chunk_id, chunk in chunks.items()
        },
        "queries": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare retrieval strategies on the labeled corpus.")
    parser.add_argument("--output", type=Path, default=ROOT / "benchmarks" / "phase3-results.json")
    args = parser.parse_args()
    report = asyncio.run(evaluate())
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["metrics"], indent=2))
