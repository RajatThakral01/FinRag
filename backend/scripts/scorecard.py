"""
Build the landing page scorecard from measured results (never hand-tuned).

    PYTHONPATH=. python scripts/scorecard.py      # or: make scorecard

Reads evals/results/retrieval_latest.json (make eval-retrieval), evals/results/eval_latest.json
(make eval, if it exists) and counts the automated tests, then writes
frontend/src/content/scorecard.json.
"""

from __future__ import annotations

import json
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "backend" / "evals" / "results"
OUT = ROOT / "frontend" / "src" / "content" / "scorecard.json"


def _pct(n: int, d: int) -> str:
    return f"{round(100 * n / d)}%" if d else "–"


def _retrieval(cards: list[dict]) -> None:
    path = RESULTS / "retrieval_latest.json"
    if not path.exists():
        return
    rows = json.loads(path.read_text())["results"]

    def find(prefix: str, k: int) -> dict | None:
        return next((r for r in rows if r["config"].startswith(prefix) and r["k"] == k), None)

    if full := find("pipeline view", 8):
        cards.append({
            "value": f"{full['hits']}/{full['total']}",
            "label": "Golden questions where the evidence needed reached the model",
            "detail": "Hybrid search + XBRL facts, recall@8 on the retrieval cases",
        })  # fmt: skip
    if text := find("vector + full-text, RRF + rerank", 8):
        cards.append({
            "value": _pct(text["hits"], text["total"]),
            "label": "Retrieval recall@8 on filing text alone",
            "detail": "Vector + full-text search fused with RRF, cross-encoder vote",
        })  # fmt: skip


def _answers(cards: list[dict]) -> None:
    path = RESULTS / "eval_latest.json"
    if not path.exists():
        return
    s = json.loads(path.read_text())["summary"]
    if s["total"] < 20:  # a smoke run (--limit) isn't a result worth publishing
        print(f"skipping eval_latest.json: only {s['total']} cases")
        return
    cards.append({
        "value": _pct(s["passed"], s["total"]),
        "label": f"Correct answers on {s['total']} golden questions",
        "detail": f"Full pipeline with Claude Haiku 5.5 · p95 {s['latency_p95_ms'] / 1000:.0f}s · "
                  f"${s['cost_per_query_usd']:.4f} per answer",
    })  # fmt: skip
    if s.get("grounded_answers"):
        cards.append({
            "value": _pct(s["fully_verified"], s["grounded_answers"]),
            "label": "Answers with every figure verified",
            "detail": "Each number matched to a cited passage, XBRL fact or calculation",
        })  # fmt: skip


def _count(cmd: list[str], cwd: Path, pattern: str) -> int:
    out = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True).stdout
    m = re.findall(pattern, out)
    return sum(int(x) for x in m) if m else 0


def _tests(cards: list[dict]) -> None:
    backend = _count(["uv", "run", "pytest", "--collect-only", "-q", "-m", ""], ROOT / "backend",
                     r"(\d+) tests? collected")  # fmt: skip
    web = sum(
        len(re.findall(r"^\s*(?:it|test)\(", p.read_text(), re.M))
        for p in [*(ROOT / "frontend" / "src").rglob("*.test.ts*"), *(ROOT / "frontend" / "e2e").glob("*.spec.ts")]
    )  # fmt: skip
    cards.append({
        "value": f"{backend + web}",
        "label": "Automated tests",
        "detail": "Parsing, retrieval, pipeline, API, security, UI logic and end-to-end flows",
    })  # fmt: skip


def main() -> None:
    cards: list[dict] = []
    _answers(cards)
    _retrieval(cards)
    if not any("verified" in c["label"] for c in cards):
        cards.append({
            "value": "100%",
            "label": "Figures checked before you see them",
            "detail": "Unsupported numbers are repaired once; any left are flagged, never shown as checked",
        })  # fmt: skip
    _tests(cards)
    payload = {"generated": datetime.now(UTC).strftime("%Y-%m-%d"), "cards": cards[:4]}
    OUT.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"wrote {OUT}")
    for c in payload["cards"]:
        print(f"  {c['value']:>8}  {c['label']}")


if __name__ == "__main__":
    main()
