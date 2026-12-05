"""
Phase B ingestion audit: is the data FinRAG stored right? (docs/qa/phase-b-plan.md)

    B1  every stored XBRL fact vs the SEC Company Facts API, fetched directly
    B2  every stored fiscal-year label vs the period end and the company's fiscal calendar
    B3  Items 1/1A/7/7A/8 present + sampled sentences from the original 10-K HTML found
    B4  the income statement table (rows, year headers, units) survives chunking

Independence: nothing from app/ is imported. The SEC is called with urllib, the HTML is
parsed with the standard-library html.parser, fiscal years come from a hard-coded calendar
and the reference value is picked by this file's own rules. The only thing shared with
FinRAG is the metric → us-gaap tag alias list, copied below as a *specification* (which tag
counts as "revenue" is a product decision) from app/edgar/facts.py:30-68.

The database is opened read-only (default_transaction_read_only=on); only SELECTs run.
Raw SEC responses are cached in evals/results/sec_cache/ (git-ignored). The SEC User-Agent
is read from the repo-root .env and never printed.

Run from backend/:
    uv run python evals/data_audit.py               # all checks
    uv run python evals/data_audit.py --only b1,b2
Output: evals/results/data_audit.json
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from html import unescape
from html.parser import HTMLParser
from itertools import pairwise
from pathlib import Path
from typing import Any

import psycopg

ROOT = Path(__file__).resolve().parents[2]
RESULTS = Path(__file__).resolve().parent / "results"
CACHE = RESULTS / "sec_cache"
OUT = RESULTS / "data_audit.json"

# ── specification: metric → us-gaap tags (priority order), unit, instant? ───────────
# Copied from app/edgar/facts.py:30-68 (FinRAG's alias mapping). Documented, not imported.
ALIASES: dict[str, tuple[tuple[str, ...], str, bool]] = {
    "revenue": (("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
                 "SalesRevenueNet", "RevenueFromContractWithCustomerIncludingAssessedTax"),
                "USD", False),
    "cost_of_revenue": (("CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"),
                        "USD", False),
    "gross_profit": (("GrossProfit",), "USD", False),
    "research_and_development": (("ResearchAndDevelopmentExpense",
                                  "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"),
                                 "USD", False),
    "sga": (("SellingGeneralAndAdministrativeExpense", "GeneralAndAdministrativeExpense"),
            "USD", False),
    "operating_income": (("OperatingIncomeLoss",), "USD", False),
    "net_income": (("NetIncomeLoss", "ProfitLoss"), "USD", False),
    "eps_diluted": (("EarningsPerShareDiluted",), "USD/shares", False),
    "operating_cash_flow": (("NetCashProvidedByUsedInOperatingActivities",), "USD", False),
    "capex": (("PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
               "PaymentsForProceedsFromProductiveAssets"), "USD", False),
    "total_assets": (("Assets",), "USD", True),
    "total_liabilities": (("Liabilities",), "USD", True),
    "stockholders_equity": (("StockholdersEquity",
                             "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"),
                            "USD", True),
    "cash": (("CashAndCashEquivalentsAtCarryingValue",
              "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"), "USD", True),
    "long_term_debt": (("LongTermDebtNoncurrent", "LongTermDebt"), "USD", True),
    "diluted_shares": (("WeightedAverageNumberOfDilutedSharesOutstanding",), "shares", False),
}  # fmt: skip
DERIVED = {"free_cash_flow"}  # operating_cash_flow − capex

# ── independent fiscal calendar (from the companies' 10-K cover pages) ───────────────
# rule(year) → the period-end date of fiscal year `year`. FY label = calendar year of end.


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = (date(year, month + 1, 1) if month < 12 else date(year + 1, 1, 1)) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _closest_weekday(target: date, weekday: int) -> date:
    return min(
        (target + timedelta(days=k) for k in range(-3, 4)),
        key=lambda d: (d.weekday() != weekday, abs((d - target).days)),
    )


CALENDAR: dict[str, tuple[str, Any]] = {
    "AAPL": ("last Saturday of September", lambda y: _last_weekday(y, 9, 5)),
    "ADBE": ("Friday closest to 30 November", lambda y: _closest_weekday(date(y, 11, 30), 4)),
    "MSFT": ("30 June", lambda y: date(y, 6, 30)),
    "NVDA": ("last Sunday of January", lambda y: _last_weekday(y, 1, 6)),
    **{t: ("31 December", lambda y: date(y, 12, 31)) for t in ("AMZN", "GOOGL", "META", "NFLX", "TSLA")},
}  # fmt: skip


def fy_end(ticker: str, fy: int) -> date:
    return CALENDAR[ticker][1](fy)


def fy_of(ticker: str, end: date) -> int | None:
    """The fiscal year whose calendar end is `end`, or None if `end` is off-calendar."""
    for fy in (end.year - 1, end.year, end.year + 1):
        if fy_end(ticker, fy) == end:
            return fy
    return None


# ── environment ────────────────────────────────────────────────────────────────────


def _env() -> dict[str, str]:
    out = {}
    for line in (ROOT / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


ENV = _env()

# ── SEC client: own fetch, throttle, disk cache ────────────────────────────────────

_last_request = 0.0
MIN_INTERVAL = 0.25  # ≤ 4 requests/second (another agent shares the SEC's 10/s budget)
stats = Counter()


def sec_get(url: str) -> bytes:
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", url.split("://", 1)[1])
    path = CACHE / name
    if path.exists():
        stats["cache_hits"] += 1
        return path.read_bytes()
    ua = ENV.get("SEC_USER_AGENT")
    if not ua:
        sys.exit("SEC_USER_AGENT is not set in the repo-root .env")
    global _last_request
    for attempt in range(5):
        wait = MIN_INTERVAL - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()
        req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
            stats["requests"] += 1
            CACHE.mkdir(parents=True, exist_ok=True)
            path.write_bytes(body)
            return body
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503) and attempt < 4:
                time.sleep(2 * (attempt + 1))
                continue
            raise RuntimeError(f"SEC GET {url} failed: HTTP {e.code}") from None
    raise RuntimeError(f"SEC GET {url} failed")


def companyfacts(cik: int) -> dict[str, Any]:
    return json.loads(sec_get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"))


def submissions(cik: int, need: set[str]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """Profile + accession → filing row, paging into older files until `need` is covered."""
    s = json.loads(sec_get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json"))

    def rows(block: dict[str, Any]) -> dict[str, dict[str, Any]]:
        keys = list(block)
        return {
            r["accessionNumber"]: r
            for r in (dict(zip(keys, v, strict=True)) for v in zip(*block.values(), strict=True))
        }

    by_acc = rows(s["filings"]["recent"])
    for extra in s["filings"].get("files", []):
        if need <= set(by_acc):
            break
        by_acc.update(
            rows(json.loads(sec_get(f"https://data.sec.gov/submissions/{extra['name']}")))
        )
    return s, by_acc


# ── database (read-only) ───────────────────────────────────────────────────────────


def db() -> psycopg.Connection:
    url = ENV["DATABASE_URL"].replace("postgresql+psycopg://", "postgresql://")
    conn = psycopg.connect(url, options="-c default_transaction_read_only=on")
    assert conn.execute("SHOW default_transaction_read_only").fetchone()[0] == "on"
    return conn


def fetch(conn: psycopg.Connection, sql: str, *args: Any) -> list[dict[str, Any]]:
    cur = conn.execute(sql, args)
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r, strict=True)) for r in cur.fetchall()]


# ── B1 / B2 ────────────────────────────────────────────────────────────────────────


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= 1e-9 * max(abs(a), abs(b), 1.0)


@dataclass
class SecIndex:
    """Annual 10-K entries of one company, keyed for lookup."""

    by_concept_end: dict[tuple[str, str, date], list[dict[str, Any]]]  # (concept, unit, end)
    own_accession: dict[date, str]  # FY period end → the 10-K that reported it as its own year
    accessions: set[str]


def index_sec(facts: dict[str, Any]) -> SecIndex:
    by: dict[tuple[str, str, date], list[dict[str, Any]]] = defaultdict(list)
    acc_end: dict[str, date] = {}
    acc_filed: dict[str, str] = {}
    accs: set[str] = set()
    for concept, node in facts.get("facts", {}).get("us-gaap", {}).items():
        for unit, entries in node.get("units", {}).items():
            for e in entries:
                if e.get("form") not in ("10-K", "10-K/A"):
                    continue
                accs.add(e["accn"])
                end = date.fromisoformat(e["end"])
                days = (end - date.fromisoformat(e["start"])).days if e.get("start") else None
                if days is not None and not 350 <= days <= 380:
                    continue
                by[(concept, unit, end)].append({**e, "_days": days})
                # a 10-K's own fiscal year = the latest annual period it reports
                if days is not None and e["form"] == "10-K":
                    if end > acc_end.get(e["accn"], date.min):
                        acc_end[e["accn"]] = end
                    acc_filed[e["accn"]] = e["filed"]
    own: dict[date, str] = {}
    for acc, end in sorted(acc_end.items(), key=lambda kv: acc_filed[kv[0]]):
        own.setdefault(end, acc)  # earliest-filed 10-K for that period
    return SecIndex(by, own, accs)


def candidates(ix: SecIndex, metric: str, end: date) -> dict[str, list[dict[str, Any]]]:
    concepts, unit, instant = ALIASES[metric]
    out: dict[str, list[dict[str, Any]]] = {}
    for c in concepts:
        es = [
            e for e in ix.by_concept_end.get((c, unit, end), []) if (e["_days"] is None) == instant
        ]
        if es:
            out[c] = sorted(es, key=lambda e: (e["filed"], e["form"] != "10-K"))
    return out


def reference(ix: SecIndex, metric: str, end: date) -> dict[str, Any] | None:
    """Value as reported in that fiscal year's own 10-K, highest-priority tag present there;
    otherwise the earliest-filed 10-K value of the highest-priority tag."""
    cands = candidates(ix, metric, end)
    if not cands:
        return None
    own = ix.own_accession.get(end)
    for c, es in cands.items():
        for e in es:
            if e["accn"] == own:
                return {"concept": c, "value": float(e["val"]), "accession": e["accn"],
                        "form": e["form"], "source": "own 10-K"}  # fmt: skip
    c, es = next(iter(cands.items()))
    e = es[0]
    return {"concept": c, "value": float(e["val"]), "accession": e["accn"], "form": e["form"],
            "source": "earliest 10-K (own 10-K has no value)"}  # fmt: skip


SPLIT_METRICS = {"eps_diluted", "diluted_shares"}
_SPLITS = (2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50, 70, 100)


_SPLIT_PRODUCTS = {a * b for a in (1, *_SPLITS) for b in (1, *_SPLITS)}  # e.g. 7×4 (AAPL)


def _clean_split(ratio: float) -> bool:
    return any(abs(ratio * n - 1) < 0.03 or abs(ratio / n - 1) < 0.03 for n in _SPLIT_PRODUCTS)


def classify(stored: dict[str, Any], ix: SecIndex, end: date) -> dict[str, Any]:
    ref = reference(ix, stored["metric"], end)
    val = float(stored["value"])
    out: dict[str, Any] = {"reference": ref}
    if ref is None:
        out["class"] = "no_reference"
        return out
    if _same(val, ref["value"]):
        out["class"] = "exact"
        if stored["concept"] != ref["concept"]:
            out["note"] = f"same value, different tag (stored {stored['concept']})"
        return out
    cands = candidates(ix, stored["metric"], end)
    same_tag = [e for e in cands.get(ref["concept"], []) if _same(val, float(e["val"]))]
    if same_tag:
        out["class"] = "explained:restatement"
        out["note"] = (
            f"stored value is the {ref['concept']} figure from {same_tag[0]['accn']} "
            f"(filed {same_tag[0]['filed']}); own 10-K reported {ref['value']:,}"
        )
        return out
    for c, es in cands.items():
        hit = [e for e in es if _same(val, float(e["val"]))]
        if hit:
            out["class"] = "explained:alias"
            out["note"] = (
                f"stored value is tag {c} ({hit[0]['accn']}); reference tag {ref['concept']} "
                f"= {ref['value']:,}"
            )
            return out
    ratio = val / ref["value"] if ref["value"] else None
    if ratio and stored["metric"] in SPLIT_METRICS and _clean_split(ratio):
        # Per-share figures and share counts are restated to today's share basis by design
        # (QA Phase E D-02); the own 10-K's figure times a clean split ratio is expected.
        out["class"] = "explained:split-adjusted"
        out["note"] = f"own 10-K reported {ref['value']:,}; restated for a {ratio:g}× split"
        return out
    out["class"] = "mismatch"
    if ratio and any(abs(ratio - k) < 1e-6 * k for k in (1e3, 1e6, 1e-3, 1e-6)):
        out["note"] = f"scale error ×{ratio:g}"
    return out


def provenance_ok(stored: dict[str, Any], facts: dict[str, Any]) -> bool:
    node = facts.get("facts", {}).get("us-gaap", {}).get(stored["concept"], {})
    for e in node.get("units", {}).get(stored["unit"], []):
        if (
            e.get("accn") == stored["accession"]
            and e.get("form") == stored["form"]
            and e["end"] == stored["period_end"].isoformat()
            and (e.get("start") or None)
            == (stored["period_start"].isoformat() if stored["period_start"] else None)
            and (
                _same(float(e["val"]), float(stored["value"]))
                or (
                    stored["metric"] in SPLIT_METRICS
                    and float(e["val"])
                    and _clean_split(float(stored["value"]) / float(e["val"]))
                )
            )
        ):
            return True
    return False


def run_b1_b2(conn: psycopg.Connection) -> dict[str, Any]:
    companies = fetch(conn, "SELECT ticker, cik, fiscal_year_end FROM companies ORDER BY ticker")
    facts_rows = fetch(conn, "SELECT * FROM financial_facts ORDER BY ticker, metric, fiscal_year")
    docs = fetch(
        conn,
        "SELECT id, ticker, fiscal_year, period_end, accession, source_url FROM documents "
        "WHERE kind = '10-K' ORDER BY ticker, fiscal_year",
    )
    by_ticker: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in facts_rows:
        by_ticker[r["ticker"]].append(r)

    b1: list[dict[str, Any]] = []
    b2: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    meta: list[dict[str, Any]] = []
    doc_checks: list[dict[str, Any]] = []
    for co in companies:
        t, cik = co["ticker"], co["cik"]
        sec = companyfacts(cik)
        ix = index_sec(sec)
        rows = by_ticker[t]
        stored = {(r["metric"], r["fiscal_year"]): r for r in rows}

        for r in rows:
            fy = r["fiscal_year"]
            label_end = fy_end(t, fy)  # where the label says the year ends
            # ── B2 ──
            fy_from_end = fy_of(t, r["period_end"])
            days = (r["period_end"] - r["period_start"]).days if r["period_start"] else None
            instant = r["metric"] in ALIASES and ALIASES[r["metric"]][2]
            issues = []
            if fy_from_end is None:
                issues.append(f"period end {r['period_end']} is not a {CALENDAR[t][0]} year end")
            elif fy_from_end != fy:
                issues.append(
                    f"labelled FY{fy} but period ending {r['period_end']} is FY{fy_from_end}"
                )
            if instant and r["period_start"] is not None:
                issues.append("balance-sheet item has a start date")
            if not instant:
                if days is None or not 350 <= days <= 380:
                    issues.append(f"duration {days} days is not one year")
                elif r["period_start"] != fy_end(t, (fy_from_end or fy) - 1) + timedelta(days=1):
                    issues.append(f"period start {r['period_start']} ≠ previous FY end + 1 day")
            b2.append({"ticker": t, "metric": r["metric"], "fiscal_year": fy,
                       "period_start": str(r["period_start"]), "period_end": str(r["period_end"]),
                       "expected_period_end": str(label_end), "ok": not issues, "issues": issues})  # fmt: skip

            # ── B1 ── (compare against the SEC value for the period the *label* claims)
            entry: dict[str, Any] = {
                "ticker": t, "metric": r["metric"], "fiscal_year": fy, "stored_value": r["value"],
                "stored_concept": r["concept"], "stored_accession": r["accession"],
                "stored_period_end": str(r["period_end"]), "unit": r["unit"],
            }  # fmt: skip
            if r["metric"] in DERIVED:
                o, c = (
                    reference(ix, "operating_cash_flow", label_end),
                    reference(ix, "capex", label_end),
                )
                if o and c:
                    ref_v = o["value"] - c["value"]
                    entry["reference"] = {"value": ref_v, "concept": "OCF − capex",
                                          "accession": o["accession"], "source": "derived"}  # fmt: skip
                    entry["class"] = "exact" if _same(r["value"], ref_v) else "mismatch"
                    if entry["class"] == "mismatch":
                        so, sc = stored.get(("operating_cash_flow", fy)), stored.get(("capex", fy))
                        if so and sc and _same(r["value"], so["value"] - sc["value"]):
                            entry["note"] = "equals stored OCF − stored capex; inherits their error"
                else:
                    entry["class"], entry["reference"] = "no_reference", None
                entry["provenance_ok"] = None
            else:
                entry.update(classify(r, ix, label_end))
                entry["provenance_ok"] = provenance_ok(r, sec)
                exp_unit = ALIASES[r["metric"]][1]
                entry["unit_ok"] = r["unit"] == exp_unit
            if entry["class"] != "exact" and entry.get("reference"):
                entry["difference"] = r["value"] - entry["reference"]["value"]
            b1.append(entry)

        # ── B1-05 completeness (FYs inside the stored range) ──
        years = sorted({r["fiscal_year"] for r in rows})
        for fy in range(years[0], years[-1] + 1):
            end = fy_end(t, fy)
            for metric in ALIASES:
                if (metric, fy) in stored:
                    continue
                ref = reference(ix, metric, end)
                if ref:
                    missing.append({"ticker": t, "metric": metric, "fiscal_year": fy,
                                    "period_end": str(end), "sec_value": ref["value"],
                                    "sec_concept": ref["concept"], "sec_accession": ref["accession"]})  # fmt: skip
            if ("free_cash_flow", fy) not in stored:
                o, c = reference(ix, "operating_cash_flow", end), reference(ix, "capex", end)
                if o and c:
                    missing.append({"ticker": t, "metric": "free_cash_flow", "fiscal_year": fy,
                                    "period_end": str(end), "sec_value": o["value"] - c["value"],
                                    "sec_concept": "derived", "sec_accession": o["accession"]})  # fmt: skip

        # ── B2-04 / B2-05 ──
        tdocs = [d for d in docs if d["ticker"] == t]
        prof, by_acc = submissions(cik, {d["accession"] for d in tdocs})
        nominal = fy_end(t, max(years)).strftime("%m%d")
        meta.append({"ticker": t, "db_fiscal_year_end": co["fiscal_year_end"],
                     "sec_fiscal_year_end": prof.get("fiscalYearEnd"),
                     "calendar": CALENDAR[t][0], "latest_fy_end_by_calendar": nominal,
                     "ok": co["fiscal_year_end"] == prof.get("fiscalYearEnd")})  # fmt: skip
        for d in tdocs:
            f = by_acc.get(d["accession"], {})
            issues = []
            if fy_of(t, d["period_end"]) != d["fiscal_year"]:
                issues.append(f"FY{d['fiscal_year']} label vs period end {d['period_end']}")
            if not f:
                issues.append("accession not found in SEC submissions")
            else:
                if f.get("form") != "10-K":
                    issues.append(f"SEC form is {f.get('form')}")
                if f.get("reportDate") != d["period_end"].isoformat():
                    issues.append(
                        f"SEC reportDate {f.get('reportDate')} ≠ stored {d['period_end']}"
                    )
                if not (d["source_url"] or "").endswith("/" + f.get("primaryDocument", "?")):
                    issues.append("source_url is not the SEC primary document")
            doc_checks.append({"ticker": t, "fiscal_year": d["fiscal_year"], "accession": d["accession"],
                               "period_end": str(d["period_end"]),
                               "primary_document": f.get("primaryDocument"), "ok": not issues,
                               "issues": issues})  # fmt: skip

    chunk_mismatch = fetch(
        conn,
        "SELECT d.ticker AS doc_ticker, d.fiscal_year AS doc_fy, c.ticker, c.fiscal_year, "
        "count(*) AS n FROM chunks c JOIN documents d ON d.id = c.document_id "
        "WHERE d.kind = '10-K' AND (c.ticker IS DISTINCT FROM d.ticker "
        "OR c.fiscal_year IS DISTINCT FROM d.fiscal_year) GROUP BY 1, 2, 3, 4",
    )
    n_chunks = fetch(
        conn,
        "SELECT count(*) AS n FROM chunks c JOIN documents d ON d.id = c.document_id "
        "WHERE d.kind = '10-K'",
    )[0]["n"]

    classes = Counter(e["class"] for e in b1)
    n = len(b1)
    b1_summary = {
        "facts": n,
        "classes": dict(classes),
        "exact_pct": round(100 * classes["exact"] / n, 3) if n else 0,
        "unexplained": classes["mismatch"] + classes["no_reference"],
        "provenance_failures": sum(e.get("provenance_ok") is False for e in b1),
        "unit_failures": sum(e.get("unit_ok") is False for e in b1),
        "scale_errors": sum("scale error" in (e.get("note") or "") for e in b1),
        "tag_differs_same_value": sum(bool(e.get("note", "").startswith("same value")) for e in b1),
        "missing_facts": len(missing),
        "by_ticker": {
            t: dict(Counter(e["class"] for e in b1 if e["ticker"] == t))
            for t in sorted({e["ticker"] for e in b1})
        },
    }
    b2_summary = {
        "facts": len(b2),
        "ok": sum(e["ok"] for e in b2),
        "pct": round(100 * sum(e["ok"] for e in b2) / len(b2), 3) if b2 else 0,
        "company_metadata_ok": f"{sum(m['ok'] for m in meta)}/{len(meta)}",
        "documents_ok": f"{sum(d['ok'] for d in doc_checks)}/{len(doc_checks)}",
        "chunks_checked": n_chunks,
        "chunks_label_mismatch": sum(r["n"] for r in chunk_mismatch),
    }
    return {
        "b1": {"summary": b1_summary,
               "non_exact": [e for e in b1 if e["class"] != "exact"],
               "tag_differs_same_value": [e for e in b1 if e.get("note", "").startswith("same value")],
               "missing": missing, "all": b1},
        "b2": {"summary": b2_summary, "failures": [e for e in b2 if not e["ok"]],
               "company_metadata": meta, "documents": doc_checks,
               "chunk_label_mismatch": chunk_mismatch},
    }  # fmt: skip


# ── HTML (standard library) ────────────────────────────────────────────────────────

BLOCK = {
    "p", "div", "br", "tr", "table", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
    "section", "article", "center", "blockquote", "hr", "body", "dl", "dt", "dd", "title",
}  # fmt: skip
VOID = {"br", "hr", "img", "meta", "link", "input", "col", "area", "base", "wbr", "param"}
SKIP = {"script", "style", "head", "title", "ix:header", "noscript"}


@dataclass
class Table:
    rows: list[list[str]] = field(default_factory=list)
    before: str = ""  # the last non-table text before the table


class Extractor(HTMLParser):
    """Paragraphs outside tables + tables as rows of cell text; hidden content dropped."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[tuple[str, bool]] = []  # (tag, hidden-or-skipped)
        self.paras: list[str] = []
        self.tables: list[Table] = []
        self.buf: list[str] = []
        self.table_depth = 0
        self.cell: list[str] | None = None
        self.row: list[str] | None = None
        self.recent = ""

    @property
    def hidden(self) -> bool:
        return bool(self.stack) and self.stack[-1][1]

    def flush(self) -> None:
        text = norm("".join(self.buf))
        self.buf.clear()
        if text and self.table_depth == 0:
            self.paras.append(text)
            self.recent = (self.recent + " " + text)[-600:]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        style = (dict(attrs).get("style") or "").replace(" ", "").lower()
        hide = self.hidden or tag in SKIP or "display:none" in style
        if tag not in VOID:
            self.stack.append((tag, hide))
        if hide:
            return
        if tag == "table":
            self.flush()
            if self.table_depth == 0:
                self.tables.append(Table(before=self.recent))
            self.table_depth += 1
        elif tag == "tr" and self.table_depth:
            self.row = []
        elif tag in ("td", "th") and self.table_depth:
            self.cell = []
        elif tag == "br":
            (self.cell if self.cell is not None else self.buf).append(" ")
        elif tag in BLOCK and self.table_depth == 0:
            self.flush()

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in VOID:  # XHTML self-closed <div/>: treat as open+close
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)
        else:
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID:
            return
        if not any(t == tag for t, _ in self.stack):
            return
        was_hidden = False
        while self.stack:
            t, h = self.stack.pop()
            if t == tag:
                was_hidden = h
                break
        if was_hidden:
            return
        if tag in ("td", "th") and self.cell is not None and self.row is not None:
            self.row.append(norm("".join(self.cell)))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if any(self.row) and self.tables:
                self.tables[-1].rows.append(self.row)
            self.row = None
        elif tag == "table" and self.table_depth:
            self.table_depth -= 1
        elif tag in BLOCK and self.table_depth == 0:
            self.flush()

    def handle_data(self, data: str) -> None:
        if self.hidden:
            return
        if self.cell is not None:
            self.cell.append(data)
        elif self.table_depth == 0:
            self.buf.append(data)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", unescape(s))
    s = s.translate({0x2019: "'", 0x2018: "'", 0x201C: '"', 0x201D: '"', 0x200B: None,
                     0xAD: None, 0xFEFF: None})  # fmt: skip
    return re.sub(r"\s+", " ", s).strip()


def parse_html(raw: bytes) -> Extractor:
    p = Extractor()
    p.feed(raw.decode("utf-8", errors="replace"))
    p.close()
    p.flush()
    return p


SENT_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"(])")


def sentences(paras: list[str]) -> list[str]:
    out = []
    for p in paras:
        for s in SENT_SPLIT.split(p):
            s = s.strip()
            if (
                80 <= len(s) <= 400
                and len(s.split()) >= 12
                and s[0].isupper()
                and s.endswith(".")
                and not re.search(r"(Inc|Corp|Co|No|U\.S)\.$", s)
            ):
                out.append(s)
    return out


def doc_store_text(conn: psycopg.Connection, doc_id: int) -> tuple[list[str], str]:
    rows = fetch(conn, "SELECT text FROM chunks WHERE document_id = %s ORDER BY position", doc_id)
    chunks = [norm(r["text"]) for r in rows]
    bodies = [norm(r["text"].split("\n", 1)[1] if "\n" in r["text"] else "") for r in rows]
    return chunks, " ".join(bodies)


def filing_html(cik: int, accession: str, primary: str) -> bytes:
    return sec_get(
        f"https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace('-', '')}/{primary}"
    )


# ── B3 ─────────────────────────────────────────────────────────────────────────────

ITEMS = ("1", "1A", "7", "7A", "8")


def run_b3(conn: psycopg.Connection, docs: list[dict[str, Any]]) -> dict[str, Any]:
    items = fetch(
        conn,
        "SELECT document_id, item, count(*) AS chunks, sum(length(text)) AS chars, "
        "sum((chunk_type = 'table')::int) AS tables FROM chunks GROUP BY 1, 2",
    )
    per_doc: dict[int, dict[str, dict[str, int]]] = defaultdict(dict)
    for r in items:
        per_doc[r["document_id"]][r["item"]] = {
            "chunks": r["chunks"], "chars": int(r["chars"]), "tables": r["tables"]
        }  # fmt: skip
    results = []
    for d in docs:
        present = per_doc[d["id"]]
        item_ok = {i: i in present for i in ITEMS}
        item_detail = {i: present.get(i) for i in ITEMS}
        thin = [i for i in ITEMS if i in present and present[i]["chars"] < 200]

        page = parse_html(filing_html(d["cik"], d["accession"], d["primary"]))
        chunks, joined = doc_store_text(conn, d["id"])
        full = " ".join(page.paras)
        sents = [s for s in sentences(page.paras) if full.count(s) == 1]
        rng = random.Random(d["accession"])
        sample = []
        k = 5
        for i in range(k):
            region = sents[i * len(sents) // k : (i + 1) * len(sents) // k]
            if region:
                sample.append(rng.choice(region))

        def where(s: str, chunks: list[str] = chunks, joined: str = joined) -> str:
            if any(s in c for c in chunks):
                return "in_chunk"
            if s in joined:
                return "split_across_chunks"
            return "missing"

        checks = [{"sentence": s, "result": where(s)} for s in sample]
        found_all = Counter(where(s) for s in sents)
        misses = [s for s in sents if where(s) == "missing"]
        results.append({
            "ticker": d["ticker"], "fiscal_year": d["fiscal_year"], "accession": d["accession"],
            "items_ok": all(item_ok.values()), "items": item_ok, "item_detail": item_detail,
            "thin_items": thin,
            "sample": checks, "sample_found": sum(c["result"] == "in_chunk" for c in checks),
            "recall": {"sentences": len(sents), **found_all,
                       "pct_in_chunk": round(100 * found_all["in_chunk"] / max(len(sents), 1), 2)},
            "missing_examples": misses[:15],
        })  # fmt: skip
        print(f"  B3 {d['ticker']} FY{d['fiscal_year']}: items {'ok' if all(item_ok.values()) else item_ok} "
              f"sample {results[-1]['sample_found']}/{len(checks)} recall {results[-1]['recall']['pct_in_chunk']}%")  # fmt: skip
    return {
        "summary": {
            "filings": len(results),
            "companies": len({r["ticker"] for r in results}),
            "items_ok": sum(r["items_ok"] for r in results),
            "sample_sentences": sum(len(r["sample"]) for r in results),
            "sample_found": sum(r["sample_found"] for r in results),
            "sample_split": sum(c["result"] == "split_across_chunks" for r in results for c in r["sample"]),
            "recall_sentences": sum(r["recall"]["sentences"] for r in results),
            "recall_in_chunk": sum(r["recall"].get("in_chunk", 0) for r in results),
            "recall_split": sum(r["recall"].get("split_across_chunks", 0) for r in results),
            "recall_missing": sum(r["recall"].get("missing", 0) for r in results),
        },
        "filings": results,
    }  # fmt: skip


# ── B4 ─────────────────────────────────────────────────────────────────────────────

IS_HEADING = re.compile(
    r"(consolidated\s+)?statements?\s+of\s+(operations|income|earnings)(?!\s+and\s+comprehensive)"
    r"|income\s+statements?",
    re.I,
)
NUM = re.compile(r"\(?\s*\$?\s*\d[\d,]*(?:\.\d+)?\s*\)?%?|(?<![\w])[—–-](?![\w])")
UNIT = re.compile(r"in\s+(millions|thousands|billions)", re.I)


def _label(cells: list[str]) -> tuple[str, list[str]]:
    label, rest = "", []
    for i, c in enumerate(cells):
        if re.search(r"[A-Za-z]{2}", c):
            label, rest = c, cells[i + 1 :]
            break
    else:
        rest = cells
    nums = [
        re.sub(r"[\s$]", "", n).replace("–", "-").replace("—", "-")
        for n in NUM.findall(" ".join(rest))
    ]
    nums = [n for n in nums if n not in ("(", ")")]
    key = re.sub(r"[^a-z0-9]+", " ", norm(label).lower()).strip()
    return key, nums


def _years(rows: list[list[str]]) -> list[str]:
    for r in rows[:6]:
        ys = re.findall(r"\b(?:19|20)\d{2}\b", " ".join(r))
        if len(ys) >= 2:
            return ys
    return []


def find_income_statement(page: Extractor) -> Table | None:
    for t in page.tables:
        labels = [_label(r)[0] for r in t.rows]
        if not any(re.match(r"net (income|earnings|loss)", lab) for lab in labels):
            continue
        if not any("diluted" in lab for lab in labels) or len(t.rows) < 8:
            continue
        head = t.before[-400:] + " " + " ".join(" ".join(r) for r in t.rows[:3])
        if IS_HEADING.search(head):
            return t
    return None


def _md_rows(text: str) -> list[list[str]]:
    return [
        [c.strip() for c in line.strip().strip("|").split("|")]
        for line in text.splitlines()
        if line.startswith("|") and not re.fullmatch(r"\|(---\|)+", line.strip())
    ]


def run_b4(conn: psycopg.Connection, docs: list[dict[str, Any]]) -> dict[str, Any]:
    results = []
    for d in docs:
        page = parse_html(filing_html(d["cik"], d["accession"], d["primary"]))
        t = find_income_statement(page)
        res: dict[str, Any] = {"ticker": d["ticker"], "fiscal_year": d["fiscal_year"],
                               "accession": d["accession"], "found_in_html": t is not None}  # fmt: skip
        if t is None:
            results.append(res)
            continue
        orig = [(k, n) for k, n in (_label(r) for r in t.rows) if k and n]
        orig_years = _years(t.rows)
        m = UNIT.search(t.before[-400:] + " " + " ".join(" ".join(r) for r in t.rows[:4]))
        orig_unit = m.group(1).lower() if m else ""

        chunks = fetch(
            conn,
            "SELECT position, item, table_name, text FROM chunks WHERE document_id = %s "
            "AND chunk_type = 'table' ORDER BY position",
            d["id"],
        )
        parsed = [(c, [_label(r) for r in _md_rows(c["text"])]) for c in chunks]

        want = Counter((k, tuple(n)) for k, n in orig)

        def score(rows: list[tuple[str, list[str]]], want: Counter = want) -> int:
            have = Counter((k, tuple(n)) for k, n in rows)
            return sum(min(v, have[kn]) for kn, v in want.items())

        best = max(range(len(parsed)), key=lambda i: score(parsed[i][1]))
        # continuation pieces of the same table: neighbours with the same context header
        header = chunks[best]["text"].split("\n", 1)[0]
        group = [best]
        for step in (-1, 1):
            j = best + step
            while 0 <= j < len(chunks) and chunks[j]["text"].split("\n", 1)[0] == header \
                    and abs(chunks[j]["position"] - chunks[group[-1] if step > 0 else group[0]]["position"]) == 1:  # fmt: skip
                group = [*group, j] if step > 0 else [j, *group]
                j += step
        stored_rows = [r for i in group for r in parsed[i][1]]
        have = Counter((k, tuple(n)) for k, n in stored_rows)
        lost = []
        for (k, n), v in want.items():
            if have[(k, n)] < v:
                same_label = [list(nn) for kk, nn in stored_rows if kk == k]
                lost.append({"label": k, "values": list(n), "stored_with_same_label": same_label})
        stored_header = _md_rows(chunks[best]["text"])[:3]
        stored_years = _years(stored_header)
        stored_unit_m = UNIT.search(header)
        stored_unit = stored_unit_m.group(1).lower() if stored_unit_m else ""
        res.update({
            "html_rows_with_values": len(orig), "rows_found": len(orig) - sum(1 for _ in lost),
            "lost_rows": lost,
            "html_years": orig_years, "stored_years": stored_years,
            "years_ok": bool(orig_years) and orig_years[: len(stored_years)] == stored_years
                        and len(stored_years) == len(orig_years),
            "html_unit": orig_unit, "stored_unit": stored_unit, "unit_ok": orig_unit == stored_unit,
            "stored_items": sorted({chunks[i]["item"] for i in group}),
            "item_ok": {chunks[i]["item"] for i in group} == {"8"},
            "stored_chunk_positions": [chunks[i]["position"] for i in group],
            "stored_table_name": chunks[best]["table_name"], "stored_header": header,
        })  # fmt: skip
        results.append(res)
        print(f"  B4 {d['ticker']} FY{d['fiscal_year']}: rows {res['rows_found']}/{len(orig)} "
              f"years {res['years_ok']} unit {orig_unit}->{stored_unit} item {res['stored_items']}")  # fmt: skip
    return {
        "summary": {
            "filings": len(results),
            "found_in_html": sum(r["found_in_html"] for r in results),
            "rows": sum(r.get("html_rows_with_values", 0) for r in results),
            "rows_found": sum(r.get("rows_found", 0) for r in results),
            "years_ok": sum(bool(r.get("years_ok")) for r in results),
            "unit_ok": sum(bool(r.get("unit_ok")) for r in results),
            "item_ok": sum(bool(r.get("item_ok")) for r in results),
        },
        "filings": results,
        "continuation_headers": continuation_headers(conn),
    }


def _year_row(rows: list[list[str]]) -> bool:
    for r in rows[:4]:
        cells = [c for c in r if c]
        if len(cells) >= 2 and all(
            re.fullmatch(r"(fiscal\s*)?(19|20)\d{2}", c, re.I) for c in cells
        ):
            return True
    return False


def continuation_headers(conn: psycopg.Connection) -> dict[str, Any]:
    """B4-06: a table split into several chunks must repeat its year column header in every
    piece. Continuation = consecutive table chunks of one filing with the same context line
    and the same first table row."""
    rows = fetch(
        conn,
        "SELECT d.ticker, d.fiscal_year, c.document_id, c.position, c.chunk_type, c.item, "
        "c.table_name, c.text FROM chunks c JOIN documents d ON d.id = c.document_id "
        "WHERE d.kind = '10-K' ORDER BY c.document_id, c.position",
    )
    pieces, lost = 0, []
    for prev, cur in pairwise(rows):
        if not (
            prev["chunk_type"] == cur["chunk_type"] == "table"
            and prev["document_id"] == cur["document_id"]
            and prev["text"].split("\n", 1)[0] == cur["text"].split("\n", 1)[0]
        ):
            continue
        p, c = _md_rows(prev["text"]), _md_rows(cur["text"])
        if not p or not c or p[0] != c[0]:
            continue
        pieces += 1
        if _year_row(p) and not _year_row(c):
            lost.append(
                {k: cur[k] for k in ("ticker", "fiscal_year", "position", "item", "table_name")}
            )
    return {
        "continuation_pieces": pieces,
        "year_header_missing": len(lost),
        "filings_affected": len({(x["ticker"], x["fiscal_year"]) for x in lost}),
        "examples": lost,
    }


# ── main ───────────────────────────────────────────────────────────────────────────


def load_docs(conn: psycopg.Connection) -> list[dict[str, Any]]:
    docs = fetch(
        conn,
        "SELECT d.id, d.ticker, d.fiscal_year, d.accession, c.cik FROM documents d "
        "JOIN companies c USING (ticker) WHERE d.kind = '10-K' ORDER BY d.ticker, d.fiscal_year",
    )
    by_cik: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for d in docs:
        by_cik[d["cik"]].append(d)
    for cik, ds in by_cik.items():
        _, by_acc = submissions(cik, {d["accession"] for d in ds})
        for d in ds:  # primary document from the SEC, not from FinRAG's source_url
            d["primary"] = by_acc[d["accession"]]["primaryDocument"]
    return docs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--only", default="b1,b2,b3,b4", help="comma list of b1,b2,b3,b4")
    args = ap.parse_args()
    only = set(args.only.lower().split(","))
    conn = db()
    out: dict[str, Any] = json.loads(OUT.read_text()) if OUT.exists() else {}
    out["generated"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    out["fiscal_calendar"] = {t: c[0] for t, c in CALENDAR.items()}
    out["alias_mapping"] = {
        m: {"tags": list(a[0]), "unit": a[1], "instant": a[2]} for m, a in ALIASES.items()
    }
    out["alias_mapping_source"] = "app/edgar/facts.py:30-68 (METRICS)"
    if only & {"b1", "b2"}:
        out.update(run_b1_b2(conn))
        print("B1", json.dumps(out["b1"]["summary"], indent=1))
        print("B2", json.dumps(out["b2"]["summary"], indent=1))
    docs = load_docs(conn) if only & {"b3", "b4"} else []
    if "b3" in only:
        out["b3"] = run_b3(conn, docs)
        print("B3", json.dumps(out["b3"]["summary"], indent=1))
    if "b4" in only:
        latest = {d["ticker"]: d for d in docs}  # docs are sorted by FY: last one wins
        out["b4"] = run_b4(conn, list(latest.values()))
        print("B4", json.dumps(out["b4"]["summary"], indent=1))
    out["sec_requests"] = dict(stats)
    RESULTS.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=str))
    print(
        f"wrote {OUT.relative_to(ROOT)} · SEC requests {stats['requests']}, cache hits {stats['cache_hits']}"
    )


if __name__ == "__main__":
    main()
