from math import isfinite
from threading import Lock
from typing import Protocol

from anyio import to_thread

from backend.provider import ProviderResponseError, ProviderUnavailable
from backend.qdrant_store import SearchHit

DEFAULT_RERANKER_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
DEFAULT_RERANKER_REVISION = "1427fd652930e4ba29e8149678df786c240d8825"


class Reranker(Protocol):
    async def scores(self, query: str, passages: list[str]) -> list[float]: ...


class CrossEncoderReranker:
    def __init__(self, model: str = DEFAULT_RERANKER_MODEL, revision: str | None = None) -> None:
        self.model = model
        self.revision = revision or (
            DEFAULT_RERANKER_REVISION if model == DEFAULT_RERANKER_MODEL else None
        )
        self._encoder = None
        self._lock = Lock()

    async def scores(self, query: str, passages: list[str]) -> list[float]:
        return await to_thread.run_sync(self._score_pairs, query, passages)

    def _score_pairs(self, query: str, passages: list[str]) -> list[float]:
        with self._lock:
            if self._encoder is None:
                try:
                    from sentence_transformers import CrossEncoder

                    self._encoder = CrossEncoder(
                        self.model, revision=self.revision, device="cpu", max_length=512
                    )
                except (ImportError, OSError, RuntimeError, ValueError) as exc:
                    raise ProviderUnavailable(
                        "Cross-Encoder unavailable. Install the rerank extra and check the model."
                    ) from exc
            try:
                scores = self._encoder.predict(
                    [(query, passage) for passage in passages], show_progress_bar=False
                )
                return [float(score) for score in scores]
            except (RuntimeError, TypeError, ValueError) as exc:
                raise ProviderResponseError("Cross-Encoder could not score the candidates.") from exc


async def rerank_candidates(
    reranker: Reranker, query: str, candidates: list[SearchHit]
) -> list[SearchHit]:
    if not candidates:
        return []
    scores = await reranker.scores(query, [hit.text for hit in candidates])
    if len(scores) != len(candidates) or not all(map(isfinite, scores)):
        raise ProviderResponseError("Cross-Encoder returned invalid scores.")
    # Stable sort retains fused order when scores are tied.
    return sorted(
        (
            hit.model_copy(update={"score": score})
            for hit, score in zip(candidates, scores, strict=True)
        ),
        key=lambda hit: -hit.score,
    )
