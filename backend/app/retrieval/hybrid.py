"""
Hybrid retrieval within one company's filings for chosen fiscal years:

  every planned query → vector KNN + full-text ranking (Postgres)
  → Reciprocal Rank Fusion across all ranked lists
  → boilerplate filter → cross-encoder rerank against the user's question → top-k.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from app.core.config import settings
from app.retrieval import store
from app.retrieval.embeddings import embed_query
from app.retrieval.reranker import rerank_scores

logger = logging.getLogger(__name__)

RRF_K = 60

# Sections that almost never hold what users ask about.
NOISE_SECTIONS = ("legal proceedings", "mine safety", "item 16")


@dataclass
class Chunk:
    chunk_id: str
    text: str
    company: str
    ticker: str
    section_name: str
    item_number: str
    chunk_type: str  # prose | table | xbrl
    table_name: str
    fiscal_year: int | None
    rrf_score: float = 0.0
    rerank_score: float | None = None
    document_id: int | None = None
    accession: str = ""
    source_url: str = ""
    period_end: str = ""  # ISO date of the filing's fiscal period end

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> Chunk:
        pe = row.get("period_end")
        return cls(
            chunk_id=row["id"],
            text=row["text"],
            company=row.get("company") or "",
            ticker=row["ticker"],
            section_name=row.get("section_name") or "",
            item_number=row.get("item") or "",
            chunk_type=row.get("chunk_type") or "",
            table_name=row.get("table_name") or "",
            fiscal_year=row.get("fiscal_year"),
            document_id=row.get("document_id"),
            accession=row.get("accession") or "",
            source_url=row.get("source_url") or "",
            period_end=pe.isoformat() if isinstance(pe, date) else (pe or ""),
        )


def _is_noise(chunk: Chunk) -> bool:
    section = chunk.section_name.lower()
    return any(n in section for n in NOISE_SECTIONS)


def rrf_fuse(ranked_lists: list[list[Chunk]]) -> list[Chunk]:
    """Reciprocal Rank Fusion: score = Σ 1 / (RRF_K + rank). Dedupes by chunk_id."""
    scores: dict[str, float] = {}
    chunks: dict[str, Chunk] = {}
    for ranked in ranked_lists:
        for rank, chunk in enumerate(ranked, start=1):
            scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0.0) + 1.0 / (RRF_K + rank)
            chunks.setdefault(chunk.chunk_id, chunk)
    fused = sorted(chunks.values(), key=lambda c: scores[c.chunk_id], reverse=True)
    for c in fused:
        c.rrf_score = scores[c.chunk_id]
    return fused


def candidates(
    query: str, ticker: str, years: list[int] | None, n: int, doc_ids: list[int] | None = None
) -> list[list[Chunk]]:
    """Vector and keyword ranked lists for one query."""
    vec = [
        Chunk.from_row(r)
        for r in store.vector_search(embed_query(query), ticker, years, n, doc_ids)
    ]
    kw = [Chunk.from_row(r) for r in store.keyword_search(query, ticker, years, n, doc_ids)]
    return [vec, kw]


def search(
    question: str,
    queries: list[str],
    ticker: str,
    years: list[int] | None,
    k: int,
    *,
    filter_noise: bool = True,
    rerank: bool | None = None,
    doc_ids: list[int] | None = None,
) -> list[Chunk]:
    """Top-k chunks for one company. `question` drives reranking; `queries` drive recall."""
    all_queries = list(dict.fromkeys([question, *queries]))  # dedupe, keep order
    ranked_lists: list[list[Chunk]] = []
    for q in all_queries:
        ranked_lists.extend(candidates(q, ticker, years, settings.candidates_per_query, doc_ids))
    fused = rrf_fuse(ranked_lists)

    if filter_noise:
        kept = [c for c in fused if not _is_noise(c)]
        fused = kept if len(kept) >= 2 else fused

    use_rerank = settings.rerank_enabled if rerank is None else rerank
    if not use_rerank:
        return fused[:k]

    # The cross-encoder (trained on web passages) favours prose that *discusses* a metric
    # over the statement table that *contains* it, so it votes as one more ranked list
    # instead of overriding the fused order (measured: evals/retrieval_eval.py).
    pool = fused[: settings.rerank_pool]
    for chunk, score in zip(pool, rerank_scores(question, [c.text for c in pool]), strict=True):
        chunk.rerank_score = score
    by_rerank = {
        c.chunk_id: r for r, c in enumerate(sorted(pool, key=lambda c: -(c.rerank_score or 0.0)), 1)
    }
    w = settings.rerank_weight

    def final(item: tuple[int, Chunk]) -> float:
        rank, c = item
        return 1.0 / (RRF_K + rank) + w / (RRF_K + by_rerank[c.chunk_id])

    ranked = [c for _, c in sorted(enumerate(pool, 1), key=final, reverse=True)]
    return ranked[:k]
