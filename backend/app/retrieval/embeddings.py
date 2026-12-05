"""Local sentence-transformers embeddings (no second API key)."""

from __future__ import annotations

import logging
import threading
from functools import lru_cache
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)
_lock = threading.Lock()


@lru_cache(maxsize=1)
def _model() -> Any:
    from sentence_transformers import SentenceTransformer

    logger.info("loading embedding model %s", settings.embedding_model)
    return SentenceTransformer(settings.embedding_model)


def embed_query(text: str) -> list[float]:
    with _lock:  # the model isn't safe to call from several threads at once
        vec = _model().encode(text, normalize_embeddings=True)
    return [float(x) for x in vec]


def embed_documents(texts: list[str], batch_size: int = 32) -> list[list[float]]:
    with _lock:
        vecs = _model().encode(
            texts, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False
        )
    return [[float(x) for x in v] for v in vecs]
