"""Filing index for a registrant (submissions API) + company profile."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from app.edgar.client import get_client

SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
ARCHIVE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/{doc}"


@dataclass(frozen=True)
class Filing:
    cik: int
    accession: str  # 0000320193-24-000123
    form: str
    filed_at: date
    period_end: date
    primary_document: str

    @property
    def url(self) -> str:
        return ARCHIVE_URL.format(
            cik=self.cik, acc=self.accession.replace("-", ""), doc=self.primary_document
        )


@dataclass(frozen=True)
class Profile:
    cik: int
    name: str
    tickers: list[str]
    exchanges: list[str]
    sic_description: str
    fiscal_year_end: str  # MMDD


def _rows(block: dict[str, Any]) -> list[dict[str, Any]]:
    keys = list(block)
    return [
        dict(zip(keys, vals, strict=True)) for vals in zip(*(block[k] for k in keys), strict=True)
    ]


def submissions(cik: int) -> dict[str, Any]:
    data: dict[str, Any] = get_client().get_json(SUBMISSIONS_URL.format(cik=cik), max_age_hours=12)
    return data


def profile(cik: int) -> Profile:
    s = submissions(cik)
    return Profile(
        cik=cik,
        name=s.get("name", ""),
        tickers=s.get("tickers") or [],
        exchanges=[e for e in s.get("exchanges") or [] if e],
        sic_description=s.get("sicDescription") or "",
        fiscal_year_end=s.get("fiscalYearEnd") or "",
    )


def annual_reports(cik: int, limit: int = 5) -> list[Filing]:
    """Most recent original 10-K filings (amendments skipped), newest first."""
    s = submissions(cik)
    rows = _rows(s["filings"]["recent"])
    # Older filings live in extra pages; only needed for long histories.
    for extra in s["filings"].get("files", []):
        if sum(r["form"] == "10-K" for r in rows) >= limit:
            break
        page = get_client().get_json(f"https://data.sec.gov/submissions/{extra['name']}")
        rows.extend(_rows(page))

    out: list[Filing] = []
    for r in rows:
        if r["form"] != "10-K" or not r.get("primaryDocument") or not r.get("reportDate"):
            continue
        out.append(
            Filing(
                cik=cik,
                accession=r["accessionNumber"],
                form=r["form"],
                filed_at=date.fromisoformat(r["filingDate"]),
                period_end=date.fromisoformat(r["reportDate"]),
                primary_document=r["primaryDocument"],
            )
        )
    out.sort(key=lambda f: f.period_end, reverse=True)
    # one per period (a late re-filing of the same period keeps the first)
    unique: dict[date, Filing] = {}
    for f in out:
        unique.setdefault(f.period_end, f)
    return list(unique.values())[:limit]
