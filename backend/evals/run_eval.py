"""
Full-pipeline evaluation against evals/golden.jsonl.

Runs every case through the same code path as the API (resolver → graph),
scores it deterministically and writes:
  evals/results/eval_<timestamp>.json   per-case detail
  evals/results/eval_latest.json        same, stable path
  evals/results/scorecard.md            human-readable summary

Scoring
  metric / calc / compare / followup  every expected figure appears in the answer
                                      (unit-normalised; amounts within rounding,
                                      percents within `tol`), alternatives accepted
  compare (winner)                    first sentence names `winner` before `others`
  narrative / direct                  at least `min_keywords` keywords present
  refusal                             the pipeline refused (no invented answer)
  any non-refusal case                must NOT be refused

Costs real API calls (Haiku 5.5). Run from backend/:
  PYTHONPATH=. uv run python evals/run_eval.py                # all 63 cases
  PYTHONPATH=. uv run python evals/run_eval.py --types metric --limit 5
  PYTHONPATH=. uv run python evals/run_eval.py --ids calc-aapl-rev-growth
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.llm import LLMConfigError, get_client
from app.core.logging import configure_logging
from app.pipeline.graph import answer_question
from app.pipeline.verify import extract_figures

HERE = Path(__file__).parent
GOLDEN = HERE / "golden.jsonl"
RESULTS = HERE / "results"

REFUSED = {"refusal", "no_evidence", "withheld"}


# ── scoring ─────────────────────────────────────────────────────────────────


def _figure_matches(expected: dict, answer: str) -> bool:
    figures = extract_figures(answer)
    if expected["unit"] == "pct":
        # Accept the precision the answer states ("126%" for 125.85, not "125%"), never looser
        # than the case's own tolerance. The epsilon absorbs float error (0.1500000000000057).
        # A difference of percentages may be written in percentage points (QA-D-06).
        tol = expected.get("tol", 0.1)
        return any(
            f.kind in ("percent", "pp")
            and abs(f.value - abs(expected["value"])) <= max(tol, f.tolerance) + 1e-9
            for f in figures
        )
    target = abs(expected["value"])
    amounts = [f for f in figures if f.kind == "amount"]
    # The answer's own precision sets the tolerance ("$391.0 billion" ≈ $391,035M). No looser
    # floor: it passed "$32,974 million" for $32,972M (QA-D-07).
    hit = any(abs(f.value - target) <= f.tolerance + 1e-6 for f in amounts)
    # A near miss stated at full precision elsewhere in the answer contradicts it.
    near_miss = any(f.tolerance + 1e-6 < abs(f.value - target) <= target * 1e-3 for f in amounts)
    return hit and not near_miss


def score_figures(case: dict, answer: str) -> tuple[bool, list[dict]]:
    alternatives = list(case.get("alternatives") or [])
    detail = []
    for exp in case.get("expected") or []:
        hit = _figure_matches(exp, answer)
        via = "expected" if hit else None
        if not hit:
            for alt in alternatives:
                if _figure_matches(alt, answer):
                    hit, via = True, "alternative"
                    alternatives.remove(alt)
                    break
        detail.append({**exp, "found": hit, "via": via})
    return all(d["found"] for d in detail), detail


def score_keywords(case: dict, answer: str) -> tuple[bool, list[str]]:
    low = answer.lower()
    found = [k for k in case.get("keywords") or [] if k.lower() in low]
    return len(found) >= case.get("min_keywords", len(case.get("keywords") or [])), found


def score_winner(case: dict, answer: str) -> bool:
    """The first sentence names the winner, and names it before any other company it mentions."""
    first = re.split(r"(?<=[.!?])\s", answer.strip(), maxsplit=1)[0].lower()
    winner = case["winner"].lower()
    if winner not in first:
        return False
    others = [o.lower() for o in case.get("others", []) if o.lower() in first]
    return all(first.index(winner) < first.index(o) for o in others)


def score(case: dict, result: dict) -> dict:
    answer = result.get("final_answer") or ""
    refused = result.get("answer_source") in REFUSED
    out: dict[str, Any] = {"refused": refused}

    if case.get("must_refuse"):
        out["passed"] = refused
        return out
    if refused:
        out["passed"] = False
        out["failure"] = f"refused ({result.get('answer_source')})"
        return out

    passed = True
    if case.get("expected"):
        ok, detail = score_figures(case, answer)
        out["figures"] = detail
        passed &= ok
        if not ok:
            out["failure"] = "missing figure(s)"
    if case.get("winner"):
        ok = score_winner(case, answer)
        out["winner_ok"] = ok
        passed &= ok
        if not ok:
            out.setdefault("failure", "wrong or unclear winner")
    if case.get("keywords"):
        ok, found = score_keywords(case, answer)
        out["keywords_found"] = found
        passed &= ok
        if not ok:
            out.setdefault("failure", "missing keyword(s)")
    out["passed"] = passed
    return out


# ── running ─────────────────────────────────────────────────────────────────


def _history_entry(n: int, result: dict) -> dict:
    return {
        "turn_number": n,
        "raw_question": result["raw_question"],
        "resolved_question": result["resolved_question"],
        "final_answer": result["final_answer"],
        "companies": result["tickers"],
        "route": result["route"],
    }


def run_case(case: dict) -> dict:
    started = time.perf_counter()
    try:
        history: list[dict] = []
        turns = case.get("turns") or [case["question"]]
        usage_total = {"llm_calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}
        result: dict = {}
        for i, q in enumerate(turns, start=1):
            result = answer_question(q, history)
            for k in usage_total:
                usage_total[k] += result["usage"].get(k, 0)
            history.append(_history_entry(i, result))
        scored = score(case, result)
    except LLMConfigError:
        raise
    except Exception as e:  # keep going; record the crash as a failure
        return {
            "id": case["id"],
            "type": case["type"],
            "question": case["question"],
            "passed": False,
            "failure": f"error: {type(e).__name__}: {e}",
            "latency_ms": round((time.perf_counter() - started) * 1000),
        }

    verification = result.get("verification") or {}
    return {
        "id": case["id"],
        "type": case["type"],
        "question": case["question"],
        "resolved_question": result["resolved_question"],
        "answer": result["final_answer"],
        "answer_source": result["answer_source"],
        "route": result["route"],
        "tickers": result["tickers"],
        "verification_status": verification.get("status"),
        "unverified_figures": [
            f["text"] for f in verification.get("figures", []) if f["status"] == "unverified"
        ],
        "citations": len(result.get("citations") or []),
        "computations": len(result.get("computations") or []),
        "cache_hit": result["cache_hit"],
        "warning": result.get("error_message"),
        "usage": usage_total,
        "latency_ms": round((time.perf_counter() - started) * 1000),
        **scored,
    }


# ── reporting ───────────────────────────────────────────────────────────────


def _pct(n: int, d: int) -> str:
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else "–"


def summarise(rows: list[dict]) -> dict:
    by_type: dict[str, dict] = {}
    for r in rows:
        t = by_type.setdefault(r["type"], {"passed": 0, "total": 0})
        t["total"] += 1
        t["passed"] += bool(r["passed"])

    grounded = [
        r for r in rows if r.get("route") in ("retrieve", "calculate") and not r.get("refused")
    ]
    latencies = sorted(r["latency_ms"] for r in rows)
    costs = [r.get("usage", {}).get("cost_usd", 0.0) for r in rows]
    p95_idx = max(0, round(0.95 * len(latencies)) - 1)
    return {
        "passed": sum(bool(r["passed"]) for r in rows),
        "total": len(rows),
        "by_type": by_type,
        "grounded_answers": len(grounded),
        "fully_verified": sum(r.get("verification_status") in ("verified", "no_figures") for r in grounded),
        "with_citations": sum(r.get("citations", 0) > 0 for r in grounded),
        "false_refusals": sum(bool(r.get("refused")) and r["type"] != "refusal" for r in rows),
        "errors": sum(str(r.get("failure", "")).startswith("error") for r in rows),
        "latency_p50_ms": statistics.median(latencies) if latencies else 0,
        "latency_p95_ms": latencies[p95_idx] if latencies else 0,
        "cost_total_usd": round(sum(costs), 4),
        "cost_per_query_usd": round(sum(costs) / len(costs), 5) if costs else 0,
        "llm_calls": sum(r.get("usage", {}).get("llm_calls", 0) for r in rows),
    }  # fmt: skip


def scorecard(summary: dict, rows: list[dict], meta: dict) -> str:
    s = summary
    lines = [
        "# FinRAG evaluation scorecard",
        "",
        f"_{meta['timestamp']} · model `{meta['model']}` · {s['total']} cases · "
        f"rerank {'on' if meta['rerank'] else 'off'}_",
        "",
        "| Metric | Result |",
        "|---|---|",
        f"| **Overall accuracy** | **{_pct(s['passed'], s['total'])}** |",
    ]
    for t, v in sorted(s["by_type"].items()):
        lines.append(f"| {t} | {_pct(v['passed'], v['total'])} |")
    lines += [
        f"| Grounded answers fully verified | {_pct(s['fully_verified'], s['grounded_answers'])} |",
        f"| Grounded answers with citations | {_pct(s['with_citations'], s['grounded_answers'])} |",
        f"| False refusals | {s['false_refusals']} |",
        f"| Errors | {s['errors']} |",
        f"| Latency p50 / p95 | {s['latency_p50_ms'] / 1000:.1f}s / {s['latency_p95_ms'] / 1000:.1f}s |",
        f"| Cost per query | ${s['cost_per_query_usd']:.4f} (total ${s['cost_total_usd']:.3f}, {s['llm_calls']} LLM calls) |",
        "",
    ]
    failures = [r for r in rows if not r["passed"]]
    if failures:
        lines += ["## Failures", "", "| Case | Reason | Answer (start) |", "|---|---|---|"]
        for r in failures:
            ans = (r.get("answer") or "").replace("\n", " ").replace("|", "\\|")[:140]
            lines.append(f"| `{r['id']}` | {r.get('failure', '')} | {ans} |")
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--ids", nargs="*", help="only these case ids")
    ap.add_argument("--types", nargs="*", help="only these case types")
    ap.add_argument("--limit", type=int, help="at most N cases")
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument(
        "--tickers", nargs="*", help="only cases whose companies are all among these (CI subset)"
    )
    ap.add_argument(
        "--thresholds", type=Path, help="JSON file of limits; exit 1 if the run falls below them"
    )
    args = ap.parse_args()

    configure_logging("WARNING", json_output=False)
    try:
        get_client()
    except LLMConfigError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2

    cases = [json.loads(line) for line in GOLDEN.read_text().splitlines() if line.strip()]
    if args.ids:
        cases = [c for c in cases if c["id"] in set(args.ids)]
    if args.types:
        cases = [c for c in cases if c["type"] in set(args.types)]
    if args.tickers:
        allowed = {t.upper() for t in args.tickers}
        cases = [c for c in cases if set(c.get("tickers") or []) <= allowed]
    if args.limit:
        cases = cases[: args.limit]
    print(f"Running {len(cases)} cases with {settings.llm_model} (concurrency {args.concurrency})…")

    rows: list[dict] = []
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        for row in pool.map(run_case, cases):
            mark = "✓" if row["passed"] else "✗"
            print(
                f"  {mark} {row['id']:<38} {row['latency_ms'] / 1000:5.1f}s  {row.get('failure', '')}"
            )
            rows.append(row)

    meta = {
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "model": settings.llm_model,
        "rerank": settings.rerank_enabled,
        "filters": {"ids": args.ids, "types": args.types, "limit": args.limit},
    }
    summary = summarise(rows)
    RESULTS.mkdir(exist_ok=True)
    payload = json.dumps({"meta": meta, "summary": summary, "cases": rows}, indent=2)
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    (RESULTS / f"eval_{stamp}.json").write_text(payload)
    (RESULTS / "eval_latest.json").write_text(payload)
    card = scorecard(summary, rows, meta)
    (RESULTS / "scorecard.md").write_text(card)
    print("\n" + card)
    if args.thresholds:
        problems = check_thresholds(summary, json.loads(args.thresholds.read_text()))
        for p in problems:
            print(f"✗ threshold: {p}", file=sys.stderr)
        if problems:
            return 1
        print("✓ all thresholds met")
    return 0


def check_thresholds(summary: dict, limits: dict) -> list[str]:
    """Compare a run's summary with the limits in evals/thresholds.json."""
    s = summary
    ratios = {
        "min_accuracy": (s["passed"], s["total"]),
        "min_fully_verified": (s["fully_verified"], s["grounded_answers"]),
        "min_with_citations": (s["with_citations"], s["grounded_answers"]),
    }
    problems = []
    for key, (n, d) in ratios.items():
        if key in limits and d and n / d < limits[key]:
            problems.append(f"{key}: {n / d:.2f} < {limits[key]}")
    maxima = {
        "max_errors": s["errors"],
        "max_false_refusals": s["false_refusals"],
        "max_cost_per_query_usd": s["cost_per_query_usd"],
        "max_latency_p95_ms": s["latency_p95_ms"],
    }
    for key, value in maxima.items():
        if key in limits and value > limits[key]:
            problems.append(f"{key}: {value} > {limits[key]}")
    return problems


if __name__ == "__main__":
    sys.exit(main())
