"""
Phase F load / latency harness (F1, F2).

    uv run python ../docs/qa/phase-f/scripts/load_test.py single     --base http://localhost:8040
    uv run python ../docs/qa/phase-f/scripts/load_test.py concurrent --base http://localhost:8040
    uv run python ../docs/qa/phase-f/scripts/load_test.py static     --base http://localhost:8040

Each simulated user has its own cookie jar (kept in memory only, never written) and deletes its
identity (DELETE /api/v1/me) at the end. Results go to docs/qa/phase-f/f1-<mode>.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

import httpx

OUT = Path(__file__).resolve().parents[1]

SINGLE = [
    "What was Apple's total net sales in fiscal 2024?",
    "What was Microsoft's operating income in fiscal 2024?",
    "How much did NVIDIA spend on research and development in fiscal 2024?",
    "What was Tesla's net income in 2023?",
    "Compare Amazon and Alphabet total revenue in 2023.",
    "What was Netflix's operating margin in 2024?",
    "How did Meta's revenue grow from 2022 to 2023?",
    "What are the main risk factors Adobe describes in its latest 10-K?",
    "What was Alphabet's diluted EPS in 2024?",
    "What was Apple's gross margin percentage in fiscal 2023?",
]

# 10 users x 2 questions, users 0-4 ask a third (25). All distinct from SINGLE.
CONCURRENT = [
    ["What was Amazon's net income in 2024?", "What was Amazon's operating cash flow in 2023?",
     "How much did Amazon spend on technology and infrastructure in 2023?"],
    ["What was Microsoft's total revenue in fiscal 2023?", "What was Microsoft's net income in fiscal 2024?",
     "How did Microsoft's revenue grow from fiscal 2023 to fiscal 2024?"],
    ["What was NVIDIA's revenue in fiscal 2025?", "What was NVIDIA's net income in fiscal 2024?",
     "What was NVIDIA's gross margin in fiscal 2024?"],
    ["What was Tesla's total revenue in 2024?", "What was Tesla's research and development expense in 2023?",
     "What was Tesla's operating income in 2024?"],
    ["What was Meta's net income in 2024?", "What were Meta's total costs and expenses in 2023?",
     "How many employees did Meta report at the end of 2023?"],
    ["What was Netflix's revenue in 2023?", "What was Netflix's net income in 2023?"],
    ["What was Adobe's total revenue in fiscal 2024?", "What was Adobe's net income in fiscal 2023?"],
    ["What was Alphabet's operating income in 2023?", "What was Alphabet's net income in 2024?"],
    ["What was Apple's net income in fiscal 2023?", "What was Apple's research and development expense in fiscal 2024?"],
    ["Compare Microsoft and Apple net income in their latest fiscal year.",
     "Which had higher revenue in 2023, Meta or Netflix?"],
]  # fmt: skip


def pct(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    s = sorted(values)
    k = (len(s) - 1) * p
    lo, hi = int(k), min(int(k) + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


async def ask_user(base: str, uid: int, questions: list[str], t0: float) -> list[dict]:
    results = []
    async with httpx.AsyncClient(base_url=base, timeout=240) as c:
        r = await c.post("/api/v1/sessions", json={})
        r.raise_for_status()
        sid = r.json()["session_id"]
        for q in questions:
            started = time.perf_counter()
            rec: dict = {"user": uid, "question": q, "start_s": round(started - t0, 2)}
            try:
                r = await c.post(f"/api/v1/sessions/{sid}/query", json={"question": q})
                rec["status"] = r.status_code
                body = r.json()
                if r.status_code == 200:
                    u = body.get("usage") or {}
                    v = body.get("verification") or {}
                    rec.update(
                        server_latency_ms=u.get("latency_ms"),
                        cost_usd=u.get("cost_usd"),
                        input_tokens=u.get("input_tokens"),
                        output_tokens=u.get("output_tokens"),
                        llm_calls=u.get("llm_calls"),
                        route=body.get("route"),
                        answer_source=body.get("answer_source"),
                        cache_hit=body.get("cache_hit"),
                        verification=v.get("status"),
                        answer_head=(body.get("final_answer") or "")[:160],
                    )
                else:
                    rec["error"] = (body.get("error") or {}).get("code")
            except Exception as e:  # timeouts, disconnects
                rec["status"] = None
                rec["error"] = f"{type(e).__name__}: {e}"
            rec["wall_s"] = round(time.perf_counter() - started, 2)
            print(json.dumps({k: rec.get(k) for k in ("user", "status", "wall_s", "cost_usd", "verification", "error")}), flush=True)
            results.append(rec)
        d = await c.delete("/api/v1/me")
        results.append({"user": uid, "cleanup_delete_me": d.status_code, "deleted": d.json()})
    return results


def summarize(records: list[dict]) -> dict:
    asks = [r for r in records if "question" in r]
    ok = [r for r in asks if r.get("status") == 200]
    walls = [r["wall_s"] for r in ok]
    costs = [r["cost_usd"] for r in ok if r.get("cost_usd") is not None]
    return {
        "requests": len(asks),
        "ok": len(ok),
        "errors": len(asks) - len(ok),
        "wall_p50_s": round(pct(walls, 0.5), 2),
        "wall_p95_s": round(pct(walls, 0.95), 2),
        "wall_max_s": round(max(walls), 2) if walls else None,
        "wall_mean_s": round(statistics.mean(walls), 2) if walls else None,
        "cost_mean_usd": round(statistics.mean(costs), 5) if costs else None,
        "cost_p95_usd": round(pct(costs, 0.95), 5) if costs else None,
        "cost_max_usd": round(max(costs), 5) if costs else None,
        "cost_total_usd": round(sum(costs), 4),
        "verification": {s: sum(1 for r in ok if r.get("verification") == s)
                         for s in {r.get("verification") for r in ok}},
        "cache_hits": sum(1 for r in ok if r.get("cache_hit")),
    }  # fmt: skip


async def static(base: str, n: int = 200, conc: int = 20) -> dict:
    paths = ["/api/v1/companies", "/api/v1/companies/AAPL/facts", "/api/v1/stats", "/", "/health"]
    out = {}
    limits = httpx.Limits(max_connections=conc)
    async with httpx.AsyncClient(base_url=base, timeout=60, limits=limits) as c:
        for p in paths:
            sem = asyncio.Semaphore(conc)
            lat: list[float] = []
            statuses: dict[int | str, int] = {}

            async def one() -> None:
                async with sem:
                    t = time.perf_counter()
                    try:
                        r = await c.get(p)
                        code: int | str = r.status_code
                    except Exception as e:
                        code = type(e).__name__
                    lat.append(time.perf_counter() - t)
                    statuses[code] = statuses.get(code, 0) + 1

            t0 = time.perf_counter()
            await asyncio.gather(*(one() for _ in range(n)))
            dur = time.perf_counter() - t0
            out[p] = {
                "requests": n, "concurrency": conc, "statuses": statuses,
                "p50_ms": round(pct(lat, 0.5) * 1000, 1), "p95_ms": round(pct(lat, 0.95) * 1000, 1),
                "max_ms": round(max(lat) * 1000, 1), "rps": round(n / dur, 1),
            }  # fmt: skip
            print(p, json.dumps(out[p]), flush=True)
    return out


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["single", "concurrent", "static"])
    ap.add_argument("--base", default="http://localhost:8040")
    args = ap.parse_args()
    t0 = time.perf_counter()
    if args.mode == "static":
        result: dict = {"static": await static(args.base)}
    elif args.mode == "single":
        recs = await ask_user(args.base, 0, SINGLE, t0)
        result = {"summary": summarize(recs), "records": recs}
    else:
        groups = await asyncio.gather(*(ask_user(args.base, i, qs, t0) for i, qs in enumerate(CONCURRENT)))
        recs = [r for g in groups for r in g]
        result = {"summary": summarize(recs), "elapsed_s": round(time.perf_counter() - t0, 1), "records": recs}
    result["mode"] = args.mode
    result["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    (OUT / f"f1-{args.mode}.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result.get("summary") or result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
