"""
Semantic retrieval cache (Postgres + pgvector).

A hit needs the same route, tickers and key (metric|years|config) and a question
embedding within `cache_similarity_threshold` cosine similarity. It stores the
retrieved chunks (not the answer), so a hit still goes through answer + verify.
Entries for a company are deleted whenever that company is re-ingested.
"""

from __future__ import annotations

import hashlib
from typing import Any

from sqlalchemy import delete, select, update

from app.core.config import settings
from app.db.engine import session_scope
from app.db.models import AnswerCache

CACHE_FORMAT = "v4"  # v4: per-share facts keep sub-cent precision (QA-D-01)


def _config_tag() -> str:
    """Retrieval settings that change what would be retrieved."""
    raw = "|".join(
        str(x)
        for x in (
            CACHE_FORMAT, settings.embedding_model, settings.reranker_model, settings.rerank_enabled,
            settings.candidates_per_query, settings.rerank_pool, settings.chunks_single_company,
            settings.chunks_per_company_multi,
        )
    )  # fmt: skip
    return hashlib.sha1(raw.encode()).hexdigest()[:8]


def _key(key: str) -> str:
    return f"{key}|{_config_tag()}"


def get_cache(
    route: str, tickers: list[str], key: str, embedding: list[float]
) -> list[dict[str, Any]] | None:
    max_distance = 1.0 - settings.cache_similarity_threshold
    with session_scope() as s:
        distance = AnswerCache.embedding.cosine_distance(embedding)
        row = s.execute(
            select(AnswerCache.id, AnswerCache.chunks, distance.label("d"))
            .where(
                AnswerCache.route == route,
                AnswerCache.key == _key(key),
                AnswerCache.tickers == sorted(tickers),
            )
            .order_by(distance)
            .limit(1)
        ).first()
        if row is None or row.d > max_distance:
            return None
        s.execute(
            update(AnswerCache).where(AnswerCache.id == row.id).values(hits=AnswerCache.hits + 1)
        )
        chunks: list[dict[str, Any]] = row.chunks.get("chunks", [])
        return chunks


def put_cache(
    route: str,
    tickers: list[str],
    key: str,
    embedding: list[float],
    question: str,
    chunks: list[dict],
) -> None:
    with session_scope() as s:
        s.add(
            AnswerCache(
                route=route,
                tickers=sorted(tickers),
                key=_key(key),
                question=question,
                embedding=embedding,
                chunks={"chunks": chunks},
            )
        )


def clear_cache(ticker: str | None = None) -> None:
    with session_scope() as s:
        q = delete(AnswerCache)
        if ticker:
            q = q.where(AnswerCache.tickers.contains([ticker]))
        s.execute(q)
