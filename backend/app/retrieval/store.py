"""
Chunk search in Postgres: exact vector KNN (pgvector) and full-text ranking
(tsvector), both scoped to one company's documents for chosen fiscal years.

Scoping first (a MATERIALIZED CTE) keeps vector search exact: a company's 5 filings
are ~2k rows, which Postgres ranks in milliseconds without an approximate index.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.types import Integer, String

from app.db.engine import session_scope

STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "did",
        "do",
        "does",
        "for",
        "from",
        "had",
        "has",
        "have",
        "how",
        "in",
        "is",
        "it",
        "its",
        "of",
        "on",
        "or",
        "s",
        "than",
        "that",
        "the",
        "their",
        "there",
        "these",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "which",
        "who",
        "why",
        "with",
        "year",
        "years",
        "fiscal",
        "company",
        "company's",
        "companies",
        "much",
        "many",
        "did",
        "vs",
        "versus",
        "compare",
        "compared",
    ]
)

_COLUMNS = """c.id, c.text, c.ticker, c.fiscal_year, c.item, c.section_name, c.chunk_type,
       c.table_name, c.document_id, d.accession, d.source_url, d.period_end, d.kind,
       COALESCE(co.name, d.title) AS company"""

_JOIN = "JOIN documents d ON d.id = c.document_id LEFT JOIN companies co ON co.ticker = c.ticker"

# Either one company's filings (optionally some fiscal years) or specific documents.
_SCOPE = """
WITH scoped AS MATERIALIZED (
    SELECT * FROM chunks
    WHERE (:by_docs OR ticker = :ticker)
      AND (:all_years OR fiscal_year = ANY(:years))
      AND (NOT :by_docs OR document_id = ANY(:doc_ids))
)"""


def fts_query(text_: str) -> str | None:
    """OR-query over content words: 'total net sales 2024' → 'total | net | sales | 2024'."""
    words = re.findall(r"[a-z0-9]+(?:[.'][a-z0-9]+)*", text_.lower())
    terms = []
    for w in words:
        w = re.sub(r"'s$", "", w).replace("'", "").replace(".", "")
        if w and w not in STOPWORDS and w not in terms and (len(w) > 1 or w.isdigit()):
            terms.append(w)
    return " | ".join(terms[:24]) or None


def _params(ticker: str, years: list[int] | None, doc_ids: list[int] | None) -> dict[str, Any]:
    return {
        "ticker": ticker,
        "all_years": not years,
        "years": years or [],
        "by_docs": doc_ids is not None,
        "doc_ids": doc_ids or [],
    }


def _bind(sql: str) -> Any:
    return text(sql).bindparams(
        bindparam("years", type_=ARRAY(Integer)),
        bindparam("doc_ids", type_=ARRAY(Integer)),
        bindparam("ticker", type_=String),
    )


def vector_search(
    embedding: list[float],
    ticker: str,
    years: list[int] | None,
    n: int,
    doc_ids: list[int] | None = None,
) -> list[dict[str, Any]]:
    sql = f"""{_SCOPE}
SELECT {_COLUMNS}, c.embedding <=> CAST(:vec AS vector) AS distance
FROM scoped c {_JOIN}
ORDER BY distance
LIMIT :n"""
    vec = "[" + ",".join(f"{x:.7f}" for x in embedding) + "]"
    with session_scope() as s:
        rows = s.execute(
            _bind(sql), {**_params(ticker, years, doc_ids), "vec": vec, "n": n}
        ).mappings()
        return [dict(r) for r in rows]


def keyword_search(
    query: str, ticker: str, years: list[int] | None, n: int, doc_ids: list[int] | None = None
) -> list[dict[str, Any]]:
    q = fts_query(query)
    if not q:
        return []
    sql = f"""{_SCOPE}
SELECT {_COLUMNS}, ts_rank_cd(c.tsv, query, 32) AS rank
FROM scoped c {_JOIN},
     to_tsquery('english', :q) query
WHERE c.tsv @@ query
ORDER BY rank DESC
LIMIT :n"""
    with session_scope() as s:
        rows = s.execute(_bind(sql), {**_params(ticker, years, doc_ids), "q": q, "n": n}).mappings()
        return [dict(r) for r in rows]


def get_chunk(chunk_id: str) -> dict[str, Any] | None:
    sql = f"""SELECT {_COLUMNS}, d.title AS document_title, d.filed_at, d.workspace_id
FROM chunks c {_JOIN}
WHERE c.id = :id"""
    with session_scope() as s:
        row = s.execute(text(sql), {"id": chunk_id}).mappings().first()
        return dict(row) if row else None


def chunk_context(chunk_id: str, before: int, after: int) -> dict[str, Any] | None:
    """A passage with its neighbours in the same document (for reading around a citation)."""
    row = get_chunk(chunk_id)
    if row is None:
        return None
    sql = f"""SELECT {_COLUMNS}, c.position
FROM chunks c {_JOIN}
WHERE c.document_id = :doc AND c.position BETWEEN :lo AND :hi
ORDER BY c.position"""
    with session_scope() as s:
        pos = s.execute(
            text("SELECT position FROM chunks WHERE id = :id"), {"id": chunk_id}
        ).scalar_one()
        rows = [
            dict(r)
            for r in s.execute(
                text(sql), {"doc": row["document_id"], "lo": pos - before, "hi": pos + after}
            ).mappings()
        ]
    return {
        "chunk": row,
        "before": [r for r in rows if r["position"] < pos],
        "after": [r for r in rows if r["position"] > pos],
    }


def corpus_stats() -> dict[str, int]:
    sql = """SELECT
  (SELECT count(*) FROM companies) AS companies,
  (SELECT count(*) FROM documents WHERE workspace_id IS NULL) AS filings,
  (SELECT count(*) FROM chunks WHERE ticker <> '') AS passages,
  (SELECT count(*) FROM financial_facts) AS facts"""
    with session_scope() as s:
        return dict(s.execute(text(sql)).mappings().one())
