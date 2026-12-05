"""
Company registry — what's indexed, read from the database.

Each company knows which fiscal years have a 10-K indexed (text search) and which
years have XBRL financial data (exact figures, usually ~15 years). The planner's
coverage list, follow-up resolution and out-of-range refusals all come from here.
The registry is cached in-process and refreshed after every ingestion.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import func, select

from app.db.engine import session_scope
from app.db.models import Company as CompanyRow
from app.db.models import Document, FinancialFact

# Brands and common names EDGAR's legal names don't contain.
EXTRA_ALIASES: dict[str, tuple[str, ...]] = {
    "GOOGL": ("google",), "GOOG": ("google",), "META": ("facebook", "instagram"),
    "AMZN": ("aws",), "BRK-B": ("berkshire",), "JPM": ("jp morgan", "chase"),
    "MSFT": ("azure",), "KO": ("coke",),
}  # fmt: skip
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


@dataclass(frozen=True)
class Company:
    ticker: str
    name: str
    aliases: tuple[str, ...]
    filing_years: tuple[int, ...]  # fiscal years with an indexed 10-K (ascending)
    fact_years: tuple[int, ...] = ()  # fiscal years with XBRL figures
    fiscal_year_end: str = ""  # MMDD
    latest_period_end: date | None = None
    sic_description: str = ""
    period_ends: dict[int, date] = field(default_factory=dict, compare=False, hash=False)

    @property
    def figures_years(self) -> tuple[int, ...]:
        """Years we can state figures for: XBRL years plus the two comparative years
        every 10-K income statement carries."""
        years = set(self.fact_years)
        for y in self.filing_years:
            years.update((y, y - 1, y - 2))
        return tuple(sorted(years))

    @property
    def fye_label(self) -> str:
        if len(self.fiscal_year_end) == 4:
            return f"fiscal year ends {MONTHS[int(self.fiscal_year_end[:2]) - 1]} {int(self.fiscal_year_end[2:])}"
        return ""

    @property
    def coverage(self) -> str:
        def span(ys: tuple[int, ...]) -> str:
            return f"FY{ys[0]}–FY{ys[-1]}" if len(ys) > 1 else (f"FY{ys[0]}" if ys else "none")

        parts = [
            f"10-K text {span(self.filing_years)}",
            f"financial data {span(self.figures_years)}",
        ]
        if self.fye_label:
            parts.append(self.fye_label)
        return f"{self.name} ({self.ticker}): " + "; ".join(parts)


def pretty_name(name: str) -> str:
    """EDGAR names are often upper-case ("NVIDIA CORP"); make them readable."""
    if name != name.upper():
        return name
    small = {"OF", "AND", "THE", "&"}
    keep = {"INC", "CORP", "CO", "LLC", "PLC", "LTD", "NV", "SA", "AG"}
    words = []
    for w in name.split():
        if w in small:
            words.append(w.lower())
        elif w.rstrip(".,") in keep:
            words.append(w.capitalize())
        else:
            words.append(w.capitalize() if len(w) > 3 else w)
    return " ".join(words)


def default_aliases(ticker: str, name: str) -> list[str]:
    base = re.sub(r"[.,]", "", name.lower())
    base = re.sub(
        r"\b(inc|corp|corporation|co|company|ltd|plc|holdings|group|platforms|class [a-c])\b",
        "",
        base,
    )
    core = " ".join(base.split())
    aliases = {core, core.split()[0]} if core else set()
    aliases.update(EXTRA_ALIASES.get(ticker, ()))
    aliases.discard("")
    return sorted(a for a in aliases if len(a) >= 3)


class _Registry:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.companies: tuple[Company, ...] = ()
        self.loaded_at = 0.0

    def load(self) -> tuple[Company, ...]:
        with session_scope() as s:
            rows = s.scalars(select(CompanyRow).order_by(CompanyRow.ticker)).all()
            docs = s.execute(
                select(Document.ticker, Document.fiscal_year, Document.period_end)
                .where(
                    Document.kind == "10-K",
                    Document.status == "ready",
                    Document.workspace_id.is_(None),
                )
                .order_by(Document.fiscal_year)
            ).all()
            facts = s.execute(
                select(
                    FinancialFact.ticker, func.array_agg(func.distinct(FinancialFact.fiscal_year))
                ).group_by(FinancialFact.ticker)
            ).all()
        filing_years: dict[str, list[int]] = {}
        period_ends: dict[str, dict[int, date]] = {}
        for t, fy, pe in docs:
            if t is None:
                continue
            if fy is not None:
                filing_years.setdefault(t, []).append(fy)
                if pe:
                    period_ends.setdefault(t, {})[fy] = pe
        fact_years = {t: tuple(sorted(ys)) for t, ys in facts}
        out = []
        for r in rows:
            fys = tuple(sorted(set(filing_years.get(r.ticker, []))))
            if not fys and not fact_years.get(r.ticker):
                continue  # registered but nothing ingested yet
            pes = period_ends.get(r.ticker, {})
            out.append(
                Company(
                    ticker=r.ticker,
                    name=r.name,
                    aliases=tuple(r.aliases or ()),
                    filing_years=fys,
                    fact_years=fact_years.get(r.ticker, ()),
                    fiscal_year_end=r.fiscal_year_end or "",
                    latest_period_end=pes.get(fys[-1]) if fys else None,
                    sic_description=r.sic_description or "",
                    period_ends=pes,
                )
            )
        return tuple(out)

    def get(self) -> tuple[Company, ...]:
        with self.lock:
            if not self.loaded_at or time.monotonic() - self.loaded_at > 300:
                self.companies = self.load()
                self.loaded_at = time.monotonic()
            return self.companies

    def invalidate(self) -> None:
        with self.lock:
            self.loaded_at = 0.0

    def set(self, companies: tuple[Company, ...]) -> None:
        """Install a fixed registry (tests)."""
        with self.lock:
            self.companies, self.loaded_at = companies, float("inf")


registry = _Registry()


def all_companies() -> tuple[Company, ...]:
    return registry.get()


def by_ticker() -> dict[str, Company]:
    return {c.ticker: c for c in registry.get()}


def get(ticker: str) -> Company | None:
    return by_ticker().get(ticker.upper())


def resolve(token: str) -> Company | None:
    """Ticker, full name or alias (case-insensitive) → Company."""
    t = token.strip()
    found = by_ticker().get(t.upper())
    if found:
        return found
    low = t.lower().rstrip(".")
    for c in registry.get():
        if low == c.name.lower().rstrip(".") or low in c.aliases:
            return c
    return None


def mentioned_in(text: str) -> list[Company]:
    """Companies whose ticker or alias appears in free text."""
    low = text.lower()
    found: list[Company] = []
    for c in registry.get():
        names = (c.ticker.lower(), *c.aliases)
        if any(re.search(rf"\b{re.escape(n)}\b", low) for n in names):
            found.append(c)
    return found


def coverage_text() -> str:
    companies = registry.get()
    if not companies:
        return "- (no companies indexed yet)"
    return "\n".join(f"- {c.coverage}" for c in companies)
