"""Ticker / company name → SEC registrant (CIK) via EDGAR's company_tickers.json."""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.edgar.client import get_client

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"


@dataclass(frozen=True)
class Registrant:
    cik: int
    ticker: str
    name: str


def _all() -> list[Registrant]:
    data = get_client().get_json(TICKERS_URL, max_age_hours=24)
    return [Registrant(int(v["cik_str"]), v["ticker"].upper(), v["title"]) for v in data.values()]


def _norm(s: str) -> str:
    s = re.sub(r"[^a-z0-9 ]", " ", s.lower())
    s = re.sub(
        r"\b(inc|corp|corporation|co|company|ltd|plc|holdings|group|the|class [a-c])\b", " ", s
    )
    return " ".join(s.split())


def find(ticker: str) -> Registrant | None:
    t = ticker.strip().upper().replace(".", "-")
    return next((r for r in _all() if r.ticker == t), None)


def search(query: str, limit: int = 10) -> list[Registrant]:
    """Exact ticker, then exact name, then whole-word / prefix matches.

    company_tickers.json is ordered roughly by market cap, so file order breaks ties
    (searching "intel" ranks Intel above Intellicheck).
    """
    q = query.strip()
    if not q:
        return []
    qt, qn = q.upper(), _norm(q)
    scored: list[tuple[int, int, Registrant]] = []
    for i, r in enumerate(_all()):
        name = _norm(r.name)
        if r.ticker == qt:
            score = 0
        elif qn and name == qn:
            score = 1
        elif qn and name.startswith(qn + " "):
            score = 2
        elif len(qt) >= 2 and r.ticker.startswith(qt):
            score = 3
        elif qn and name.startswith(qn):
            score = 4
        elif qn and f" {qn}" in f" {name}":
            score = 5
        else:
            continue
        scored.append((score, i, r))
    scored.sort(key=lambda x: (x[0], x[1]))
    seen: set[int] = set()
    out: list[Registrant] = []
    for _, _, r in scored:  # one entry per company (skip extra share classes)
        if r.cik not in seen:
            seen.add(r.cik)
            out.append(r)
        if len(out) == limit:
            break
    return out
