"""
ingest_company(ticker, years): EDGAR → Postgres, end to end.

  lookup → profile → XBRL facts → for each of the last N 10-Ks:
      download → parse → chunk → embed → replace that filing's chunks
  → store facts → invalidate the answer cache for the ticker → refresh registry

Idempotent: re-running replaces a filing's chunks (keyed by accession) and the
company's facts. Filings already ingested are skipped unless force=True.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.db.engine import session_scope
from app.db.models import AnswerCache, Chunk, Company, Document, FinancialFact
from app.edgar import facts as xbrl
from app.edgar import filings, lookup
from app.edgar.chunker import chunk_blocks
from app.edgar.client import EdgarError, get_client
from app.edgar.parser import parse_filing
from app.retrieval.companies import default_aliases, pretty_name, registry
from app.retrieval.embeddings import embed_documents

logger = logging.getLogger(__name__)

# Readable names for well-known registrants (EDGAR's are upper-case legal names).
KNOWN_NAMES = {
    "AAPL": "Apple Inc.", "MSFT": "Microsoft Corporation", "AMZN": "Amazon.com Inc.",
    "NVDA": "NVIDIA Corporation", "TSLA": "Tesla Inc.", "META": "Meta Platforms Inc.",
    "GOOGL": "Alphabet Inc.", "GOOG": "Alphabet Inc.", "NFLX": "Netflix Inc.",
    "ADBE": "Adobe Inc.", "INTC": "Intel Corporation", "AMD": "Advanced Micro Devices Inc.",
    "ORCL": "Oracle Corporation", "CRM": "Salesforce Inc.", "IBM": "IBM",
}  # fmt: skip

Progress = Callable[[str, float, str], None]  # (stage, fraction 0-1, message)


class IngestError(RuntimeError):
    """A user-facing ingestion failure (unknown ticker, no 10-Ks…)."""


@dataclass
class IngestResult:
    ticker: str
    name: str
    filings: list[dict[str, Any]] = field(default_factory=list)
    facts: int = 0
    chunks: int = 0
    seconds: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def _noop(stage: str, frac: float, msg: str) -> None:
    logger.info("[%3.0f%%] %s: %s", frac * 100, stage, msg)


def _upsert_company(ticker: str, cik: int, profile: filings.Profile) -> str:
    name = KNOWN_NAMES.get(ticker) or pretty_name(profile.name)
    values = {
        "ticker": ticker,
        "cik": cik,
        "name": name,
        "aliases": default_aliases(ticker, name),
        "sic_description": profile.sic_description or None,
        "exchange": profile.exchanges[0] if profile.exchanges else None,
        "fiscal_year_end": profile.fiscal_year_end or None,
    }
    with session_scope() as s:
        stmt = insert(Company).values(**values)
        s.execute(
            stmt.on_conflict_do_update(
                index_elements=[Company.ticker],
                set_={k: stmt.excluded[k] for k in values if k != "ticker"},
            )
        )
    return name


def _store_facts(ticker: str, rows: list[xbrl.FactRow]) -> None:
    with session_scope() as s:
        s.execute(delete(FinancialFact).where(FinancialFact.ticker == ticker))
        s.add_all(
            FinancialFact(
                ticker=ticker,
                metric=r.metric,
                concept=r.concept,
                label=r.label,
                fiscal_year=r.fiscal_year,
                period_start=r.period_start,
                period_end=r.period_end,
                value=r.value,
                unit=r.unit,
                accession=r.accession,
                form=r.form,
            )
            for r in rows
        )


def _already_ingested(accession: str) -> bool:
    with session_scope() as s:
        doc = s.scalar(select(Document).where(Document.accession == accession))
        return bool(doc and doc.status == "ready" and doc.chunk_count > 0)


def _ingest_filing(
    ticker: str,
    name: str,
    f: filings.Filing,
    fiscal_year: int,
    report: Callable[[str, float], None],
) -> int:
    report("download", 0.0)
    raw = get_client().get_bytes(f.url)
    report("parse", 0.15)
    blocks = parse_filing(raw)
    drafts = chunk_blocks(blocks, company=name, form="10-K", fiscal_year=fiscal_year)
    if not drafts:
        raise IngestError(f"No text could be extracted from {f.url}")

    report("embed", 0.25)
    vectors: list[list[float]] = []
    batch = 64
    for i in range(0, len(drafts), batch):
        vectors.extend(embed_documents([d.text for d in drafts[i : i + batch]]))
        report("embed", 0.25 + 0.65 * min(1.0, (i + batch) / len(drafts)))

    report("index", 0.92)
    title = f"{name} 10-K for fiscal year {fiscal_year} (period ended {f.period_end.isoformat()})"
    with session_scope() as s:
        s.execute(delete(Document).where(Document.accession == f.accession))  # cascades chunks
        doc = Document(
            ticker=ticker,
            kind="10-K",
            accession=f.accession,
            fiscal_year=fiscal_year,
            period_end=f.period_end,
            filed_at=f.filed_at,
            source_url=f.url,
            title=title,
            status="ready",
            chunk_count=len(drafts),
        )
        s.add(doc)
        s.flush()
        s.add_all(
            Chunk(
                id=f"{f.accession}-{d.position:04d}",
                document_id=doc.id,
                ticker=ticker,
                fiscal_year=fiscal_year,
                position=d.position,
                item=d.item,
                section_name=d.section_name,
                chunk_type=d.chunk_type,
                table_name=d.table_name[:500],
                text=d.text,
                embedding=v,
            )
            for d, v in zip(drafts, vectors, strict=True)
        )
    return len(drafts)


def ingest_company(
    ticker: str, years: int = 5, *, force: bool = False, progress: Progress | None = None
) -> IngestResult:
    started = time.perf_counter()
    report = progress or _noop
    ticker = ticker.strip().upper().replace(".", "-")

    report("lookup", 0.0, f"Looking up {ticker} on SEC EDGAR")
    reg = lookup.find(ticker)
    if reg is None:
        raise IngestError(f"{ticker} isn't a ticker SEC EDGAR knows.")
    profile = filings.profile(reg.cik)
    name = _upsert_company(ticker, reg.cik, profile)
    result = IngestResult(ticker=ticker, name=name)

    report("financials", 0.03, "Fetching XBRL financial data")
    try:
        facts_json = xbrl.company_facts(reg.cik)
    except EdgarError:
        facts_json = {}  # some registrants (funds, foreign filers) have no XBRL facts
    acc_fy = xbrl.accession_fiscal_years(facts_json)
    fy_by_end = xbrl.fiscal_years_by_period_end(facts_json)
    fact_rows = xbrl.extract(facts_json) if facts_json else []
    _store_facts(ticker, fact_rows)
    result.facts = len(fact_rows)

    reports = filings.annual_reports(reg.cik, years)
    if not reports:
        raise IngestError(f"{name} has no 10-K filings on EDGAR (foreign filers use 20-F).")

    span = 0.9 / len(reports)
    for i, f in enumerate(reports):
        fy = acc_fy.get(f.accession) or fy_by_end.get(f.period_end) or f.period_end.year
        base = 0.05 + i * span
        label = f"FY{fy} 10-K ({i + 1}/{len(reports)})"
        if not force and _already_ingested(f.accession):
            report("skip", base + span, f"{label}: already indexed")
            result.filings.append({"fiscal_year": fy, "accession": f.accession, "skipped": True})
            continue

        def sub(stage: str, frac: float, _label: str = label, _base: float = base) -> None:
            report(stage, _base + span * frac, f"{_label}: {stage}")

        n = _ingest_filing(ticker, name, f, fy, sub)
        result.chunks += n
        result.filings.append({"fiscal_year": fy, "accession": f.accession, "chunks": n})

    with session_scope() as s:  # answers cached for this company may now be stale
        s.execute(delete(AnswerCache).where(AnswerCache.tickers.contains([ticker])))
    registry.invalidate()

    result.seconds = round(time.perf_counter() - started, 1)
    report("done", 1.0, f"Indexed {len(reports)} 10-Ks and {result.facts} financial data points")
    return result
