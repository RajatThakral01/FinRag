"""
Demo fallback when the daily budget is spent: replay an earlier verified answer to the same
question instead of refusing, at no model cost.

Only safe replays are used:
- the earlier question was standalone (not a rewritten follow-up), so it means the same thing
  out of context;
- the answer was generated and its figures verified (or it had none);
- every source is a public SEC filing or XBRL fact — never someone's uploaded document.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select

from app.db.engine import session_scope
from app.db.models import Turn

_SAFE_VERIFICATION = {"verified", "no_figures", "not_applicable"}


def normalize(question: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", question.lower()).strip()


def _sql_normalized(column: Any) -> Any:
    return func.trim(func.regexp_replace(func.lower(column), "[^a-z0-9]+", " ", "g"))


def _safe(turn: Turn) -> bool:
    d = turn.details or {}
    if d.get("answer_source") != "generated" or turn.error_message:
        return False
    if (d.get("verification") or {}).get("status") not in _SAFE_VERIFICATION:
        return False
    if normalize(turn.raw_question) != normalize(turn.resolved_question):
        return False
    return all(s.get("ticker") for s in d.get("chunk_sources") or [])


def find(question: str) -> Turn | None:
    key = normalize(question)
    if not key:
        return None
    with session_scope() as s:
        candidates = s.scalars(
            select(Turn)
            .where(
                _sql_normalized(Turn.resolved_question) == key,
                Turn.details["answer_source"].astext == "generated",
            )
            .order_by(Turn.created_at.desc())
            .limit(10)
        ).all()
        return next((t for t in candidates if _safe(t)), None)


def as_response(turn: Turn, question: str) -> dict[str, Any]:
    """A QueryResponse for `question` built from the earlier turn (zero usage)."""
    d = turn.details or {}
    return {
        "raw_question": question,
        "resolved_question": question,  # same question; avoid an "interpreted as" note
        "question_was_resolved": False,
        "final_answer": turn.final_answer,
        "answer_source": "generated",
        "error_message": None,
        "cache_hit": True,
        "replayed": True,
        "route": turn.route,
        "tickers": list(turn.companies or []),
        "confidence": d.get("confidence") or "medium",
        "citations": d.get("citations") or [],
        "computations": d.get("computations") or [],
        "verification": d.get("verification") or {},
        "chunk_sources": d.get("chunk_sources") or [],
        "chart": d.get("chart"),
        "suggested_tickers": [],
        "usage": {"llm_calls": 0, "cost_usd": 0.0, "by_node": []},
    }
