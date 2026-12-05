"""Indexed companies, EDGAR lookup, ingestion requests and financial time series."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from sqlalchemy import func, select

from app import jobs
from app.api import schemas
from app.api.deps import CurrentUser
from app.api.errors import ApiError
from app.auth import require_ingest
from app.db.engine import session_scope
from app.db.models import Chunk, Document
from app.edgar.client import EdgarConfigError, EdgarError, user_agent_problem
from app.edgar.facts import LABELS
from app.retrieval import companies
from app.retrieval.facts import time_series

router = APIRouter(prefix="/companies", tags=["companies"])


def _summary(c: companies.Company) -> dict[str, Any]:
    return {
        "ticker": c.ticker,
        "name": c.name,
        "sector": c.sic_description,
        "fiscal_year_end": c.fiscal_year_end,
        "filing_years": list(c.filing_years),
        "figures_years": list(c.figures_years),
        "latest_period_end": c.latest_period_end.isoformat() if c.latest_period_end else None,
    }


@router.get("", response_model=list[schemas.CompanyOut])
def list_companies() -> list[dict[str, Any]]:
    companies.registry.invalidate()
    return [_summary(c) for c in companies.all_companies()]


@router.get("/search", response_model=list[schemas.RegistrantOut])
def search_edgar(q: str = Query(min_length=1, max_length=60)) -> list[dict[str, Any]]:
    """Find SEC registrants by ticker or name (for the add-company box)."""
    from app.edgar import lookup

    try:
        hits = lookup.search(q, limit=8)
    except EdgarConfigError as e:
        raise ApiError(503, "sec_not_configured", str(e)) from e
    except EdgarError as e:
        raise ApiError(502, "upstream_error", str(e)) from e
    indexed = {c.ticker for c in companies.all_companies()}
    return [
        {
            "ticker": h.ticker,
            "name": companies.pretty_name(h.name),
            "cik": h.cik,
            "indexed": h.ticker in indexed,
        }
        for h in hits
    ]


@router.post("", response_model=schemas.JobOut, status_code=202)
def add_company(request: schemas.AddCompany, user: CurrentUser) -> dict[str, Any]:
    """Queue ingestion of a company's last N 10-Ks + XBRL financials."""
    require_ingest(user)
    problem = user_agent_problem()
    if problem:
        raise ApiError(503, "sec_not_configured", problem)
    ticker = request.ticker.strip().upper().replace(".", "-")
    return jobs.enqueue(
        "ingest_company",
        {"ticker": ticker, "years": request.years, "force": request.force},
        dedupe_key="ticker",
    )


@router.get("/{ticker}", response_model=schemas.CompanyDetail)
def get_company(ticker: str) -> dict[str, Any]:
    c = companies.get(ticker)
    if c is None:
        raise ApiError(404, "not_found", f"{ticker.upper()} is not indexed.")
    with session_scope() as s:
        docs = s.execute(
            select(Document.id, Document.fiscal_year, Document.period_end, Document.filed_at,
                   Document.accession, Document.source_url, Document.chunk_count)
            .where(Document.ticker == c.ticker, Document.workspace_id.is_(None))
            .order_by(Document.fiscal_year.desc())
        ).all()  # fmt: skip
        sections = s.execute(
            select(Chunk.section_name, func.count())
            .where(Chunk.ticker == c.ticker)
            .group_by(Chunk.section_name)
            .order_by(func.count().desc())
        ).all()
    return {
        **_summary(c),
        "filings": [
            {
                "fiscal_year": d.fiscal_year,
                "period_end": d.period_end.isoformat() if d.period_end else None,
                "filed_at": d.filed_at.isoformat() if d.filed_at else None,
                "accession": d.accession,
                "url": d.source_url,
                "chunks": d.chunk_count,
            }
            for d in docs
        ],
        "sections": [{"section": n, "chunks": k} for n, k in sections],
        "metrics": LABELS,
    }


@router.get("/{ticker}/facts", response_model=schemas.FactsOut)
def get_facts(
    ticker: str, metrics: str | None = Query(None, description="comma-separated metric keys")
) -> dict[str, Any]:
    c = companies.get(ticker)
    if c is None:
        raise ApiError(404, "not_found", f"{ticker.upper()} is not indexed.")
    keys = [m.strip() for m in metrics.split(",")] if metrics else None
    unknown = [k for k in keys or [] if k not in LABELS]
    if unknown:
        raise ApiError(422, "validation_error", f"Unknown metrics: {', '.join(unknown)}")
    return {"ticker": c.ticker, "labels": LABELS, "series": time_series(c.ticker, keys)}


@router.delete("/{ticker}", response_model=schemas.Ok)
def delete_company(ticker: str, user: CurrentUser) -> dict[str, Any]:
    """Remove a company and everything indexed for it (filings, chunks, facts, cached retrievals)."""
    from sqlalchemy import delete

    from app.db.models import Company
    from app.sessions.cache import clear_cache

    require_ingest(user)
    t = ticker.strip().upper()
    with session_scope() as s:
        deleted = s.execute(delete(Company).where(Company.ticker == t)).rowcount  # type: ignore[attr-defined]
    if not deleted:
        raise ApiError(404, "not_found", f"{t} is not indexed.")
    clear_cache(t)
    companies.registry.invalidate()
    return {"ok": True, "ticker": t}
