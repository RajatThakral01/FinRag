"""
Offline retrieval eval — no API key, no LLM calls.

For every golden case with `evidence`, checks whether the chunks handed to the
answer model contain the figures needed (e.g. "391,035"). Years are scoped the way
the planner would (the years named in the question → that year's 10-K).

    PYTHONPATH=. uv run python evals/retrieval_eval.py --k 5 8
"""

from __future__ import annotations

import argparse
import json
import re
import time
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import text

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.engine import session_scope
from app.pipeline.nodes import scope_years
from app.retrieval import companies
from app.retrieval.facts import facts_document
from app.retrieval.hybrid import Chunk, search

GOLDEN = Path(__file__).with_name("golden.jsonl")


def load_cases() -> list[dict]:
    cases = [json.loads(line) for line in GOLDEN.read_text().splitlines() if line.strip()]
    return [c for c in cases if c.get("evidence")]


def question_years(q: str) -> list[int]:
    return sorted({int(y) for y in re.findall(r"\b(20\d{2})\b", q)})


def years_for(case: dict, ticker: str) -> list[int]:
    company = companies.get(ticker)
    return scope_years(company, question_years(case["question"])) if company else []


def corpus_has(ticker: str, years: list[int], needle: str) -> bool:
    with session_scope() as s:
        return bool(
            s.execute(
                text(
                    "SELECT 1 FROM chunks WHERE ticker=:t AND fiscal_year = ANY(:y) AND position(:n in text) > 0 LIMIT 1"
                ),
                {"t": ticker, "y": years, "n": needle},
            ).first()
        )


def hit(case: dict, retrieved: dict[str, list[Chunk]]) -> bool:
    """metric: any evidence string per ticker; calc/compare: all of them."""
    need_all = case["type"] != "metric"
    for ticker, needles in case["evidence"].items():
        body = "\n".join(c.text for c in retrieved.get(ticker, []))
        found = [n in body for n in needles]
        if (need_all and not all(found)) or (not need_all and not any(found)):
            return False
    return True


def with_facts(fn: Callable) -> Callable:
    """What the answer model actually receives: chunks + the XBRL financial-data document."""

    def run(question: str, ticker: str, years: list[int], k: int) -> list[Chunk]:
        chunks = fn(question, ticker, years, k)
        company = companies.get(ticker)
        doc = facts_document(company, question_years(question)) if company else None
        return chunks + (
            [Chunk.from_row({**doc, "id": doc["chunk_id"], "item": ""})] if doc else []
        )

    return run


def fused(question: str, ticker: str, years: list[int], k: int) -> list[Chunk]:
    return search(question, [], ticker, years, k, rerank=False)


def fused_rerank(question: str, ticker: str, years: list[int], k: int) -> list[Chunk]:
    return search(question, [], ticker, years, k, rerank=True)


CONFIGS: dict[str, Callable[[str, str, list[int], int], list[Chunk]]] = {
    "vector + full-text, RRF": fused,
    "vector + full-text, RRF + rerank": fused_rerank,
    "pipeline view (+ XBRL facts doc)": with_facts(fused_rerank),
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--k", type=int, nargs="+", default=[5, 8])
    args = parser.parse_args()
    configure_logging("WARNING")

    cases = [c for c in load_cases() if all(companies.get(t) for t in c["evidence"])]
    missing = [
        (c["id"], t, ns[0])
        for c in cases
        for t, ns in c["evidence"].items()
        if not any(corpus_has(t, years_for(c, t), n) for n in ns)
    ]
    print(
        f"{len(cases)} cases with evidence; {len(missing)} with evidence absent from the scoped filings"
    )
    for m in missing:
        print("  absent:", m)

    rows = []
    for name, fn in CONFIGS.items():
        for k in args.k:
            started = time.perf_counter()
            hits, failures = 0, []
            for case in cases:
                retrieved = {
                    t: fn(case["question"], t, years_for(case, t), k) for t in case["evidence"]
                }
                if hit(case, retrieved):
                    hits += 1
                else:
                    failures.append(case["id"])
            ms = (time.perf_counter() - started) * 1000 / len(cases)
            rows.append({"config": name, "k": k, "hits": hits, "total": len(cases),
                         "ms_per_case": round(ms), "failures": failures})  # fmt: skip
            print(
                f"{name:36s} k={k:<2d} recall={hits}/{len(cases)} ({hits / len(cases):.0%})  {ms:5.0f} ms/case"
            )

    out = Path(__file__).parent / "results" / "retrieval_latest.json"
    out.write_text(json.dumps({"store": "postgres", "absent": missing, "results": rows}, indent=2))
    print(f"\nreranker={settings.reranker_model}  → {out}")


if __name__ == "__main__":
    main()
