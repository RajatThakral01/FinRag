"""
QA Phase D runner: the golden-eval code path, with full capture.

`run_eval.py` scores a case but keeps only a summary of the answer. Phase D needs, for every
turn, the per-figure verification, the citations with their quotes, the compute records, the
draft answer before finalize (a withheld answer replaces it) and the text of every passage the
model saw. This script reuses `run_eval.run_case`, `summarise` and `scorecard` unchanged and
records the extra detail by wrapping `answer_question` and `run_query`.

    cd backend
    PYTHONPATH=. uv run python evals/phase_d_run.py --golden evals/golden.jsonl --out d1_golden \
        --concurrency 3 --write-latest
    PYTHONPATH=. uv run python evals/phase_d_run.py --golden evals/adversarial.jsonl --out d6
    PYTHONPATH=. uv run python evals/phase_d_run.py --ids metric-aapl-revenue --repeat 3 --out d7

Writes evals/results/phase_d/<out>.json (and, with --write-latest, eval_latest.json and
scorecard.md exactly as run_eval.py does). Costs real API calls.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import run_eval  # evals/ is on sys.path when run as a script

from app.core.config import settings
from app.core.llm import LLMConfigError, get_client
from app.core.logging import configure_logging
from app.pipeline import graph

OUT_DIR = run_eval.RESULTS / "phase_d"
CHUNK_KEYS = ("chunk_id", "company", "ticker", "fiscal_year", "section_name", "item_number",
              "chunk_type", "table_name", "source_url", "period_end", "accession", "text")  # fmt: skip

_local = threading.local()
_real_answer_question = run_eval.answer_question
_real_run_query = graph.run_query


def _capturing_run_query(*args: Any, **kwargs: Any) -> Any:
    state = _real_run_query(*args, **kwargs)
    _local.state = state
    return state


def _capturing_answer_question(question: str, history: list[dict], **kw: Any) -> dict:
    _local.state = None
    result = _real_answer_question(question, history, **kw)
    state = _local.state or {}
    _local.turns.append(
        {
            "raw_question": question,
            "response": {k: v for k, v in result.items() if k != "chunk_sources"},
            "draft_answer": state.get("answer", ""),
            "plan": state.get("plan", {}),
            "repair_attempts": state.get("repair_attempts", 0),
            "chunks": [{k: c.get(k) for k in CHUNK_KEYS} for c in state.get("chunks") or []],
        }
    )
    return result


run_eval.answer_question = _capturing_answer_question
graph.run_query = _capturing_run_query


def run_one(case: dict) -> dict:
    _local.turns = []
    row = run_eval.run_case(case)
    row["turns_full"] = _local.turns
    row["case"] = case
    return row


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--golden", type=Path, default=run_eval.GOLDEN)
    ap.add_argument("--ids", nargs="*")
    ap.add_argument("--repeat", type=int, default=1, help="run every case N times")
    ap.add_argument("--concurrency", type=int, default=3)
    ap.add_argument("--out", required=True, help="name of the output file (no extension)")
    ap.add_argument("--write-latest", action="store_true", help="also write eval_latest.json")
    args = ap.parse_args()

    configure_logging("WARNING", json_output=False)
    try:
        get_client()
    except LLMConfigError as e:
        print(f"✗ {e}", file=sys.stderr)
        return 2

    cases = [json.loads(x) for x in args.golden.read_text().splitlines() if x.strip()]
    if args.ids:
        cases = [c for c in cases if c["id"] in set(args.ids)]
    jobs = [(rep, c) for rep in range(args.repeat) for c in cases]
    print(
        f"Running {len(jobs)} jobs ({len(cases)} cases × {args.repeat}) with {settings.llm_model}"
    )

    rows: list[dict] = []

    def job(rc: tuple[int, dict]) -> dict:
        rep, case = rc
        row = run_one(case)
        row["run"] = rep + 1
        return row

    # runs of the same case never overlap: repeat r starts after all of repeat r-1
    for rep in range(args.repeat):
        batch = [j for j in jobs if j[0] == rep]
        with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
            for row in pool.map(job, batch):
                mark = "✓" if row["passed"] else "✗"
                cost = row.get("usage", {}).get("cost_usd", 0)
                print(
                    f"  {mark} r{row['run']} {row['id']:<40} {row['latency_ms'] / 1000:5.1f}s "
                    f"${cost:.4f} {row.get('verification_status')} {row.get('failure', '')}",
                    flush=True,
                )
                rows.append(row)

    meta = {
        "timestamp": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "model": settings.llm_model,
        "rerank": settings.rerank_enabled,
        "golden": str(args.golden),
        "repeat": args.repeat,
        "filters": {"ids": args.ids, "types": None, "limit": None},
    }
    summary = run_eval.summarise(rows)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / f"{args.out}.json").write_text(
        json.dumps({"meta": meta, "summary": summary, "cases": rows}, indent=2, default=str)
    )
    card = run_eval.scorecard(summary, rows, meta)
    if args.write_latest:
        slim = [
            {k: v for k, v in r.items() if k not in ("turns_full", "case", "run")} for r in rows
        ]
        payload = json.dumps({"meta": meta, "summary": summary, "cases": slim}, indent=2)
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        (run_eval.RESULTS / f"eval_{stamp}.json").write_text(payload)
        (run_eval.RESULTS / "eval_latest.json").write_text(payload)
        (run_eval.RESULTS / "scorecard.md").write_text(card)
    print("\n" + card)
    problems = run_eval.check_thresholds(
        summary, json.loads((run_eval.HERE / "thresholds.json").read_text())
    )
    for p in problems:
        print(f"✗ threshold: {p}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
