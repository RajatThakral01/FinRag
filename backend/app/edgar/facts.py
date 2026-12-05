"""
XBRL Company Facts → one canonical value per (metric, fiscal year).

Values are exactly what the company tagged in its 10-K, with units and the accession
they came from.

Fiscal years: each 10-K's own period is the latest full year it reports, and the company's
label for it (the filing's `fy`) gives the company's convention as an offset from the period's
end date. The most common offset across all its 10-Ks is then applied to every period. So
NVIDIA's year ending January 2024 is FY2024, Apple's ending September 2024 is FY2024, a retailer
whose "fiscal 2024" ends February 2025 keeps its own label, and the occasional wrong `fy` in
SEC data (NVIDIA's FY2010–FY2014 filings) or a comparative's `fy` can't shift a year
(QA Phase B, D-B1/D-B2). Balance-sheet values count only when dated at a fiscal year end
(D-B3).
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from datetime import date
from typing import Any

from app.edgar.client import get_client

FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json"


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    concepts: tuple[str, ...]  # us-gaap tags, in priority order
    unit: str = "USD"
    instant: bool = False  # balance-sheet item (point in time) vs. flow over the year


METRICS: tuple[Metric, ...] = (
    Metric("revenue", "Revenue", (
        "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    )),
    Metric("cost_of_revenue", "Cost of revenue", (
        "CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold",
    )),
    Metric("gross_profit", "Gross profit", ("GrossProfit",)),
    Metric("research_and_development", "Research and development", (
        "ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
    )),
    Metric("sga", "Selling, general and administrative", (
        "SellingGeneralAndAdministrativeExpense", "GeneralAndAdministrativeExpense",
    )),
    Metric("operating_income", "Operating income", ("OperatingIncomeLoss",)),
    Metric("net_income", "Net income", ("NetIncomeLoss", "ProfitLoss")),
    Metric("eps_diluted", "Diluted EPS (split-adjusted)", ("EarningsPerShareDiluted",),
           unit="USD/shares"),
    Metric("operating_cash_flow", "Operating cash flow", (
        "NetCashProvidedByUsedInOperatingActivities",
    )),
    Metric("capex", "Capital expenditures", (
        "PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
        "PaymentsForProceedsFromProductiveAssets",
    )),
    Metric("total_assets", "Total assets", ("Assets",), instant=True),
    Metric("total_liabilities", "Total liabilities", ("Liabilities",), instant=True),
    Metric("stockholders_equity", "Stockholders' equity", (
        "StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ), instant=True),
    Metric("cash", "Cash and cash equivalents", (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
    ), instant=True),
    Metric("long_term_debt", "Long-term debt", ("LongTermDebtNoncurrent", "LongTermDebt"), instant=True),
    Metric("diluted_shares", "Diluted weighted-average shares (split-adjusted)", (
        "WeightedAverageNumberOfDilutedSharesOutstanding",
    ), unit="shares"),
)  # fmt: skip
BY_KEY = {m.key: m for m in METRICS}
DERIVED = {"free_cash_flow": "Free cash flow (operating cash flow − capex)"}
LABELS = {**{m.key: m.label for m in METRICS}, **DERIVED}


@dataclass(frozen=True)
class FactRow:
    metric: str
    label: str
    concept: str
    fiscal_year: int
    period_start: date | None
    period_end: date
    value: float
    unit: str
    accession: str
    form: str


def company_facts(cik: int) -> dict[str, Any]:
    data: dict[str, Any] = get_client().get_json(FACTS_URL.format(cik=cik), max_age_hours=12)
    return data


def _entries(facts: dict[str, Any], concept: str, unit: str) -> list[dict[str, Any]]:
    node = facts.get("facts", {}).get("us-gaap", {}).get(concept, {})
    return list(node.get("units", {}).get(unit, []))


def _annual_10k(e: dict[str, Any]) -> bool:
    return e.get("form") in ("10-K", "10-K/A") and e.get("fp") == "FY" and e.get("fy") is not None


def _days(e: dict[str, Any]) -> int | None:
    if not e.get("start"):
        return None
    return (date.fromisoformat(e["end"]) - date.fromisoformat(e["start"])).days


def _base_year(end: date) -> int:
    """Calendar year a period ending on `end` belongs to: a 52/53-week year that ends in the
    first week of January (e.g. 1 January 2023) is the previous year."""
    return end.year - 1 if end.month == 1 and end.day <= 7 else end.year


def _annual_duration(e: dict[str, Any]) -> bool:
    days = _days(e)
    return days is not None and 350 <= days <= 380


def own_periods(facts: dict[str, Any]) -> dict[str, tuple[date, int]]:
    """Accession → (its own fiscal period end, the `fy` it states) for each original 10-K.
    A filing's own period is the latest full-year period it reports; comparatives end earlier."""
    ends: dict[str, date] = {}
    fys: dict[str, Counter[int]] = {}
    for ns in facts.get("facts", {}).values():
        for concept in ns.values():
            for entries in concept.get("units", {}).values():
                for e in entries:
                    if e.get("form") != "10-K" or not e.get("accn") or not _annual_duration(e):
                        continue
                    end = date.fromisoformat(e["end"])
                    accn = e["accn"]
                    if accn not in ends or end > ends[accn]:
                        ends[accn] = end
                        fys[accn] = Counter()
                    if end == ends[accn] and e.get("fy") is not None:
                        fys[accn][int(e["fy"])] += 1
    return {a: (end, fys[a].most_common(1)[0][0]) for a, end in ends.items() if fys.get(a)}


def _company_offset(own: dict[str, tuple[date, int]]) -> int:
    """The company's labelling convention: stated fy minus the period's calendar year, by
    majority over its 10-Ks (ties go to the most recent filings)."""
    if not own:
        return 0
    votes = Counter(fy - _base_year(end) for end, fy in own.values())
    top = max(votes.values())
    tied = {o for o, n in votes.items() if n == top}
    for end, fy in sorted(own.values(), reverse=True):
        if fy - _base_year(end) in tied:
            return fy - _base_year(end)
    return 0


def fiscal_years_by_period_end(facts: dict[str, Any]) -> dict[date, int]:
    """Full-year period end → fiscal year, by the company's convention (see module doc). Only
    full-year durations define fiscal year ends; instants (cover-page dates, quarter-end
    balances) never do. If two period ends land on one fiscal year (a changed fiscal year end),
    the later one keeps it."""
    offset = _company_offset(own_periods(facts))
    ends: set[date] = set()
    for ns in facts.get("facts", {}).values():
        for concept in ns.values():
            for entries in concept.get("units", {}).values():
                for e in entries:
                    if _annual_10k(e) and _annual_duration(e):
                        ends.add(date.fromisoformat(e["end"]))
    by_year: dict[int, date] = {}
    for end in sorted(ends):
        by_year[_base_year(end) + offset] = end
    return {end: fy for fy, end in by_year.items()}


def accession_fiscal_years(facts: dict[str, Any]) -> dict[str, int]:
    """Accession → the fiscal year that 10-K reports (its own period, labelled consistently)."""
    fy_of = fiscal_years_by_period_end(facts)
    return {a: fy_of[end] for a, (end, _) in own_periods(facts).items() if end in fy_of}


def _best_by_year(
    facts: dict[str, Any],
    m: Metric,
    concept: str,
    fy_of: dict[date, int],
    own_end: dict[str, date],
) -> dict[int, tuple[FactRow, bool]]:
    """Per fiscal year: (row, reported in that year's own 10-K)."""
    chosen: dict[int, FactRow] = {}
    is_own: dict[int, bool] = {}
    for e in _entries(facts, concept, m.unit):
        if not _annual_10k(e):
            continue
        days = _days(e)
        if m.instant != (days is None):
            continue
        if days is not None and not 350 <= days <= 380:
            continue  # quarterly / multi-year durations
        end = date.fromisoformat(e["end"])
        fy = fy_of.get(end)  # instants count only when dated at a fiscal year end
        if fy is None:
            continue
        row = FactRow(
            metric=m.key,
            label=m.label,
            concept=concept,
            fiscal_year=fy,
            period_start=date.fromisoformat(e["start"]) if e.get("start") else None,
            period_end=end,
            value=float(e["val"]),
            unit=m.unit,
            accession=e["accn"],
            form=e["form"],
        )
        # Prefer the value as reported in that fiscal year's own 10-K.
        own = e["form"] == "10-K" and own_end.get(e["accn"]) == end
        if fy not in chosen or (own and not is_own[fy]):
            chosen[fy], is_own[fy] = row, own
    return {fy: (row, is_own[fy]) for fy, row in chosen.items()}


_SPLIT_RATIOS = sorted(
    {float(n) for n in (2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50, 100)}
    | {1 / n for n in (2, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 30, 40, 50, 100)}
)


def _snap_split(ratio: float) -> float:
    """A stock split as a clean ratio (10, 4, 1/10 …); restatement noise counts as no split."""
    if ratio <= 0:
        return 1.0
    best = min(_SPLIT_RATIOS, key=lambda r: abs(ratio / r - 1))
    return best if abs(ratio / best - 1) < 0.03 else 1.0


def split_factors(
    facts: dict[str, Any], concept: str, unit: str, own_end: dict[str, date]
) -> dict[str, float]:
    """Accession → factor that restates its per-share (or share-count) figures on the basis of
    the newest 10-K. Each 10-K restates its comparatives for splits, so a period reported by two
    filings reveals the split between them (QA Phase E, D-02: NVIDIA, Netflix)."""
    by_accn: dict[str, dict[date, float]] = {}
    for e in _entries(facts, concept, unit):
        if e.get("form") != "10-K" or not _annual_10k(e):
            continue
        days = _days(e)
        if days is not None and not 350 <= days <= 380:
            continue
        if e.get("val"):
            by_accn.setdefault(e["accn"], {})[date.fromisoformat(e["end"])] = float(e["val"])
    if not by_accn:
        return {}
    newest = max(by_accn, key=lambda a: (own_end.get(a, date.min), max(by_accn[a])))
    factor = {newest: 1.0}
    frontier = [newest]
    while frontier:
        known = frontier.pop()
        for other, vals in by_accn.items():
            if other in factor:
                continue
            shared = [d for d in vals if d in by_accn[known]]
            if shared:
                d = max(shared)
                factor[other] = factor[known] * _snap_split(by_accn[known][d] / vals[d])
                frontier.append(other)
    return factor


def _split_adjusted(
    facts: dict[str, Any], m: Metric, rows: list[FactRow], own_end: dict[str, date]
) -> list[FactRow]:
    if m.unit not in ("USD/shares", "shares"):
        return rows
    factors = {c: split_factors(facts, c, m.unit, own_end) for c in {r.concept for r in rows}}
    out = []
    for r in rows:
        f = factors.get(r.concept, {}).get(r.accession, 1.0)
        out.append(r if f == 1.0 else replace(r, value=float(f"{r.value * f:.6g}")))
    return out


def extract(facts: dict[str, Any]) -> list[FactRow]:
    """Companies change tags over time (NVIDIA moved revenue from
    RevenueFromContractWithCustomer… to Revenues in FY2024), so each year takes the
    highest-priority concept that has a value for it."""
    fy_of = fiscal_years_by_period_end(facts)
    own_end = {a: end for a, (end, _) in own_periods(facts).items()}
    rows: list[FactRow] = []
    for m in METRICS:
        merged: dict[int, tuple[FactRow, bool]] = {}
        for concept in m.concepts:
            for fy, (row, own) in _best_by_year(facts, m, concept, fy_of, own_end).items():
                # first concept wins, except that "as originally reported" beats a comparative
                if fy not in merged or (own and not merged[fy][1]):
                    merged[fy] = (row, own)
        # per-share figures and share counts on today's share basis (after stock splits)
        rows.extend(_split_adjusted(facts, m, [row for row, _ in merged.values()], own_end))
    rows.extend(_free_cash_flow(rows))
    return sorted(rows, key=lambda r: (r.metric, r.fiscal_year))


def _free_cash_flow(rows: list[FactRow]) -> list[FactRow]:
    ocf = {r.fiscal_year: r for r in rows if r.metric == "operating_cash_flow"}
    capex = {r.fiscal_year: r for r in rows if r.metric == "capex"}
    out = []
    for fy in sorted(set(ocf) & set(capex)):
        o, c = ocf[fy], capex[fy]
        out.append(
            FactRow("free_cash_flow", DERIVED["free_cash_flow"], "derived", fy, o.period_start,
                    o.period_end, o.value - c.value, "USD", o.accession, o.form)
        )  # fmt: skip
    return out
