"""Operational metrics for the admin dashboard, computed from stored turns and jobs."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Float, Integer, cast, func, select

from app.db.engine import session_scope
from app.db.models import ChatSession, Document, Job, Turn, User


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = [r["latency_ms"] for r in rows if r["latency_ms"] is not None and not r["replayed"]]
    sources = Counter(r["answer_source"] or "error" for r in rows)
    verification = Counter(r["verification"] for r in rows if r["verification"])
    answered = sum(1 for r in rows if r["answer_source"] == "generated")
    verified = verification.get("verified", 0)
    return {
        "questions": len(rows),
        "errors": sum(1 for r in rows if r["error"]),
        "cost_usd": round(sum(r["cost_usd"] or 0.0 for r in rows), 4),
        "cache_hit_rate": round(sum(1 for r in rows if r["cache_hit"]) / len(rows), 3)
        if rows
        else None,
        "verified_rate": round(verified / answered, 3) if answered else None,
        "latency_p50_ms": _round(percentile(latencies, 0.5)),
        "latency_p95_ms": _round(percentile(latencies, 0.95)),
        "answer_sources": dict(sources),
        "verification": dict(verification),
        "replayed": sum(1 for r in rows if r["replayed"]),
    }


def _round(v: float | None) -> int | None:
    return None if v is None else round(v)


def collect(days: int = 14) -> dict[str, Any]:
    days = max(1, min(days, 90))
    today = datetime.now(UTC).date()
    start_day = today - timedelta(days=days - 1)
    start = datetime.combine(start_day, datetime.min.time(), tzinfo=UTC)
    d = Turn.details
    with session_scope() as s:
        raw = s.execute(
            select(
                func.date(func.timezone("UTC", Turn.created_at)),
                d["answer_source"].astext,
                d["verification"]["status"].astext,
                d["cache_hit"].astext,
                d["replayed"].astext,
                cast(d["usage"]["latency_ms"].astext, Integer),
                cast(d["usage"]["cost_usd"].astext, Float),
                Turn.error_message,
            ).where(Turn.created_at >= start)
        ).all()
        jobs = s.execute(
            select(Job.status, func.count()).where(Job.created_at >= start).group_by(Job.status)
        ).all()
        failed = s.scalars(
            select(Job).where(Job.status == "failed").order_by(Job.finished_at.desc()).limit(20)
        ).all()
        failed_jobs = [
            {"id": j.id, "kind": j.kind, "message": j.message, "attempts": j.attempts,
             "finished_at": j.finished_at.isoformat() if j.finished_at else None}
            for j in failed
        ]  # fmt: skip
        accounts = s.scalar(select(func.count()).where(User.kind == "account")) or 0
        visitors = (
            s.scalar(
                select(func.count(func.distinct(ChatSession.user_id)))
                .join(Turn, Turn.session_id == ChatSession.session_id)
                .where(Turn.created_at >= start)
            )
            or 0
        )
        documents = s.scalar(select(func.count()).select_from(Document)) or 0

    rows = [
        {
            "day": day if isinstance(day, date) else date.fromisoformat(str(day)),
            "answer_source": source,
            "verification": status,
            "cache_hit": cache_hit == "true",
            "replayed": replayed == "true",
            "latency_ms": latency,
            "cost_usd": cost,
            "error": bool(error),
        }
        for day, source, status, cache_hit, replayed, latency, cost, error in raw
    ]
    by_day: dict[date, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_day[r["day"]].append(r)
    series = [
        {"day": (start_day + timedelta(days=i)).isoformat(),
         **_summary(by_day.get(start_day + timedelta(days=i), []))}
        for i in range(days)
    ]  # fmt: skip
    return {
        "days": days,
        "totals": {
            **_summary(rows),
            "active_visitors": visitors,
            "accounts": accounts,
            "documents": documents,
        },
        "series": series,
        "jobs": {status: n for status, n in jobs},
        "failed_jobs": failed_jobs,
    }
