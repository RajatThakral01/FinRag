"""Cross-encoder reranker (local, no API calls)."""

from __future__ import annotations

import logging
from functools import lru_cache

from sentence_transformers import CrossEncoder

from app.core.config import settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def get_reranker() -> CrossEncoder:
    logger.info("loading reranker %s", settings.reranker_model)
    return CrossEncoder(settings.reranker_model, max_length=512)


def rerank_scores(query: str, texts: list[str]) -> list[float]:
    """Relevance logits for (query, text) pairs; higher is more relevant."""
    if not texts:
        return []
    scores = get_reranker().predict([(query, t) for t in texts], show_progress_bar=False)
    return [float(s) for s in scores]
