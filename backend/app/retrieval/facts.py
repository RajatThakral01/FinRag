"""
XBRL financial data as a citable document for the answer model, and as time
series for the API (charts).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.db.engine import session_scope
from app.db.models import Document, FinancialFact
from app.edgar.facts import LABELS, METRICS
from app.retrieval.companies import Company

ORDER = [m.key for m in METRICS] + ["free_cash_flow"]


def get_facts(
    ticker: str, years: list[int] | None = None, metrics: list[str] | None = None
) -> list[dict[str, Any]]:
    with session_scope() as s:
        q = select(FinancialFact).where(FinancialFact.ticker == ticker)
        if years:
            q = q.where(FinancialFact.fiscal_year.in_(years))
        if metrics:
            q = q.where(FinancialFact.metric.in_(metrics))
        rows = s.scalars(q.order_by(FinancialFact.metric, FinancialFact.fiscal_year)).all()
        return [
            {
                "metric": r.metric,
                "label": r.label,
                "fiscal_year": r.fiscal_year,
                "period_end": r.period_end.isoformat(),
                "value": r.value,
                "unit": r.unit,
                "concept": r.concept,
                "accession": r.accession,
            }
            for r in rows
        ]


def format_value(value: float, unit: str) -> str:
    if unit == "USD/shares":
        # split-adjusted EPS can carry more precision than cents (NVIDIA FY2022: 0.385); rounding
        # it to $0.39 skewed growth computed from it by 9 pp (QA-D-01). Keep up to 4 decimals.
        text = f"{value:,.4f}".rstrip("0")
        if len(text.split(".")[1]) < 2:
            text = f"{value:,.2f}"
        return f"-${text[1:]}" if value < 0 else f"${text}"
    if unit == "shares":
        return f"{value / 1e6:,.0f} million shares"
    neg = value < 0
    body = f"${abs(value) / 1e6:,.0f} million"
    return f"-{body}" if neg else body


def filing_url(ticker: str, accession: str) -> str:
    """The 10-K the latest figures come from (QA D-20), not the generic EDGAR company page."""
    if accession:
        with session_scope() as s:
            url = s.scalar(select(Document.source_url).where(Document.accession == accession))
        if url:
            return url
        cik, _, _ = accession.partition("-")
        if cik.isdigit():  # self-filed: the accession starts with the filer's CIK
            return (
                f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/"
                f"{accession.replace('-', '')}/{accession}-index.htm"
            )
    return f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={ticker}&type=10-K"


def facts_document(company: Company, years: list[int]) -> dict[str, Any] | None:
    """A chunk-shaped dict (so citations + verification treat it like any source).
    The year before the earliest requested one is included for year-over-year comparisons."""
    if years:
        years = sorted({*years, min(years) - 1})
    rows = get_facts(company.ticker, years or None)
    if not rows:
        return None
    if not years:
        years = sorted({r["fiscal_year"] for r in rows})[-3:]
        rows = [r for r in rows if r["fiscal_year"] in years]
    years = sorted({r["fiscal_year"] for r in rows})
    ends = {r["fiscal_year"]: r["period_end"] for r in rows if r["metric"] == "revenue"} or {
        r["fiscal_year"]: r["period_end"] for r in rows
    }
    latest = [r for r in rows if r["fiscal_year"] == years[-1]]
    latest_accession = next((r["accession"] for r in latest if r["metric"] == "revenue"),
                            latest[0]["accession"] if latest else "")  # fmt: skip
    grid: dict[str, dict[int, str]] = {}
    for r in rows:
        grid.setdefault(r["metric"], {})[r["fiscal_year"]] = format_value(r["value"], r["unit"])

    header = "| Metric | " + " | ".join(f"FY{y} (ended {ends.get(y, '?')})" for y in years) + " |"
    lines = [
        f"{company.name} ({company.ticker}) · SEC XBRL financial data · as reported in 10-K filings",
        header,
        "|---|" + "---|" * len(years),
    ]
    for key in ORDER:
        if key in grid:
            lines.append(
                f"| {LABELS[key]} | " + " | ".join(grid[key].get(y, "—") for y in years) + " |"
            )
    return {
        "chunk_id": f"xbrl-{company.ticker}-{years[0]}-{years[-1]}",
        "text": "\n".join(lines),
        "company": company.name,
        "ticker": company.ticker,
        "section_name": "SEC XBRL financial data",
        "item_number": "",
        "chunk_type": "xbrl",
        "table_name": "Financial data (XBRL)",
        "fiscal_year": years[-1],
        "rrf_score": 0.0,
        "rerank_score": None,
        "document_id": None,
        "accession": latest_accession,
        "source_url": filing_url(company.ticker, latest_accession),
        "period_end": ends.get(years[-1], ""),
    }


def time_series(ticker: str, metrics: list[str] | None = None) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for r in get_facts(ticker, metrics=metrics):
        out.setdefault(r["metric"], []).append(
            {k: r[k] for k in ("fiscal_year", "period_end", "value", "unit", "accession")}
        )
    return out
