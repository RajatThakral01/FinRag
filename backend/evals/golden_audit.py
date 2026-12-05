"""
Phase A1/A3/A4 audit of the golden set against the SEC XBRL API.

Independent of FinRAG: this script imports nothing from ``app`` and never reads
FinRAG's database or its ``data/edgar`` cache. It downloads each company's
facts straight from data.sec.gov with httpx, caches the raw JSON under
``evals/results/sec_cache/`` (git-ignored) and compares every expected figure
in ``evals/golden.jsonl``.

    cd backend && uv run python evals/golden_audit.py            # uses cache
    cd backend && uv run python evals/golden_audit.py --refresh  # re-download

Outputs ``evals/results/golden_audit.json`` and ``evals/results/golden_audit.md``.

The SEC requires a User-Agent; it is read from SEC_USER_AGENT in the repo-root
``.env`` and is never printed or written anywhere.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
GOLDEN = HERE / "golden.jsonl"
RESULTS = HERE / "results"
CACHE = RESULTS / "sec_cache"

TICKERS = ["AAPL", "ADBE", "AMZN", "GOOGL", "META", "MSFT", "NFLX", "NVDA", "TSLA"]
# Unit the golden evidence strings are written in.
EVIDENCE_SCALE = {t: 1_000_000 for t in TICKERS} | {"NFLX": 1_000}

# Candidate us-gaap concepts per metric, most specific first.
CONCEPTS = {
    "revenue": [
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ],
    "net_income": ["NetIncomeLoss"],
    "profit_loss": ["ProfitLoss"],  # incl. noncontrolling interests
    "rd": [
        "ResearchAndDevelopmentExpense",
        "TechnologyAndInfrastructureExpense",
        "TechnologyAndContentExpense",
        "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
        "ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost",  # Adobe
    ],
    "operating_income": ["OperatingIncomeLoss"],
}
# Company-specific extension elements. companyfacts carries only standard taxonomies,
# so these are read from the XBRL instance document in the filing itself.
EXTENSIONS = {
    ("AMZN", "rd"): "TechnologyAndInfrastructureExpense",  # amzn: extension
}

# Known fiscal-year-end conventions (A3): (month(s) the FY ends in, year offset vs label).
FY_CONVENTION = {
    "AAPL": ({9, 10}, 0),  # last Saturday of September
    "MSFT": ({6}, 0),  # 30 June
    "NVDA": ({1, 2}, 0),  # last Sunday of January of the *labelled* year
    "ADBE": ({11, 12}, 0),  # Friday closest to 30 November
    "AMZN": ({12}, 0),
    "GOOGL": ({12}, 0),
    "META": ({12}, 0),
    "NFLX": ({12}, 0),
    "TSLA": ({12}, 0),
}

# ── how each numeric golden case maps onto SEC facts ───────────────────────
# ref = (ticker, fiscal year | "latest" | "auto", metric); "auto" = the year named in the
# question, else each company's latest fiscal year ("in their latest fiscal year")
METRIC_FROM_ID = {
    "revenue": "revenue",
    "net_income": "net_income",
    "rd": "rd",
    "tech_dev": "rd",
    "operating_income": "operating_income",
}
CALC_SPECS = {
    "calc-aapl-rev-growth": ("growth", ("AAPL", 2024, "revenue"), ("AAPL", 2023, "revenue")),
    "calc-msft-rev-growth": ("growth", ("MSFT", 2024, "revenue"), ("MSFT", 2023, "revenue")),
    "calc-nvda-rev-growth": ("growth", ("NVDA", 2024, "revenue"), ("NVDA", 2023, "revenue")),
    "calc-meta-rev-growth": ("growth", ("META", 2024, "revenue"), ("META", 2023, "revenue")),
    "calc-tsla-rev-growth": ("growth", ("TSLA", 2024, "revenue"), ("TSLA", 2023, "revenue")),
    "calc-aapl-net-margin": ("ratio", ("AAPL", 2024, "net_income"), ("AAPL", 2024, "revenue")),
    "calc-meta-op-margin": (
        "ratio",
        ("META", 2024, "operating_income"),
        ("META", 2024, "revenue"),
    ),
    "calc-adbe-rd-share": ("ratio", ("ADBE", 2024, "rd"), ("ADBE", 2024, "revenue")),
    "calc-nflx-op-margin": (
        "ratio",
        ("NFLX", 2024, "operating_income"),
        ("NFLX", 2024, "revenue"),
    ),
    "calc-googl-ni-growth": (
        "growth",
        ("GOOGL", 2025, "net_income"),
        ("GOOGL", 2024, "net_income"),
    ),
    "calc-amzn-op-margin": (
        "ratio",
        ("AMZN", 2023, "operating_income"),
        ("AMZN", 2023, "revenue"),
    ),
    "followup-growth": ("growth", ("META", 2024, "rd"), ("META", 2023, "rd")),
}
# expected[i] / alternatives[i] -> what it should equal
VALUE_SPECS = {
    "compare-aapl-msft-rd": {
        "expected": [("AAPL", 2024, "rd"), ("MSFT", 2024, "rd")],
        "winner": ("max", [("AAPL", 2024, "rd"), ("MSFT", 2024, "rd")]),
    },
    "compare-rd-three": {
        "expected": [("META", "auto", "rd")],
        "winner": (
            "max",
            [("AAPL", "auto", "rd"), ("MSFT", "auto", "rd"), ("META", "auto", "rd")],
        ),
        "evidence_refs": [
            ("AAPL", "auto", "rd"),
            ("MSFT", "auto", "rd"),
            ("META", "auto", "rd"),
        ],
    },
    "compare-tsla-adbe-ni": {
        "expected": [("TSLA", 2024, "net_income"), ("ADBE", 2024, "net_income")],
        "alternatives": [("TSLA", 2024, "profit_loss")],
    },
    "followup-switch-company": {"expected": [("MSFT", 2024, "revenue")]},
}
FOLLOWUP_GROWTH_ALT = ("diff", ("META", 2024, "rd"), ("META", 2023, "rd"))
NAME_OF = {
    "AAPL": "Apple",
    "MSFT": "Microsoft",
    "META": "Meta",
    "TSLA": "Tesla",
    "ADBE": "Adobe",
}


# ── SEC access ─────────────────────────────────────────────────────────────
def user_agent() -> str:
    env = REPO_ROOT / ".env"
    for line in env.read_text().splitlines():
        line = line.strip()
        if line.startswith("SEC_USER_AGENT="):
            ua = line.split("=", 1)[1].strip().strip('"').strip("'")
            if ua:
                return ua
    sys.exit("SEC_USER_AGENT not found in repo-root .env")


class Sec:
    MIN_INTERVAL = 0.25  # ≤ 4 requests/second; another agent shares the SEC quota

    def __init__(self, refresh: bool) -> None:
        self.refresh = refresh
        self._last = 0.0
        self._client: httpx.Client | None = None

    def client(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                headers={"User-Agent": user_agent(), "Accept-Encoding": "gzip, deflate"},
                timeout=60,
                follow_redirects=True,
            )
        return self._client

    def get_json(self, url: str, cache_name: str) -> dict:
        return json.loads(self.get_bytes(url, cache_name))

    def get_bytes(self, url: str, cache_name: str) -> bytes:
        path = CACHE / cache_name
        if path.exists() and not self.refresh:
            return path.read_bytes()
        for attempt in range(4):
            wait = self.MIN_INTERVAL - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            resp = self.client().get(url)
            if resp.status_code in (429, 503):
                time.sleep(2 * (attempt + 1))
                continue
            resp.raise_for_status()
            CACHE.mkdir(parents=True, exist_ok=True)
            path.write_bytes(resp.content)
            return resp.content
        raise RuntimeError(f"SEC kept refusing {url}")


# ── fact helpers ───────────────────────────────────────────────────────────
def days(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def annual_10k(entries: list[dict]) -> list[dict]:
    return [
        e
        for e in entries
        if e.get("form") in ("10-K", "10-K/A")
        and e.get("fp") == "FY"
        and e.get("start")
        and 350 <= days(e["start"], e["end"]) <= 380
    ]


class Company:
    def __init__(
        self, ticker: str, cik: int, facts: dict, subs: dict, sec: Sec | None = None
    ) -> None:
        self.sec = sec
        self.ticker = ticker
        self.cik = cik
        self.gaap = facts["facts"].get("us-gaap", {})
        self.filings = self._filings(subs)
        self.fy_end, self.fy_accn = self._fiscal_years()

    @staticmethod
    def _filings(subs: dict) -> dict[str, dict]:
        out = {}
        for block in [subs["filings"]["recent"], *subs.get("older", [])]:
            for i, form in enumerate(block["form"]):
                if form not in ("10-K", "10-K/A"):
                    continue
                accn = block["accessionNumber"][i]
                out[accn] = {
                    "form": form,
                    "filed": block["filingDate"][i],
                    "report_date": block["reportDate"][i],
                    "primary_document": block["primaryDocument"][i],
                }
        return out

    def _fiscal_years(self) -> tuple[dict[int, str], dict[int, str]]:
        """Fiscal-year label -> period end, taken from the company's own 10-K for that year."""
        ends: dict[tuple[int, str], str] = {}
        for concept in (
            "Revenues",
            "RevenueFromContractWithCustomerExcludingAssessedTax",
            "NetIncomeLoss",
        ):
            for e in annual_10k(self._usd(concept)):
                if e.get("form") != "10-K":
                    continue
                key = (e["fy"], e["accn"])
                if e["end"] > ends.get(key, ""):
                    ends[key] = e["end"]
        fy_end: dict[int, str] = {}
        fy_accn: dict[int, str] = {}
        for (fy, accn), end in sorted(ends.items(), key=lambda kv: kv[0][1]):
            fy_end[fy] = end  # later accession for the same fy (rare) wins
            fy_accn[fy] = accn
        return fy_end, fy_accn

    def _usd(self, concept: str) -> list[dict]:
        node = self.gaap.get(concept)
        return node["units"].get("USD", []) if node else []

    def latest_fy(self) -> int:
        return max(self.fy_end)

    def period_facts(self, concept: str, fy: int) -> list[dict]:
        end = self.fy_end[fy]
        return [e for e in annual_10k(self._usd(concept)) if e["end"] == end]

    def filing_url(self, accn: str) -> str | None:
        f = self.filings.get(accn)
        if not f:
            return None
        return (
            f"https://www.sec.gov/Archives/edgar/data/{self.cik}/"
            f"{accn.replace('-', '')}/{f['primary_document']}"
        )

    def resolve(self, metric: str, fy: int | str) -> dict:
        """Best SEC value for (metric, fiscal year), with provenance and restatement history."""
        fy_n = self.latest_fy() if fy == "latest" else int(fy)
        own_accn = self.fy_accn.get(fy_n)
        # pass 1: a concept the company used in its own 10-K for that year; pass 2: any 10-K
        candidates = [
            c
            for c in CONCEPTS[metric]
            if any(e["accn"] == own_accn for e in self.period_facts(c, fy_n))
        ]
        candidates += [c for c in CONCEPTS[metric] if c not in candidates]
        for concept in candidates:
            facts = self.period_facts(concept, fy_n)
            if not facts:
                continue
            history: dict[int, list[str]] = {}
            for e in sorted(facts, key=lambda x: x["filed"]):
                history.setdefault(int(e["val"]), [])
                if e["accn"] not in history[int(e["val"])]:
                    history[int(e["val"])].append(e["accn"])
            own = [e for e in facts if e["accn"] == own_accn]
            chosen = own[0] if own else sorted(facts, key=lambda x: x["filed"])[0]
            return {
                "ticker": self.ticker,
                "fy": fy_n,
                "metric": metric,
                "concept": concept,
                "value": int(chosen["val"]),
                "period": f"{chosen['start']}..{chosen['end']}",
                "accn": chosen["accn"],
                "from_own_10k": bool(own),
                "values_by_accn": {str(v): a for v, a in history.items()},
                "restated": len(history) > 1,
            }
        ext = EXTENSIONS.get((self.ticker, metric))
        if ext and own_accn:
            val = self.instance_value(own_accn, ext, fy_n)
            if val is not None:
                return {
                    "ticker": self.ticker,
                    "fy": fy_n,
                    "metric": metric,
                    "concept": f"{self.ticker.lower()}:{ext} (instance doc)",
                    "value": val,
                    "period": f"..{self.fy_end[fy_n]}",
                    "accn": own_accn,
                    "from_own_10k": True,
                    "values_by_accn": {str(val): [own_accn]},
                    "restated": False,
                }
        return {"ticker": self.ticker, "fy": fy_n, "metric": metric, "value": None}

    def instance_value(self, accn: str, local_name: str, fy: int) -> int | None:
        """Read an extension fact from the filing's XBRL instance (dimensionless, full-year context)."""
        if self.sec is None:
            return None
        folder = f"https://www.sec.gov/Archives/edgar/data/{self.cik}/{accn.replace('-', '')}"
        index = self.sec.get_json(f"{folder}/index.json", f"index_{accn}.json")
        names = [i["name"] for i in index["directory"]["item"]]
        inst = next((n for n in names if n.endswith("_htm.xml")), None)
        if inst is None:
            return None
        root = ET.fromstring(self.sec.get_bytes(f"{folder}/{inst}", f"instance_{accn}.xml"))
        end = self.fy_end[fy]
        ctx_ok = set()
        for ctx in root.iter("{http://www.xbrl.org/2003/instance}context"):
            if ctx.find(".//{http://xbrl.org/2006/xbrldi}explicitMember") is not None:
                continue
            s = ctx.find(".//{http://www.xbrl.org/2003/instance}startDate")
            e = ctx.find(".//{http://www.xbrl.org/2003/instance}endDate")
            if (
                s is not None
                and e is not None
                and e.text == end
                and 350 <= days(s.text, e.text) <= 380
            ):
                ctx_ok.add(ctx.get("id"))
        vals = {
            int(float(el.text))
            for el in root.iter()
            if isinstance(el.tag, str)
            and el.tag.endswith("}" + local_name)
            and el.get("contextRef") in ctx_ok
        }
        return vals.pop() if len(vals) == 1 else None

    def scan_value(self, value: int, fy: int) -> list[str]:
        """Every us-gaap concept reporting exactly ``value`` for fiscal year ``fy``."""
        end = self.fy_end.get(fy)
        hits = []
        for concept, node in self.gaap.items():
            for e in annual_10k(node["units"].get("USD", [])):
                if e["end"] == end and int(e["val"]) == value:
                    hits.append(concept)
                    break
        return hits


# ── audit ──────────────────────────────────────────────────────────────────
def year_in(question: str) -> int:
    years = re.findall(r"\b(20\d\d)\b", question)
    return int(years[-1])


def evidence_numbers(case: dict) -> list[tuple[str, str, int]]:
    out = []
    for t, items in (case.get("evidence") or {}).items():
        for s in items:
            out.append((t, s, int(s.replace(",", "")) * EVIDENCE_SCALE[t]))
    return out


def check_value(expected: int, ref: dict, companies: dict[str, Company]) -> dict:
    got = ref.get("value")
    row = {"expected": expected, "sec": got, "ref": ref}
    if got is None:
        hits = companies[ref["ticker"]].scan_value(expected, ref["fy"])
        row["status"] = "explained" if hits else "not_found"
        row["note"] = (
            f"no candidate concept; exact value found under {hits}" if hits else "no SEC fact"
        )
    elif got == expected:
        row["status"] = "match"
        if ref["restated"]:
            row["note"] = f"restated in a later filing: {ref['values_by_accn']}"
    elif str(expected) in ref["values_by_accn"]:
        row["status"] = "explained"
        row["note"] = f"equals a restated value (accession {ref['values_by_accn'][str(expected)]})"
    else:
        row["status"] = "mismatch"
        row["diff"] = expected - got
        hits = companies[ref["ticker"]].scan_value(expected, ref["fy"])
        if hits:
            row["note"] = f"expected value is reported under {hits} instead"
    return row


def compute(kind: str, a: int, b: int) -> float:
    if kind == "growth":
        return (a / b - 1) * 100
    if kind == "ratio":
        return a / b * 100
    if kind == "diff":
        return a - b
    raise ValueError(kind)


def worst(statuses: list[str]) -> str:
    for s in ("mismatch", "not_found", "explained", "match"):
        if s in statuses:
            return s
    return "match"


def audit_case(case: dict, companies: dict[str, Company]) -> dict:
    cid, ctype = case["id"], case["type"]
    res: dict = {"id": cid, "type": ctype, "question": case["question"], "checks": []}

    def ref(t, fy, m):
        if fy == "auto":
            years = re.findall(r"\b(20\d\d)\b", case["question"])
            fy = int(years[-1]) if years else "latest"
        return companies[t].resolve(m, fy)

    if ctype == "metric":
        t = case["tickers"][0]
        metric = METRIC_FROM_ID[cid.split("-", 2)[2]]
        fy = year_in(case["question"])
        res["checks"].append(
            check_value(case["expected"][0]["value"], ref(t, fy, metric), companies)
        )
        for alt in case.get("alternatives", []):
            alt_metric = "profit_loss" if metric == "net_income" else metric
            row = check_value(alt["value"], ref(t, fy, alt_metric), companies)
            row["role"] = "alternative"
            res["checks"].append(row)
        ev_refs = [c["ref"] for c in res["checks"]]
    elif cid in CALC_SPECS:
        kind, ra, rb = CALC_SPECS[cid]
        a, b = ref(*ra), ref(*rb)
        ev_refs = [a, b]
        exp = case["expected"][0]
        recomputed = compute(kind, a["value"], b["value"])
        delta = recomputed - exp["value"]
        res["checks"].append(
            {
                "expected": exp["value"],
                "sec": round(recomputed, 4),
                "formula": f"{kind}({ra} , {rb})",
                "inputs": [a, b],
                "delta_pp": round(delta, 4),
                "status": "match" if abs(delta) <= 0.1 else "mismatch",
            }
        )
        if cid == "followup-growth":
            kind2, ra2, rb2 = FOLLOWUP_GROWTH_ALT
            d = compute(kind2, ref(*ra2)["value"], ref(*rb2)["value"])
            alt = case["alternatives"][0]["value"]
            res["checks"].append(
                {
                    "role": "alternative",
                    "expected": alt,
                    "sec": d,
                    "formula": "META R&D 2024 - 2023",
                    "status": "match" if d == alt else "mismatch",
                }
            )
        res["ticker_ok"] = sorted({ra[0], rb[0]}) == sorted(case["tickers"])
    elif cid in VALUE_SPECS:
        spec = VALUE_SPECS[cid]
        refs = [ref(*r) for r in spec["expected"]]
        for exp, r in zip(case["expected"], refs, strict=True):
            res["checks"].append(check_value(exp["value"], r, companies))
        for alt, r in zip(case.get("alternatives", []), spec.get("alternatives", []), strict=True):
            row = check_value(alt["value"], ref(*r), companies)
            row["role"] = "alternative"
            res["checks"].append(row)
        ev_refs = [ref(*r) for r in spec.get("evidence_refs", [])] or [
            c["ref"] for c in res["checks"]
        ]
        if "winner" in spec:
            _, wrefs = spec["winner"]
            vals = {r[0]: ref(*r) for r in wrefs}
            win = max(vals, key=lambda k: vals[k]["value"])
            kw = [case["winner"]] if case.get("winner") else case.get("keywords", [])
            ok = NAME_OF[win] in kw
            res["checks"].append(
                {
                    "role": "winner",
                    "expected": kw,
                    "sec": NAME_OF[win],
                    "values": {k: (v["fy"], v["value"]) for k, v in vals.items()},
                    "status": "match" if ok else "mismatch",
                }
            )
        res["ticker_ok"] = sorted(
            {r[0] for r in spec["expected"]} | {r[0] for r in spec.get("winner", (0, []))[1]}
        ) == sorted(case["tickers"])
    else:
        res["status"] = "inspection"
        return res

    # evidence strings must equal SEC figures of the case's inputs
    sec_vals = {(r["ticker"], r["value"]) for r in ev_refs if r.get("value") is not None}
    ev = []
    for t, s, v in evidence_numbers(case):
        ev.append({"ticker": t, "evidence": s, "ok": (t, v) in sec_vals})
    res["evidence"] = ev
    if ctype == "metric":
        res["ticker_ok"] = case["tickers"] == [res["checks"][0]["ref"]["ticker"]]
    statuses = [c["status"] for c in res["checks"]]
    if not all(e["ok"] for e in ev):
        statuses.append("mismatch")
        res["evidence_issue"] = True
    if not res.get("ticker_ok", True):
        statuses.append("mismatch")
    res["status"] = worst(statuses)
    return res


def fiscal_year_table(companies: dict[str, Company], years: dict[str, set[int]]) -> list[dict]:
    rows = []
    for t, fys in sorted(years.items()):
        c = companies[t]
        months, _ = FY_CONVENTION[t]
        for fy in sorted(fys | {c.latest_fy()}):
            end = c.fy_end.get(fy)
            accn = c.fy_accn.get(fy)
            filing = c.filings.get(accn or "", {})
            d = date.fromisoformat(end) if end else None
            conv_ok = bool(d and d.month in months and d.year == fy)
            rows.append(
                {
                    "ticker": t,
                    "fiscal_year": fy,
                    "period_end": end,
                    "own_10k_accn": accn,
                    "submissions_report_date": filing.get("report_date"),
                    "report_date_agrees": filing.get("report_date") == end,
                    "convention_ok": conv_ok,
                    "url": c.filing_url(accn) if accn else None,
                    "is_latest": fy == c.latest_fy(),
                }
            )
    return rows


def fmt(v) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.2f}"
    if isinstance(v, int) and abs(v) >= 1000:
        return f"{v:,}"
    return str(v)


def markdown(results: list[dict], fy_rows: list[dict], counts: dict) -> str:
    lines = [
        "# Golden-set audit vs SEC XBRL API",
        "",
        f"Generated {date.today().isoformat()} by `evals/golden_audit.py`. "
        + ", ".join(f"{k}: {v}" for k, v in counts.items()),
        "",
        "| Case | Type | Expected | SEC | Concept / formula | Accession | Status | Note |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        if r["status"] == "inspection":
            lines.append(f"| {r['id']} | {r['type']} | - | - | - | - | inspection | see report |")
            continue
        for c in r["checks"]:
            refd = c.get("ref") or {}
            concept = refd.get("concept") or c.get("formula", "")
            if refd:
                concept = f"{concept} FY{refd.get('fy')}"
            accn = refd.get("accn", "")
            if "inputs" in c:
                accn = ", ".join(i["accn"] for i in c["inputs"])
            note = c.get("note", "")
            if "delta_pp" in c:
                note = f"Δ {c['delta_pp']:+.3f} pp"
            if c.get("role"):
                note = f"[{c['role']}] {note}"
            lines.append(
                f"| {r['id']} | {r['type']} | {fmt(c['expected'])} | {fmt(c['sec'])} | {concept} | "
                f"{accn} | {c['status']} | {note} |"
            )
        bad_ev = [e["evidence"] for e in r.get("evidence", []) if not e["ok"]]
        if bad_ev:
            lines.append(
                f"| {r['id']} | evidence | {bad_ev} | - | - | - | mismatch | evidence not a SEC input |"
            )
        if not r.get("ticker_ok", True):
            lines.append(f"| {r['id']} | tickers | - | - | - | - | mismatch | tickers wrong |")
    lines += [
        "",
        "## Fiscal-year labels (A3)",
        "",
        "| Ticker | FY | Period end (own 10-K) | Accession | reportDate agrees | Convention ok | Latest |",
        "|---|---|---|---|---|---|---|",
    ]
    for f in fy_rows:
        lines.append(
            f"| {f['ticker']} | {f['fiscal_year']} | {f['period_end']} | {f['own_10k_accn']} | "
            f"{f['report_date_agrees']} | {f['convention_ok']} | {f['is_latest']} |"
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="ignore the cache and re-download")
    ap.add_argument("--golden", type=Path, default=GOLDEN, help="golden file to audit")
    args = ap.parse_args()
    sec = Sec(args.refresh)

    tickers_json = sec.get_json(
        "https://www.sec.gov/files/company_tickers.json", "company_tickers.json"
    )
    cik_of = {row["ticker"]: int(row["cik_str"]) for row in tickers_json.values()}
    companies = {}
    for t in TICKERS:
        cik = cik_of[t]
        facts = sec.get_json(
            f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json",
            f"companyfacts_CIK{cik:010d}.json",
        )
        subs = sec.get_json(
            f"https://data.sec.gov/submissions/CIK{cik:010d}.json",
            f"submissions_CIK{cik:010d}.json",
        )
        # "recent" holds the last 1,000 filings; frequent filers push older 10-Ks into extra files
        subs["older"] = [
            sec.get_json(f"https://data.sec.gov/submissions/{f['name']}", f["name"])
            for f in subs["filings"].get("files", [])
            if f["filingTo"] >= "2022-01-01"
        ]
        companies[t] = Company(t, cik, facts, subs, sec)

    cases = [json.loads(line) for line in args.golden.read_text().splitlines() if line.strip()]
    results = [audit_case(c, companies) for c in cases]

    years: dict[str, set[int]] = {}
    for r in results:
        for c in r.get("checks", []):
            for x in [c.get("ref"), *c.get("inputs", [])]:
                if x and x.get("fy"):
                    years.setdefault(x["ticker"], set()).add(x["fy"])
    fy_rows = fiscal_year_table(companies, years)

    counts: dict[str, int] = {}
    for r in results:
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    out = {
        "generated": date.today().isoformat(),
        "source": "data.sec.gov companyfacts + submissions (independent of FinRAG)",
        "counts": counts,
        "fiscal_years": fy_rows,
        "filings": {
            t: {fy: companies[t].filing_url(a) for fy, a in companies[t].fy_accn.items()}
            for t in TICKERS
        },
        "cases": results,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "golden_audit.json").write_text(json.dumps(out, indent=2, default=str))
    md = markdown(results, fy_rows, counts)
    (RESULTS / "golden_audit.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
