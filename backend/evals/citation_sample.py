"""
QA Phase D4: draw a stratified sample of cited claims for a faithfulness review.

A "claim" is the text block a citation marker is attached to (the answer model's citations
are per block, rendered as "[n]" right after it). For each sampled claim this prints the
cited passage(s), the quote the model cited and the filing URL, so a reviewer can judge
supported / partly / not.

    cd backend
    PYTHONPATH=. uv run python evals/citation_sample.py evals/results/phase_d/d1_golden.json \
        --n 40 --seed 7

Writes evals/results/phase_d/citation_sample.json (verdicts are added by hand to
evals/phase_d_citation_verdicts.json, keyed by sample id).
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "results" / "phase_d"
MARK = re.compile(r"(?:\[\d+\])+")
FIG = re.compile(r"\$\s?\d|\d[\d,.]*\s?(?:%|percent|million|billion)")


def claims(answer: str) -> list[tuple[str, list[int]]]:
    out, pos = [], 0
    for m in MARK.finditer(answer):
        block = answer[pos : m.start()]
        pos = m.end()
        # the cited block is the text since the previous marker; keep its last sentence or row
        piece = re.split(r"(?<=[.!?])\s+|\n", block.strip())
        piece = [p for p in piece if p.strip()]
        if not piece:
            continue
        text = piece[-1].strip()
        if len(text) < 25 and len(piece) > 1:
            text = (piece[-2] + " " + text).strip()
        out.append((text, [int(x) for x in re.findall(r"\d+", m.group(0))]))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--n", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()

    pool = []
    for path in args.runs:
        for row in json.loads(path.read_text())["cases"]:
            for ti, turn in enumerate(row.get("turns_full") or [], start=1):
                resp = turn["response"]
                if resp.get("answer_source") != "generated":
                    continue
                cits = {c["n"]: c for c in resp.get("citations") or []}
                chunks = {c["chunk_id"]: c for c in turn.get("chunks") or []}
                for k, (text, ns) in enumerate(claims(resp["final_answer"])):
                    srcs = [cits[n] for n in ns if n in cits]
                    if not srcs:
                        continue
                    pool.append(
                        {
                            "id": f"{path.stem}:{row['id']}:t{ti}:c{k}",
                            "case": row["id"],
                            "type": row["type"],
                            "tickers": resp.get("tickers"),
                            "claim": text,
                            "has_figure": bool(FIG.search(text)),
                            "sources": [
                                {
                                    "n": s["n"],
                                    "chunk_id": s["chunk_id"],
                                    "chunk_type": s.get("chunk_type"),
                                    "ticker": s.get("ticker"),
                                    "fiscal_year": s.get("fiscal_year"),
                                    "section": s.get("table_name") or s.get("section_name"),
                                    "url": s.get("source_url"),
                                    "quotes": s.get("quotes"),
                                    "passage": (chunks.get(s["chunk_id"]) or {}).get("text", ""),
                                }
                                for s in srcs
                            ],
                        }
                    )
    rng = random.Random(args.seed)
    # stratify: round-robin over (ticker, type, figure?, source kind) buckets
    buckets: dict[tuple, list[dict]] = defaultdict(list)
    for c in pool:
        kind = "xbrl" if all(s["chunk_type"] == "xbrl" for s in c["sources"]) else "filing"
        key = ((c["tickers"] or ["-"])[0], c["type"], c["has_figure"], kind)
        buckets[key].append(c)
    for b in buckets.values():
        rng.shuffle(b)
    keys = sorted(buckets)
    rng.shuffle(keys)
    sample: list[dict] = []
    while len(sample) < args.n and any(buckets.values()):
        for k in keys:
            if buckets[k] and len(sample) < args.n:
                sample.append(buckets[k].pop())
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "citation_sample.json").write_text(json.dumps(sample, indent=2))
    print(f"pool {len(pool)} claims; sampled {len(sample)}")
    for s in sample:
        print(f"{s['id']}  fig={s['has_figure']}  src={[x['chunk_type'] for x in s['sources']]}")


if __name__ == "__main__":
    main()
