"""
QA Phase D2/D3/D5: independent audit of every number in FinRAG's answers.

For each answer captured by ``evals/phase_d_run.py`` this script extracts every figure (with
``app.pipeline.verify.extract_figures``, used for *extraction only*) and checks it against
sources FinRAG did not produce:

  1. SEC companyfacts, fetched straight from data.sec.gov by the helpers in
     ``evals/golden_audit.py`` (cached in evals/results/sec_cache/): every us-gaap / dei concept,
     every annual (350-380 day) duration and every instant, every fiscal year; fiscal year =
     calendar year of the period end (true for all 9 indexed companies, cross-checked against
     each company's own 10-K period ends). Per-share figures and share counts are also accepted
     restated for a later stock split, with split ratios read from the SEC data itself (the same
     period reported pre- and post-split).
  2. The text of the passages the answer cites (and, recorded separately, the other passages the
     model saw), parsed here at their stated unit. The "SEC XBRL financial data" passage is NOT
     used: it is built from FinRAG's own database.
  3. Percentages recomputed here from SEC values (growth, CAGR, margins / shares of revenue,
     tax rate, percentage-point differences) or from cells of the cited tables.

Each figure gets one label:
    ok_exact · ok_rounded · bad_period · bad_scale · bad_value · bad_unsourced · non_financial
plus the verifier's own status (verified / computed / given / unverified), so the cross-tab
verifier × audit shows whether the "verified" badge is honest. Labels that the heuristics can't
settle are marked ``review``; every bad_* and review row is meant to be read by a person, and
``evals/phase_d_overrides.json`` records the human verdicts (applied on the next run).

    cd backend
    PYTHONPATH=. uv run python evals/fact_audit.py evals/results/phase_d/d1_golden.json [more…]

Writes evals/results/phase_d/fact_audit.json and fact_audit.md.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import re
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import ClassVar

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import golden_audit as ga  # noqa: E402  (independent SEC fetcher, no app imports)

from app.pipeline.verify import extract_figures  # noqa: E402  (extraction only)

OUT = HERE / "results" / "phase_d"
OVERRIDES = HERE / "phase_d_overrides.json"
GOOD = {"ok_exact", "ok_rounded"}
BAD = {"bad_period", "bad_scale", "bad_value", "bad_unsourced"}
LABEL_TEXT = {
    "ok_exact": "✅ exact",
    "ok_rounded": "✅ rounded correctly",
    "bad_period": "❌ wrong period",
    "bad_scale": "❌ wrong scale",
    "bad_value": "❌ wrong value",
    "bad_unsourced": "❌ not in any source",
    "non_financial": "⚪ not a financial figure",
}

# ── company names (own list, not the app's) ─────────────────────────────────
NAMES = {
    "AAPL": ("apple",),
    "MSFT": ("microsoft",),
    "NVDA": ("nvidia",),
    "TSLA": ("tesla",),
    "META": ("meta", "facebook"),
    "GOOGL": ("alphabet", "google"),
    "AMZN": ("amazon", "aws"),
    "ADBE": ("adobe",),
    "NFLX": ("netflix",),
}
NAME_RE = re.compile(
    r"\b(" + "|".join(n for ns in NAMES.values() for n in ns) + r")(?:'s|’s)?\b", re.I
)
TICKER_OF = {n: t for t, ns in NAMES.items() for n in ns}

# ── line items: answer wording → regex over us-gaap concept names ───────────
METRIC_CONCEPTS = {
    "revenue": r"^(Revenues|RevenueFromContractWithCustomer\w*|SalesRevenue\w*)$",
    "netinc": r"^(NetIncomeLoss|NetIncomeLossAvailableToCommonStockholders\w*|ProfitLoss)$",
    "opinc": r"^OperatingIncomeLoss$",
    "gross": r"^GrossProfit$",
    "rd": r"ResearchAndDevelopment|TechnologyAnd",
    "eps": r"^(EarningsPerShare\w*|IncomeLossFromContinuingOperationsPer\w*Share)$",
    "shares": r"(WeightedAverage\w*Shares\w*|SharesOutstanding|EntityCommonStockSharesOutstanding)",
    "cost": r"^(CostOfRevenue|CostOfGoodsAndServicesSold|CostOfGoodsSold\w*|CostOfServices\w*)$",
    "opex": r"^(OperatingExpenses|CostsAndExpenses)$",
    "sga": r"(SellingGeneralAndAdministrative|GeneralAndAdministrative|SellingAndMarketing|MarketingExpense)",
    "ocf": r"^NetCashProvidedByUsedInOperatingActivities\w*$",
    "capex": r"^PaymentsToAcquire(PropertyPlantAndEquipment|ProductiveAssets)\w*$",
    "fcf": r"^FreeCashFlow$",
    "cash": r"^Cash(AndCashEquivalentsAtCarryingValue|CashEquivalentsRestrictedCash\w*)$",
    "assets": r"^Assets$",
    "liabilities": r"^Liabilities$",
    "equity": r"^StockholdersEquity\w*$",
    "debt": r"^(LongTermDebt\w*|DebtInstrumentCarryingAmount)$",
    "tax": r"^IncomeTaxExpenseBenefit$",
    "pretax": r"^IncomeLossFromContinuingOperationsBeforeIncomeTaxes\w*$",
    "buyback": r"^PaymentsForRepurchaseOfCommonStock$",
    "dividends": r"^(PaymentsOfDividends\w*|CommonStockDividendsPerShare\w*)$",
}
METRIC_WORDS = {
    "revenue": ["total net sales", "net sales", "total revenues", "total revenue", "revenues",
                "revenue", "sales", "top line"],
    "netinc": ["net income", "net loss", "net earnings", "net profit", "earnings", "profit"],
    "opinc": ["operating income", "operating loss", "income from operations",
              "loss from operations", "operating profit"],
    "gross": ["gross profit", "gross margin"],
    "rd": ["research and development", "research & development", "r&d",
           "technology and development", "technology and infrastructure"],
    "eps": ["earnings per share", "per diluted share", "per share", "eps"],
    "shares": ["shares outstanding", "weighted-average shares", "diluted shares", "shares"],
    "cost": ["cost of revenue", "cost of revenues", "cost of sales", "cost of goods sold"],
    "opex": ["total operating expenses", "operating expenses", "costs and expenses"],
    "sga": ["selling, general and administrative", "general and administrative",
            "sales and marketing", "marketing", "sg&a"],
    "ocf": ["operating cash flow", "cash from operations", "operating activities"],
    "capex": ["capital expenditures", "capital expenditure", "capex",
              "purchases of property and equipment"],
    "fcf": ["free cash flow"],
    "cash": ["cash and cash equivalents", "cash"],
    "assets": ["total assets"],
    "liabilities": ["total liabilities"],
    "equity": ["stockholders' equity", "shareholders' equity", "stockholders’ equity"],
    "debt": ["long-term debt", "term debt"],
    "tax": ["provision for income taxes", "income tax", "tax"],
    "pretax": ["income before income taxes", "income before provision", "pretax", "pre-tax"],
    "buyback": ["repurchase", "buyback"],
    "dividends": ["dividend"],
}  # fmt: skip
_WORDS = sorted(((w, m) for m, ws in METRIC_WORDS.items() for w in ws), key=lambda x: -len(x[0]))
WORD_RE = re.compile(
    r"(?<![\w&])(" + "|".join(re.escape(w) for w, _ in _WORDS) + r")(?![\w&])", re.I
)
METRIC_OF_WORD = {w: m for w, m in _WORDS}
CONCEPT_RE = {m: re.compile(p) for m, p in METRIC_CONCEPTS.items()}
YEAR_RE = re.compile(
    r"\b(?:FY\s?'?(\d{2})\b|(?:FY\s?|fiscal(?:\s+year)?\s+)?((?:19|20)\d{2})\b)", re.I
)
ATTACHED_YEAR = re.compile(
    r"^\s*\)?,?\s*(?:\(|\bin\b|\bfor\b|\bduring\b|\bof\b)?\s*(?:the\s+)?(?:full\s+)?"
    r"(?:(?:fiscal(?:\s+year)?\s+|FY\s?|calendar(?:\s+year)?\s+)?((?:19|20)\d{2})\b|FY\s?'?(\d{2})\b)",
    re.I,
)
COMPARE_RE = re.compile(r"\b(from|compared|versus|vs\.?|prior|previous|up from|down from)\b", re.I)
LEAK_RE = re.compile(
    r"\b(correction|corrected|earlier answer|previous answer|prior answer|earlier draft|"
    r"previous draft|removed|revised answer|i dropped|i have removed|i've removed)\b",
    re.I,
)


def concept_metric(concept: str) -> set[str]:
    return {m for m, rx in CONCEPT_RE.items() if rx.search(concept)}


def years_in(text: str) -> set[int]:
    out = set()
    for m in YEAR_RE.finditer(text):
        out.add(2000 + int(m.group(1)) if m.group(1) else int(m.group(2)))
    return out


def metrics_in(text: str) -> list[str]:
    found = []
    for m in WORD_RE.finditer(text):
        w = m.group(1).lower()
        # "earnings per share" is EPS, not net income; "gross margin" % is a ratio, handled later
        if w == "earnings" and re.match(r"\s+per\b", text[m.end() :], re.I):
            continue
        found.append(METRIC_OF_WORD[w])
    return found


# ── SEC index ───────────────────────────────────────────────────────────────


@dataclass
class Fact:
    ticker: str
    concept: str
    unit: str
    fy: int
    value: float
    instant: bool
    split_adjusted: float = 1.0  # >1: value restated for later splits by this factor

    @property
    def metrics(self) -> set[str]:
        return concept_metric(self.concept)


class SecIndex:
    def __init__(self) -> None:
        sec = ga.Sec(False)
        tj = sec.get_json("https://www.sec.gov/files/company_tickers.json", "company_tickers.json")
        cik = {r["ticker"]: int(r["cik_str"]) for r in tj.values()}
        self.facts: dict[str, list[Fact]] = {}
        self.fy_end: dict[str, dict[int, str]] = {}
        self.fy_check: dict[str, list[str]] = {}
        self.splits: dict[str, list[tuple[str, float]]] = {}
        for t in ga.TICKERS:
            c = cik[t]
            data = sec.get_json(
                f"https://data.sec.gov/api/xbrl/companyfacts/CIK{c:010d}.json",
                f"companyfacts_CIK{c:010d}.json",
            )
            subs = sec.get_json(
                f"https://data.sec.gov/submissions/CIK{c:010d}.json",
                f"submissions_CIK{c:010d}.json",
            )
            subs["older"] = []
            company = ga.Company(t, c, data, subs, sec)
            self.fy_end[t] = company.fy_end
            self.facts[t] = self._index(t, data)
            for (et, _metric), local in ga.EXTENSIONS.items():
                if et != t:
                    continue
                for fy, accn in company.fy_accn.items():
                    if fy < 2023:
                        continue
                    for y in (fy, fy - 1, fy - 2):
                        if y not in company.fy_end:
                            continue
                        v = company.instance_value(accn, local, y) if y == fy else None
                        if v is None and y != fy:
                            v = self._instance_prior(company, accn, local, y)
                        if v is not None:
                            self.facts[t].append(Fact(t, local, "USD", y, float(v), False))
            # cross-check: own-10-K fiscal-year label == calendar year of its period end
            self.fy_check[t] = [
                f"FY{fy} ends {end}" for fy, end in company.fy_end.items() if int(end[:4]) != fy
            ]
        self._derive()

    @staticmethod
    def _instance_prior(company: ga.Company, accn: str, local: str, fy: int) -> int | None:
        """A comparative year's value from a later 10-K's instance document."""
        saved = company.fy_end.get(fy)
        try:
            return company.instance_value(accn, local, fy)
        finally:
            if saved is not None:
                company.fy_end[fy] = saved

    def _index(self, t: str, data: dict) -> list[Fact]:
        seen: set[tuple] = set()
        out: list[Fact] = []
        eps_by_end: dict[str, set[float]] = defaultdict(set)
        for tax in ("us-gaap", "dei"):
            for concept, node in data["facts"].get(tax, {}).items():
                for unit, entries in node.get("units", {}).items():
                    if unit not in ("USD", "USD/shares", "shares"):
                        continue
                    for e in entries:
                        if (
                            e.get("form") not in ("10-K", "10-K/A", "10-Q", "10-Q/A")
                            and tax != "dei"
                        ):
                            continue
                        start, end = e.get("start"), e["end"]
                        if start:
                            d = ga.days(start, end)
                            if not 350 <= d <= 380:
                                continue
                        fy = int(end[:4])
                        key = (concept, unit, fy, float(e["val"]), start is None)
                        if key in seen:
                            continue
                        seen.add(key)
                        out.append(Fact(t, concept, unit, fy, float(e["val"]), start is None))
                        if concept == "EarningsPerShareDiluted" and start:
                            eps_by_end[end].add(float(e["val"]))
        # split ratios: one period reported with two values whose ratio is a whole number ≥ 2
        splits: set[float] = set()
        for vals in eps_by_end.values():
            for a, b in itertools.combinations(sorted(vals), 2):
                if a > 0 and b / a >= 1.9 and abs(b / a - round(b / a)) < 0.03 * (b / a):
                    splits.add(float(round(b / a)))
        self.splits[t] = sorted((("observed", s) for s in splits), key=lambda x: x[1])
        factors = {1.0}
        for r in range(1, len(splits) + 1):
            for combo in itertools.combinations(sorted(splits), r):
                factors.add(math.prod(combo))
        extra = []
        for f in out:
            if f.unit in ("USD/shares", "shares"):
                for k in factors - {1.0}:
                    v = f.value / k if f.unit == "USD/shares" else f.value * k
                    extra.append(Fact(t, f.concept, f.unit, f.fy, v, f.instant, k))
        return out + extra

    def _derive(self) -> None:
        """Free cash flow = operating cash flow − capex (the app's definition, recomputed)."""
        for t, facts in self.facts.items():
            ocf = {
                f.fy: f.value
                for f in facts
                if f.concept == "NetCashProvidedByUsedInOperatingActivities"
                and f.split_adjusted == 1
            }
            capex = {
                f.fy: f.value
                for f in facts
                if CONCEPT_RE["capex"].search(f.concept) and f.split_adjusted == 1
            }
            for fy in ocf.keys() & capex.keys():
                facts.append(Fact(t, "FreeCashFlow", "USD", fy, ocf[fy] - capex[fy], False))

    # values of one metric for a company and year (headline concept first)
    def metric_values(self, t: str, metric: str, fy: int) -> list[Fact]:
        return [
            f for f in self.facts.get(t, [])
            if f.fy == fy and metric in f.metrics and f.split_adjusted == 1
        ]  # fmt: skip

    PREFERRED: ClassVar[dict[str, str | None]] = {
        "netinc": "NetIncomeLoss",
        "revenue": None,
        "opinc": "OperatingIncomeLoss",
    }

    def headline(self, t: str, metric: str, fy: int) -> float | None:
        vals = self.metric_values(t, metric, fy)
        if not vals:
            return None
        pref = self.PREFERRED.get(metric)
        own = [f.value for f in vals if pref and f.concept == pref]
        if own:
            return Counter(own).most_common(1)[0][0]
        # most common value among the metric's concepts (restatements are rare, Phase A)
        return Counter(f.value for f in vals).most_common(1)[0][0]

    def values(self, t: str, metric: str, fy: int) -> list[float]:
        """Distinct values reported for a metric (all its concepts), headline first."""
        h = self.headline(t, metric, fy)
        rest = sorted({f.value for f in self.metric_values(t, metric, fy)} - {h})
        return ([h] if h is not None else []) + rest[:5]

    def differences(self, tickers: list[str]) -> list[tuple[float, str]]:
        """Year-over-year and company-vs-company differences of headline line items."""
        out = []
        for t in tickers:
            for m in PCT_METRICS:
                ser = {y: self.values(t, m, y) for y in range(2005, 2027)}
                ser = {y: v for y, v in ser.items() if v}
                for a, b in itertools.combinations(sorted(ser), 2):
                    if b - a <= 5:
                        for va in ser[a]:
                            for vb in ser[b]:
                                out.append((vb - va, f"{t} {m} FY{b}−FY{a}"))
        for t1, t2 in itertools.combinations(tickers, 2):
            for m in PCT_METRICS:
                for y in range(2015, 2027):
                    for v1 in self.values(t1, m, y)[:2]:
                        for v2 in self.values(t2, m, y)[:2]:
                            out.append((v1 - v2, f"{t1}−{t2} {m} FY{y}"))
                    # different fiscal years for differently-ending companies
                    for y2 in (y - 1, y + 1):
                        for v1 in self.values(t1, m, y)[:1]:
                            for v2 in self.values(t2, m, y2)[:1]:
                                out.append((v1 - v2, f"{t1} FY{y}−{t2} FY{y2} {m}"))
        return out


# ── derived percentages from SEC ────────────────────────────────────────────

RATIO_DEN = {"revenue"}
PCT_METRICS = ["revenue", "netinc", "opinc", "gross", "rd", "cost", "opex", "sga", "ocf",
               "capex", "fcf", "eps", "assets", "liabilities", "equity", "cash", "tax", "pretax",
               "shares", "debt", "buyback"]  # fmt: skip


@dataclass
class Derived:
    kind: str  # growth | cagr | ratio | pp
    metric: str
    den: str | None
    ticker: str
    years: tuple[int, ...]
    value: float
    other_ticker: str | None = None


def derive_percents(sec: SecIndex, tickers: list[str]) -> list[Derived]:
    out: list[Derived] = []
    ratio_by: dict[tuple[str, str, str], dict[int, float]] = defaultdict(dict)
    for t in tickers:
        heads: dict[str, dict[int, float]] = defaultdict(dict)
        alts: dict[str, dict[int, list[float]]] = defaultdict(dict)
        for m in PCT_METRICS:
            for fy in range(2005, 2027):
                vs = sec.values(t, m, fy)
                if vs:
                    heads[m][fy] = vs[0]
                    alts[m][fy] = vs
        # split-adjusted EPS series: the most recent value reported for each fiscal year
        for m, series in heads.items():
            ys = sorted(series)
            for a, b in itertools.combinations(ys, 2):
                if b - a > 10 or series[a] == 0:
                    continue
                for va in alts[m][a][:3]:
                    for vb in alts[m][b][:3]:
                        if va:
                            out.append(
                                Derived("growth", m, None, t, (a, b), (vb - va) / abs(va) * 100)
                            )
                if b - a >= 2 and series[a] > 0 and series[b] > 0:
                    c = ((series[b] / series[a]) ** (1 / (b - a)) - 1) * 100
                    out.append(Derived("cagr", m, None, t, (a, b), c))
        for m in PCT_METRICS:
            for den in ("revenue", "pretax", "assets", "ocf"):
                if m == den:
                    continue
                for fy, v in heads[m].items():
                    d = heads[den].get(fy)
                    if d:
                        r = v / d * 100
                        ratio_by[(t, m, den)][fy] = r
                        for vv in alts[m][fy][:3]:
                            for dd in alts[den].get(fy, [])[:3]:
                                if dd:
                                    out.append(Derived("ratio", m, den, t, (fy,), vv / dd * 100))
        for (tt, m, den), series in list(ratio_by.items()):
            if tt != t:
                continue
            for a, b in itertools.combinations(sorted(series), 2):
                if b - a <= 10:
                    out.append(Derived("pp", m, den, t, (a, b), series[b] - series[a]))
    # pp gaps between companies, same year
    for (t1, m, den), s1 in ratio_by.items():
        for (t2, m2, den2), s2 in ratio_by.items():
            if t1 < t2 and m == m2 and den == den2:
                for fy in s1.keys() & s2.keys():
                    out.append(Derived("pp", m, den, t1, (fy,), s1[fy] - s2[fy], t2))
    # relative gaps between companies ("Alphabet's R&D was 12.4% higher than Meta's")
    for t1, t2 in itertools.permutations(tickers, 2):
        for m in PCT_METRICS:
            for fy in range(2010, 2027):
                for y2 in (fy - 1, fy, fy + 1):
                    a, b = sec.headline(t1, m, fy), sec.headline(t2, m, y2)
                    if a and b:
                        out.append(Derived("growth", m, None, t1, (fy, y2), (a / b - 1) * 100, t2))
                        out.append(Derived("ratio", m, m, t1, (fy, y2), a / b * 100, t2))
    # growth of EPS on a split-adjusted basis (any reported value pair across splits)
    for t in tickers:
        eps = defaultdict(set)
        for f in sec.facts.get(t, []):
            if f.concept == "EarningsPerShareDiluted":
                eps[f.fy].add(f.value)
        for a, b in itertools.combinations(sorted(eps), 2):
            if b - a > 10:
                continue
            for va in eps[a]:
                for vb in eps[b]:
                    if va:
                        out.append(
                            Derived("growth", "eps", None, t, (a, b), (vb - va) / abs(va) * 100)
                        )
    return out


# ── passages (parsed here, at their stated unit) ────────────────────────────

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
P_NUM = re.compile(
    rf"(?P<neg>\()?(?P<minus>[-−])?\s*(?P<dollar>\$\s?)?(?P<num>{_NUM})\s?"
    r"(?P<scale>thousand|million|billion|trillion)?\s?(?P<pct>%|percent\b|percentage points?)?",
    re.I,
)
SCALE = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
UNIT_HINT = re.compile(r"in (thousands|millions|billions)", re.I)


@dataclass
class PNum:
    chunk_id: str
    kind: str  # amount | percent | pp
    values: list[float]  # candidate absolute values (as printed; × unit)
    negative: bool
    year: int | None
    label: str


def passage_numbers(chunk: dict) -> list[PNum]:
    text = chunk.get("text") or ""
    lines = text.split("\n")
    head = "\n".join(ln for ln in lines[:4] if not ln.lstrip().startswith("|"))
    unit_m = UNIT_HINT.search(head)
    unit = SCALE[unit_m.group(1).lower()[:-1]] if unit_m else None
    out: list[PNum] = []
    header_years: dict[int, int] = {}
    in_table = False
    data_started = False
    for ln in lines:
        if not ln.lstrip().startswith("|"):
            in_table, data_started, header_years = False, False, {}
            for m in P_NUM.finditer(ln):
                out.extend(_pnum(m, chunk["chunk_id"], None, "", ln, unit, prose=True))
            continue
        if re.fullmatch(r"[\s|:\-]+", ln):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if not in_table:
            in_table = True
        yearish = [
            bool(re.search(r"\b(19|20)\d{2}\b", c)) and not re.search(r"\d,\d{3}|\$", c)
            for c in cells
        ]
        if (
            not data_started
            and any(yearish)
            and not any(
                re.search(r"\d", c) and not y for c, y in zip(cells[1:], yearish[1:], strict=False)
            )
        ):
            for i, c in enumerate(cells):
                if yearish[i]:
                    header_years[i] = int(re.findall(r"\b((?:19|20)\d{2})\b", c)[-1])
            continue
        data_started = True
        label = cells[0]
        pct_row = "%" in label or "percent" in label.lower()
        for i, c in enumerate(cells[1:], start=1):
            for m in P_NUM.finditer(c):
                out.extend(
                    _pnum(
                        m, chunk["chunk_id"], header_years.get(i), label, c, unit, pct_row=pct_row
                    )
                )
    return out


def _pnum(m, cid, year, label, ctx, unit, prose=False, pct_row=False) -> list[PNum]:
    num = m.group("num")
    if not num or (re.match(r"^(19|20)\d{2}$", num) and not (m.group("dollar") or m.group("pct"))):
        return []
    raw = float(num.replace(",", ""))
    neg = bool(m.group("neg") or m.group("minus"))
    if m.group("pct") or pct_row:
        kind = "pp" if (m.group("pct") or "").lower().startswith("percentage") else "percent"
        return [PNum(cid, kind, [raw], neg, year, label)]
    vals = [raw]
    if m.group("scale"):
        vals = [raw * SCALE[m.group("scale").lower()]]
    elif not prose and unit and ("," in num or raw >= 1):
        vals = [raw, raw * unit]
    if not (m.group("dollar") or m.group("scale") or "," in num or "." in num or not prose):
        return []
    return [PNum(cid, "amount", vals, neg, year, label)]


def passage_derived(nums: list[PNum]) -> list[tuple[float, str, PNum]]:
    """Growth between cells of one table row (by column year) and row ÷ 'total'/revenue row."""
    out = []
    rows: dict[tuple[str, str], list[PNum]] = defaultdict(list)
    for n in nums:
        if n.kind == "amount" and n.label and n.year:
            rows[(n.chunk_id, n.label)].append(n)
    for (_cid, _label), cells in rows.items():
        by_year = {}
        for c in cells:
            by_year.setdefault(c.year, -c.values[0] if c.negative else c.values[0])
        for a, b in itertools.combinations(sorted(by_year), 2):
            if by_year[a]:
                out.append(
                    (
                        (by_year[b] - by_year[a]) / abs(by_year[a]) * 100,
                        f"growth {a}->{b}",
                        cells[0],
                    )
                )
    totals = {k: v for k, v in rows.items() if re.search(r"total|revenue|net sales", k[1], re.I)}
    for (cid, label), cells in rows.items():
        for (tcid, tlabel), tcells in totals.items():
            if tcid != cid or tlabel == label:
                continue
            tby = {c.year: c.values[0] for c in tcells}
            for c in cells:
                d = tby.get(c.year)
                if d:
                    out.append((c.values[0] / d * 100, f"share of {tlabel} {c.year}", c))
    return out


# ── answer parsing ──────────────────────────────────────────────────────────

MARKER_RE = re.compile(r"\[\d+(?:\]\[\d+)*\]")


def clean_with_map(text: str) -> tuple[str, list[int]]:
    """The text extract_figures sees (citation markers → ' ') and cleaned → original offsets."""
    out, idx, pos = [], [], 0
    for m in MARKER_RE.finditer(text):
        out.append(text[pos : m.start()])
        idx.extend(range(pos, m.start()))
        out.append(" ")
        idx.append(m.start())
        pos = m.end()
    out.append(text[pos:])
    idx.extend(range(pos, len(text)))
    idx.append(len(text))
    return "".join(out), idx


def sentence_bounds(text: str, pos: int) -> tuple[int, int]:
    starts = [text.rfind(s, 0, pos) for s in (". ", "! ", "? ", "\n")]
    s = max(starts)
    s = s + 1 if s >= 0 else 0
    ends = [e for e in (text.find(x, pos) for x in (". ", "\n")) if e >= 0]
    return s, (min(ends) if ends else len(text))


def markers_for(original: str, opos: int) -> list[int]:
    """Citation numbers attached to the text block that contains original offset `opos`."""
    m = MARKER_RE.search(original, opos)
    if not m:
        return []
    between = original[opos : m.start()]
    if "\n" in between.strip("\n") and between.count("\n") > 1:
        return []
    if len(between) > 400:
        return []
    return [int(x) for x in re.findall(r"\d+", m.group(0))]


def table_context(text: str, pos: int) -> tuple[set[int], str] | None:
    """For a figure inside a markdown table row: (years of its column header, row label)."""
    ls = text.rfind("\n", 0, pos) + 1
    le = text.find("\n", pos)
    line = text[ls : le if le >= 0 else len(text)]
    if not line.lstrip().startswith("|"):
        return None
    col = line[: pos - ls].count("|") - 1
    lines = text[:ls].split("\n")
    header = None
    for prev in reversed(lines):
        if not prev.lstrip().startswith("|"):
            break
        if re.fullmatch(r"[\s|:\-]+", prev):
            continue
        header = prev
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    hcells = [c.strip() for c in header.strip().strip("|").split("|")] if header else []
    years = years_in(hcells[col]) if 0 <= col < len(hcells) else set()
    label = cells[0] if cells else ""
    return years, label + " " + (hcells[col] if 0 <= col < len(hcells) else "")


@dataclass
class Audited:
    fid: str
    source_file: str
    case_id: str
    run: int
    turn: int
    shown: bool  # False when the answer was withheld (the draft is audited)
    text: str
    kind: str
    value: float
    tolerance: float
    verifier: str
    sentence: str
    companies: list[str]
    years: list[int]
    metrics: list[str]
    cited: list[int]
    label: str = ""
    evidence: str = ""
    review: bool = False
    alt: list[str] = field(default_factory=list)
    d5: dict | None = None
    override: str | None = None
    tickers: list[str] = field(default_factory=list)
    qmetrics: list[str] = field(default_factory=list)
    qyears: list[int] = field(default_factory=list)


def close(a: float, b: float, tol: float) -> bool:
    return abs(abs(a) - abs(b)) <= tol + 1e-9 * max(1.0, abs(b))


def exactness(fig_value: float, tol: float, true_value: float, kind: str) -> str:
    if kind == "amount":
        return (
            "ok_exact"
            if abs(abs(true_value) - fig_value) <= max(0.5, abs(true_value) * 1e-9)
            else "ok_rounded"
        )
    return "ok_exact" if abs(abs(true_value) - fig_value) <= 0.005 + 1e-9 else "ok_rounded"


class Auditor:
    def __init__(self, sec: SecIndex) -> None:
        self.sec = sec
        self._derived: dict[tuple[str, ...], list[Derived]] = {}
        self._diffs: dict[tuple[str, ...], list[tuple[float, str]]] = {}

    def diffs(self, tickers: list[str]) -> list[tuple[float, str]]:
        key = tuple(sorted(tickers))
        if key not in self._diffs:
            self._diffs[key] = self.sec.differences(list(key))
        return self._diffs[key]

    def derived(self, tickers: list[str]) -> list[Derived]:
        key = tuple(sorted(tickers))
        if key not in self._derived:
            self._derived[key] = derive_percents(self.sec, list(key))
        return self._derived[key]

    def audit_answer(self, *, answer: str, question: str, ver_figs: list[dict], chunks: list[dict],
                     citations: list[dict], tickers: list[str], plan_years: list[int],
                     meta: dict) -> list[Audited]:  # fmt: skip
        cleaned, cmap = clean_with_map(answer)
        figs = extract_figures(answer)
        cid_of_n = {c["n"]: c["chunk_id"] for c in citations}
        by_id = {c["chunk_id"]: c for c in chunks}
        nonxbrl = [c for c in chunks if c.get("chunk_type") != "xbrl"]
        all_nums = {c["chunk_id"]: passage_numbers(c) for c in nonxbrl}
        q_figs = extract_figures(question)
        rows: list[Audited] = []
        prev_end = 0
        for i, f in enumerate(figs):
            vf = ver_figs[i] if i < len(ver_figs) and ver_figs[i]["text"] == f.text else None
            if vf is None:
                vf = next((v for v in ver_figs if v["text"] == f.text), {"status": "n/a"})
            s0, s1 = sentence_bounds(cleaned, f.start)
            sentence = cleaned[s0:s1].strip()
            clause = cleaned[max(s0, prev_end) : f.start]
            after = re.split(r"(?<=[.!?])\s|\n", cleaned[f.end : f.end + 50], maxsplit=1)[0]
            prev_end = f.end
            tctx = table_context(cleaned, f.start)
            # companies
            named = {TICKER_OF[m.group(1).lower()] for m in NAME_RE.finditer(clause)} or {
                TICKER_OF[m.group(1).lower()] for m in NAME_RE.finditer(cleaned[s0 : f.start])
            }
            if tctx and not named:
                named = {TICKER_OF[m.group(1).lower()] for m in NAME_RE.finditer(tctx[1])}
            comps = sorted(named & set(tickers)) or sorted(named) or list(tickers)
            # years
            att = ATTACHED_YEAR.match(after)
            if tctx and tctx[0]:
                yrs = tctx[0]
            elif att:
                yrs = {int(att.group(1)) if att.group(1) else 2000 + int(att.group(2))}
            elif years_in(clause):
                yrs = years_in(clause)
            elif not COMPARE_RE.search(clause):
                yrs = years_in(cleaned[s0 : f.start]) or years_in(sentence)
            else:
                yrs = set()
            # metric words: in the clause (closest last), the table row label, or right after
            mets = metrics_in(clause)
            if tctx:
                mets = metrics_in(tctx[1]) + mets
            if re.match(r"^\s*(?:in|of|on|for)\s+(?:the\s+|its\s+)?", after):
                mets += metrics_in(after[:40])
            if not mets:
                mets = metrics_in(cleaned[s0 : f.start]) or (
                    metrics_in(after[:40]) if f.kind == "amount" else []
                )
            opos = cmap[min(f.end, len(cmap) - 1)]
            cited = markers_for(answer, opos)
            row = Audited(
                fid=f"{meta['file']}:{meta['case']}:r{meta['run']}:t{meta['turn']}:{i}",
                source_file=meta["file"], case_id=meta["case"], run=meta["run"], turn=meta["turn"],
                shown=meta["shown"], text=f.text, kind=f.kind, value=f.value, tolerance=f.tolerance,
                verifier=vf.get("status", "n/a"), sentence=sentence[:400], companies=comps,
                years=sorted(yrs), metrics=list(dict.fromkeys(mets)), cited=cited,
                tickers=list(tickers), qmetrics=sorted(set(metrics_in(question))),
                qyears=sorted(years_in(question) | set(plan_years)),
            )  # fmt: skip
            cited_ids = [cid_of_n[n] for n in cited if n in cid_of_n]
            cited_nums = [n for cid in cited_ids if cid in all_nums for n in all_nums[cid]]
            other_nums = [n for cid, ns in all_nums.items() if cid not in cited_ids for n in ns]
            echo = any(
                q.kind == f.kind and close(q.value, f.value, max(q.tolerance, f.tolerance))
                for q in q_figs
            )
            if f.kind == "amount":
                self._amount(row, f, cited_nums, other_nums)
            else:
                self._percent(row, f, cited_nums, other_nums, plan_years)
            if echo and re.search(
                r"\b(not|n't|no|false|incorrect|isn't|wasn't|did not)\b", sentence, re.I
            ):
                row.label, row.review = "non_financial", False
                row.evidence = "the user's premise, quoted and rejected (not presented as a fact)"
            elif echo and row.label in BAD:
                row.label, row.review = "bad_unsourced", True
                row.evidence = "figure repeated from the question; " + row.evidence
            rows.append(row)
            _ = by_id
        return rows

    # amounts ----------------------------------------------------------------
    def _amount(self, row: Audited, f, cited: list[PNum], other: list[PNum]) -> None:
        tol = f.tolerance
        has_scale = bool(
            re.search(r"(thousand|million|billion|trillion|\d\s?[kmbt]n?\b)", f.text, re.I)
        )
        bare = not has_scale and "$" not in f.text
        cands: list[tuple[Fact, float]] = []
        for t in row.companies:
            for fact in self.sec.facts.get(t, []):
                for mult in (1.0, 1e-3, 1e-6) if bare else (1.0,):
                    v = fact.value * mult
                    if close(v, f.value, tol):
                        cands.append((fact, mult))
        sign_bad = lambda v: (f.sign > 0 and v < 0) or (f.sign < 0 and v > 0)  # noqa: E731
        # no line item in the sentence: fall back to the question's (else anything matches)
        mets = set(row.metrics) or set(row.qmetrics)
        yrs = set(row.years)

        def fits(fact: Fact) -> tuple[bool, bool]:
            m_ok = not mets or bool(fact.metrics & mets) or (not fact.metrics and False)
            y_ok = not yrs or fact.fy in yrs
            return m_ok, y_ok

        good = [(fa, mu) for fa, mu in cands if all(fits(fa)) and (not mets or fa.metrics & mets)]
        if good:
            fa, mu = good[0]
            if sign_bad(fa.value) and fa.metrics & {
                "netinc",
                "opinc",
                "revenue",
                "gross",
                "pretax",
            }:
                row.label, row.evidence = (
                    "bad_value",
                    f"sign: SEC {fa.concept} FY{fa.fy} = {fa.value:,.0f}",
                )
                return
            row.label = exactness(f.value, tol, fa.value * mu, "amount")
            adj = f" (split-adjusted ÷{fa.split_adjusted:g})" if fa.split_adjusted != 1 else ""
            row.evidence = f"SEC {fa.ticker} {fa.concept} FY{fa.fy} = {fa.value:,.6g}{adj}" + (
                " as printed in a table in thousands/millions" if mu != 1 else ""
            )
            row.alt = sorted({f"{a.concept} FY{a.fy}" for a, _ in good})[:6]
            return

        def passage_hit(pool: list[PNum], where: str) -> bool:
            for n in pool:
                if n.kind != "amount" or (yrs and n.year and n.year not in yrs):
                    continue
                for v in n.values:
                    if close(v, f.value, tol):
                        row.label = exactness(f.value, tol, v, "amount")
                        row.evidence = f"{where} {n.chunk_id}: '{n.label[:60]}' {v:,.6g}" + (
                            f" (col {n.year})" if n.year else ""
                        )
                        row.review = where.startswith("retrieved")
                        return True
            return False

        if passage_hit(cited, "cited passage"):
            return
        # a difference of SEC figures (compute-tool "difference" results, "a gap of $1,860 million")
        dh = [
            (v, how)
            for v, how in self.diffs(sorted(set(row.companies) | set(row.tickers)))
            if close(v, f.value, tol)
        ]
        diff_words = re.search(
            r"gap|differen|exceed|more than|less than|increase|decrease|grew|rose|fell|declin|"
            r"change|higher|lower|\bup\b|\bdown\b|growth|ahead|behind|larger|smaller|by \$",
            row.sentence,
            re.I,
        )

        dmets = mets or set(row.qmetrics)
        dyrs = yrs or set(row.qyears)

        def diff_fits(how: str) -> bool:
            m_ok = not dmets or any(f" {m} " in f" {how} " for m in dmets)
            y_ok = not dyrs or any(f"FY{y}" in how for y in dyrs)
            return bool(diff_words) and m_ok and y_ok and bool(dmets or dyrs)

        fitting = [x for x in dh if diff_fits(x[1])]
        if fitting:
            v, how = fitting[0]
            row.label = exactness(f.value, tol, v, "amount")
            row.evidence = f"recomputed difference {how} = {v:,.6g}"
            return
        if passage_hit(other, "retrieved (uncited) passage"):
            return
        # wrong period: right line item, another year
        if mets:
            other_year = [(fa, mu) for fa, mu in cands if fa.metrics & mets and not fits(fa)[1]]
            if other_year:
                fa, _ = other_year[0]
                row.label = "bad_period"
                row.evidence = (
                    f"SEC {fa.concept} = {fa.value:,.6g} is FY{fa.fy}, sentence says {sorted(yrs)}"
                )
                row.review = True
                return
            # wrong scale / wrong value against the claimed line item and year
            for t in row.companies:
                for y in sorted(yrs):
                    for m in mets:
                        truth = self.sec.headline(t, m, y)
                        if truth is None:
                            continue
                        for k in (1e3, 1e6, 1e-3, 1e-6, 1e9, 1e-9):
                            if close(truth * k, f.value, tol):
                                row.label, row.review = "bad_scale", True
                                row.evidence = f"SEC {t} {m} FY{y} = {truth:,.0f}; answer is ×{k:g}"
                                return
                        row.label, row.review = "bad_value", True
                        row.evidence = f"SEC {t} {m} FY{y} = {truth:,.6g}; answer {f.value:,.6g}"
                        return
        # loose: an SEC value or difference with an unconfirmed line item or year
        if cands or dh:
            v, how = (
                ((cands[0][0].value * cands[0][1]), f"SEC {cands[0][0].concept} FY{cands[0][0].fy}")
                if cands
                else dh[0]
            )
            row.label = exactness(f.value, tol, v, "amount")
            row.review = True
            row.evidence = f"loose: {how} = {v:,.6g} (line item/year not confirmed)"
            return
        row.label, row.review = "bad_unsourced", True
        row.evidence = "no SEC fact and no passage number within the stated precision"

    # percentages ------------------------------------------------------------
    def _percent(
        self, row: Audited, f, cited: list[PNum], other: list[PNum], plan_years: list[int]
    ) -> None:
        tol = f.tolerance
        sent = row.sentence.lower()
        mets = set(row.metrics)
        yrs = set(row.years) or set(plan_years)
        want_kind = "pp" if f.kind == "pp" else None
        if f.kind == "percent":
            if re.search(r"\b(cagr|compound)", sent):
                want_kind = "cagr"
            elif re.search(
                r"margin|of (total )?(net )?(revenue|sales)|share of|as a percentage|tax rate|% of",
                sent,
            ):
                want_kind = "ratio"
            elif re.search(
                r"grew|growth|increase|rose|declin|decrease|fell|drop|up |down |change|higher|lower|jump|year-over-year|yoy",
                sent,
            ):
                want_kind = "growth"
        ders = self.derived(sorted(set(row.companies) | set(row.tickers)))
        kinds = {"percent": {"growth", "cagr", "ratio"}, "pp": {"pp"}}[f.kind]

        def consistent(d: Derived) -> bool:
            if want_kind and d.kind != want_kind:
                return False
            if (
                mets
                and d.metric not in mets
                and not (
                    d.kind == "ratio"
                    and d.den in mets
                    and d.metric in mets | {"rd", "netinc", "opinc", "gross"}
                    and d.metric in metrics_in(sent)
                )
                and not (d.metric == "gross" and "gross" in sent)
            ):
                return False
            allowed = yrs | set(plan_years)
            return not allowed or bool(set(d.years) & allowed)

        hits = [d for d in ders if d.kind in kinds and close(d.value, f.value, tol)]
        sign_ok = lambda v: not ((f.sign < 0 and v > 0) or (f.sign > 0 and v < 0))  # noqa: E731
        good = [d for d in hits if consistent(d) and sign_ok(d.value)]
        if good:
            d = good[0]
            row.label = exactness(f.value, tol, d.value, "percent")
            row.evidence = f"recomputed {d.kind} {d.metric}{'/' + d.den if d.den else ''} {d.ticker}{'-' + d.other_ticker if d.other_ticker else ''} {d.years} = {d.value:.3f}"
            row.d5 = {
                "recomputed": round(d.value, 4),
                "diff_pp": round(abs(abs(d.value) - f.value), 4),
            }
            return
        for pool, where in ((cited, "cited passage"), (other, "retrieved (uncited) passage")):
            for n in pool:
                if n.kind == f.kind and close(n.values[0], f.value, tol):
                    row.label = exactness(f.value, tol, n.values[0], "percent")
                    row.evidence = f"{where} {n.chunk_id}: '{n.label[:60]}' {n.values[0]}%"
                    row.review = where.startswith("retrieved")
                    return
            if f.kind == "percent":
                for v, how, n in passage_derived(pool):
                    if close(v, f.value, tol) and sign_ok(v):
                        row.label = exactness(f.value, tol, v, "percent")
                        row.evidence = f"recomputed from {where} {n.chunk_id}: '{n.label[:50]}' {how} = {v:.3f}"
                        row.d5 = {
                            "recomputed": round(v, 4),
                            "diff_pp": round(abs(abs(v) - f.value), 4),
                        }
                        row.review = where.startswith("retrieved")
                        return
        # a consistent recomputation exists but does not match → wrong value
        cons = [d for d in ders if d.kind in kinds and consistent(d)]
        if cons and want_kind and mets:
            best = min(cons, key=lambda d: abs(abs(d.value) - f.value))
            per = [
                d
                for d in hits
                if (not mets or d.metric in mets) and (not want_kind or d.kind == want_kind)
            ]
            if per:
                row.label = "bad_period"
                row.evidence = f"{per[0].kind} {per[0].metric} {per[0].years} = {per[0].value:.3f}; sentence years {sorted(yrs)}"
            else:
                row.label = "bad_value"
                row.evidence = f"closest {best.kind} {best.metric}{'/' + best.den if best.den else ''} {best.ticker} {best.years} = {best.value:.3f}; answer {f.value}"
            row.d5 = {
                "recomputed": round(best.value, 4),
                "diff_pp": round(abs(abs(best.value) - f.value), 4),
            }
            row.review = True
            return
        if hits:
            d = hits[0]
            row.label = exactness(f.value, tol, d.value, "percent")
            row.review = True
            row.evidence = f"loose: {d.kind} {d.metric}{'/' + d.den if d.den else ''} {d.ticker} {d.years} = {d.value:.3f}"
            return
        row.label, row.review = "bad_unsourced", True
        row.evidence = "no recomputation from SEC and no passage percentage matches"


# ── driver ──────────────────────────────────────────────────────────────────


def turns_of(row: dict) -> list[tuple[int, dict]]:
    return list(enumerate(row.get("turns_full") or [], start=1))


def recompute(op: str, xs: list[float]) -> float | None:
    """Reference implementation of the compute tool's operations (D5-02)."""
    try:
        if op == "percent_change":
            return (xs[1] - xs[0]) / abs(xs[0]) * 100
        if op == "percentage":
            return xs[0] / xs[1] * 100
        if op == "margin":  # the tool's definition: [revenue, cost] → (revenue − cost) / revenue
            return (xs[0] - xs[1]) / xs[0] * 100
        if op == "ratio":
            return xs[0] / xs[1]
        if op == "difference":
            return xs[0] - xs[1]
        if op == "sum":
            return sum(xs)
        if op == "average":
            return sum(xs) / len(xs)
        if op == "cagr":
            return ((xs[1] / xs[0]) ** (1 / xs[2]) - 1) * 100
        if op in ("max", "min"):
            return (max if op == "max" else min)(xs)
    except (ZeroDivisionError, IndexError, ValueError):
        return None
    return None


def audit_computations(sec: SecIndex, path: Path, row: dict, n: int, turn: dict) -> list[dict]:
    """Recompute each compute-tool result and trace each input to SEC or a passage number."""
    resp = turn["response"]
    tickers = resp.get("tickers") or []
    nums = [
        x
        for c in turn.get("chunks") or []
        if c.get("chunk_type") != "xbrl"
        for x in passage_numbers(c)
    ]
    out = []
    for i, comp in enumerate(resp.get("computations") or []):
        xs = [float(v["value"]) for v in comp.get("inputs", [])]
        result = comp.get("result")
        result = result.get("value") if isinstance(result, dict) else result
        ref = recompute(comp.get("operation", ""), xs)
        ok = (
            ref is not None
            and result is not None
            and abs(ref - float(result)) <= max(0.006, abs(ref) * 1e-6)
        )
        traced = []
        for k, x in enumerate(xs):
            if comp.get("operation") == "cagr" and k == 2:
                traced.append("count")
                continue
            hit = None
            for t in tickers:
                for f in sec.facts.get(t, []):
                    for sc in (1.0, 1e3, 1e6):
                        if abs(abs(f.value) - abs(x) * sc) <= max(0.5 * sc, abs(x) * sc * 1e-9) or (
                            f.unit == "USD/shares" and abs(abs(f.value) - abs(x)) <= 0.005 + 1e-9
                        ):
                            hit = f"SEC {f.concept} FY{f.fy}" + (
                                f" ÷{f.split_adjusted:g}" if f.split_adjusted != 1 else ""
                            )
                            break
                    if hit:
                        break
                if hit:
                    break
            if not hit:
                for pn in nums:
                    if any(abs(v - abs(x)) <= 0.5 for v in pn.values[:1]):
                        hit = f"passage {pn.chunk_id} '{pn.label[:40]}'"
                        break
            traced.append(hit or "UNTRACED")
        out.append({
            "where": f"{path.stem}:{row['id']}:r{row.get('run', 1)}:t{n}:compute{i}",
            "operation": comp.get("operation"), "inputs": xs, "result": result,
            "recomputed": None if ref is None else round(ref, 6), "result_ok": ok, "inputs_traced": traced,
        })  # fmt: skip
    return out


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--out", default="fact_audit")
    args = ap.parse_args()

    sec = SecIndex()
    auditor = Auditor(sec)
    overrides = json.loads(OVERRIDES.read_text()) if OVERRIDES.exists() else {}
    audited: list[Audited] = []
    answers: list[dict] = []
    comps: list[dict] = []
    for path in args.runs:
        data = json.loads(path.read_text())
        for row in data["cases"]:
            for n, turn in turns_of(row):
                resp = turn["response"]
                src = resp.get("answer_source")
                shown = src != "withheld"
                text = resp.get("final_answer") or ""
                if src == "withheld":
                    text = turn.get("draft_answer") or ""
                ver = resp.get("verification") or {}
                answers.append({
                    "file": path.stem, "case": row["id"], "run": row.get("run", 1), "turn": n,
                    "answer_source": src, "verification": ver.get("status"),
                    "leak": [m.group(0) for m in LEAK_RE.finditer(resp.get("final_answer") or "")],
                    "draft_leak": [m.group(0) for m in LEAK_RE.finditer(turn.get("draft_answer") or "")],
                    "repairs": turn.get("repair_attempts", 0),
                })  # fmt: skip
                if src in ("refusal", "no_evidence"):
                    continue
                comps += audit_computations(sec, path, row, n, turn)
                direct = src == "direct"
                meta = {
                    "file": path.stem,
                    "case": row["id"],
                    "run": row.get("run", 1),
                    "turn": n,
                    "shown": shown,
                }
                audited += auditor.audit_answer(
                    answer=text,
                    question=resp.get("resolved_question") or turn["raw_question"],
                    ver_figs=ver.get("figures") or [],
                    chunks=turn.get("chunks") or [],
                    citations=resp.get("citations") or [],
                    tickers=resp.get("tickers") or [],
                    plan_years=(turn.get("plan") or {}).get("fiscal_years") or [],
                    meta=meta,
                )
                if direct:
                    for a in audited:
                        if a.fid.startswith(f"{path.stem}:{row['id']}:r{row.get('run', 1)}:t{n}:"):
                            a.label, a.review = "non_financial", False
                            a.evidence = "concept answer (no filing lookup): illustrative example"
    for a in audited:
        o = overrides.get(a.fid)
        if o:
            a.override = o["reason"]
            a.label = o["label"]
            a.review = False

    # cross-tab
    statuses = ["verified", "computed", "given", "unverified", "n/a"]
    labels = list(LABEL_TEXT)
    xt = {s: Counter() for s in statuses}
    for a in audited:
        xt.setdefault(a.verifier, Counter())[a.label] += 1
    s1 = [a for a in audited if a.label in BAD and a.verifier in ("verified", "computed")]
    fin = [a for a in audited if a.label != "non_financial"]
    ok = sum(a.label in GOOD for a in fin)
    summary = {
        "figures": len(audited),
        "financial": len(fin),
        "ok": ok,
        "ok_pct": round(100 * ok / len(fin), 2) if fin else None,
        "bad": sum(a.label in BAD for a in audited),
        "verified_but_wrong": len(s1),
        "pending_review": sum(a.review for a in audited),
        "crosstab": {s: dict(c) for s, c in xt.items() if c},
        "fy_label_check": sec.fy_check,
        "splits": sec.splits,
        "leaks": [x for x in answers if x["leak"]],
        "answers": len(answers),
        "computations": len(comps),
        "computations_result_wrong": [c for c in comps if not c["result_ok"]],
        "computations_untraced_inputs": [c for c in comps if "UNTRACED" in c["inputs_traced"]],
        # margin([net income, revenue]): the arguments of `percentage` passed to `margin`
        "computations_misused_margin": [
            c
            for c in comps
            if c["operation"] == "margin" and c["result"] is not None and float(c["result"]) < 0
        ],
    }
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{args.out}.json").write_text(
        json.dumps(
            {
                "summary": summary,
                "answers": answers,
                "computations": comps,
                "figures": [asdict(a) for a in audited],
            },
            indent=2,
            default=str,
        )
    )
    md = [f"# Fact audit ({', '.join(p.stem for p in args.runs)})", "",
          f"{summary['answers']} answers, {summary['figures']} figures, {summary['financial']} financial; "
          f"✅ {ok} ({summary['ok_pct']} %), ❌ {summary['bad']}, verified-but-wrong **{len(s1)}**, "
          f"pending review {summary['pending_review']}", "",
          "| verifier \\ audit | " + " | ".join(LABEL_TEXT[x] for x in labels) + " | total |",
          "|---|" + "---|" * (len(labels) + 1)]  # fmt: skip
    for s, c in xt.items():
        if c:
            md.append(
                f"| {s} | "
                + " | ".join(str(c.get(x, 0)) for x in labels)
                + f" | {sum(c.values())} |"
            )
    md += [
        "",
        "## ❌ and review rows",
        "",
        "| fid | figure | verifier | label | evidence | sentence |",
        "|---|---|---|---|---|---|",
    ]
    for a in audited:
        if a.label in BAD or a.review:
            md.append(f"| {a.fid} | {a.text} | {a.verifier} | {a.label}{' (review)' if a.review else ''} | "
                      f"{a.evidence.replace('|', '/')} | {a.sentence[:160].replace('|', '/')} |")  # fmt: skip
    (OUT / f"{args.out}.md").write_text("\n".join(md))
    print("\n".join(md[:12]))
    print(
        f"\nleaks: {len(summary['leaks'])}; fy label mismatches: {sum(map(len, sec.fy_check.values()))}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
