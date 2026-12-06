#!/usr/bin/env python3
"""Load fictional filings into a migrated FinRAG test database.

Run from backend with PYTHONPATH=. python scripts/mock_corpus.py.
Every fact and filing table is generated from the same annual statements.
"""

from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import select

from app.db.engine import session_scope
from app.db.models import Chunk, Company, Document, FinancialFact
from app.edgar.facts import BY_KEY, LABELS
from app.retrieval.embeddings import embed_documents

YEARS = range(2021, 2026)
MILLION = 1_000_000


@dataclass(frozen=True)
class Annual:
    revenue: int
    cost_of_revenue: int
    research_and_development: int
    sga: int
    net_income: int
    operating_cash_flow: int
    capex: int
    total_assets: int
    total_liabilities: int
    cash: int
    long_term_debt: int
    diluted_shares: int
    event: str

    def metrics(self) -> dict[str, int | float]:
        values = vars(self).copy()
        del values["event"]
        gross = self.revenue - self.cost_of_revenue
        return {
            **values,
            "gross_profit": gross,
            "operating_income": gross - self.research_and_development - self.sga,
            "stockholders_equity": self.total_assets - self.total_liabilities,
            "free_cash_flow": self.operating_cash_flow - self.capex,
            "eps_diluted": round(self.net_income / self.diluted_shares, 4),
        }


@dataclass(frozen=True)
class Issuer:
    ticker: str
    cik: int
    name: str
    alias: str
    month: int
    day: int
    business: str
    risk: str
    annuals: tuple[Annual, ...]

    def end(self, year: int) -> date:
        return date(year, self.month, self.day)


ISSUERS = (
    Issuer(
        "ZVTN",
        2_090_001_001,
        "Zevarin Thermal Systems",
        "zevarin",
        9,
        30,
        "Zevarin designs liquid-cooling modules for data centers and industrial facilities. "
        "It sells hardware through integrators and earns service revenue from maintenance contracts.",
        "Two qualified suppliers manufacture Zevarin's high-pressure pumps. Requalifying a "
        "supplier requires reliability testing and could delay new deployments.",
        (
            Annual(
                1860,
                1170,
                215,
                310,
                102,
                215,
                132,
                2400,
                1370,
                410,
                690,
                114,
                "Data-center retrofit demand offset lower industrial plant utilization.",
            ),
            Annual(
                2270,
                1405,
                250,
                350,
                171,
                330,
                190,
                2810,
                1540,
                435,
                720,
                116,
                "Service contracts expanded following the launch of remote monitoring.",
            ),
            Annual(
                2760,
                1765,
                330,
                425,
                114,
                290,
                315,
                3490,
                2085,
                392,
                1090,
                118,
                "Premium freight and a second assembly line weighed on margin and cash flow.",
            ),
            Annual(
                3200,
                1952,
                355,
                470,
                278,
                520,
                260,
                3910,
                2240,
                580,
                1140,
                120,
                "New supplier agreements reduced component costs and improved production yield.",
            ),
            Annual(
                4000,
                2240,
                410,
                590,
                490,
                780,
                420,
                4760,
                2610,
                710,
                1290,
                122,
                "High-density cooling shipments lifted sales. Zevarin began expanding its Ohio plant.",
            ),
        ),
    ),
    Issuer(
        "VRDL",
        2_090_001_002,
        "Vardell Ledger Networks",
        "vardell",
        12,
        31,
        "Vardell sells cloud reconciliation tools to regional banks and payment processors under "
        "multi-year subscription contracts with usage fees.",
        "Bank vendor reviews can delay implementations. Vardell also relies on a third-party "
        "network provider to settle transaction feeds before customers open each business day.",
        (
            Annual(
                980,
                282,
                244,
                401,
                22,
                142,
                41,
                1700,
                900,
                460,
                380,
                204,
                "Customers increased payment volumes as storefronts reopened.",
            ),
            Annual(
                1230,
                344,
                306,
                475,
                58,
                218,
                63,
                2030,
                1090,
                543,
                465,
                208,
                "Cross-selling fraud and reconciliation products improved renewal rates.",
            ),
            Annual(
                1525,
                443,
                373,
                611,
                -41,
                149,
                89,
                2390,
                1410,
                514,
                600,
                211,
                "An integration charge and migration to two cloud regions reduced profitability.",
            ),
            Annual(
                2000,
                520,
                455,
                720,
                168,
                385,
                120,
                3090,
                1800,
                792,
                810,
                215,
                "The largest processors moved onto volume-based annual contracts.",
            ),
            Annual(
                2400,
                600,
                510,
                810,
                310,
                490,
                148,
                3520,
                1875,
                900,
                790,
                219,
                "Higher transaction volumes and fewer duplicate cloud environments improved margins.",
            ),
        ),
    ),
    Issuer(
        "MKST",
        2_090_001_003,
        "Mirekstone Grid Storage",
        "mirekstone",
        1,
        31,
        "Mirekstone builds utility-scale battery storage projects and sells performance guarantees "
        "and maintenance contracts to grid operators.",
        "Project acceptance depends on grid interconnection. A delay can shift revenue to another "
        "fiscal year even after the equipment has been delivered.",
        (
            Annual(
                470,
                385,
                81,
                85,
                -91,
                -48,
                77,
                850,
                465,
                145,
                196,
                91,
                "Pilot projects operated below contracted utilization during commissioning.",
            ),
            Annual(
                660,
                541,
                96,
                105,
                -106,
                -62,
                91,
                1050,
                608,
                157,
                280,
                95,
                "Bill-of-materials shortages delayed final commissioning.",
            ),
            Annual(
                930,
                722,
                104,
                132,
                -62,
                12,
                105,
                1420,
                820,
                194,
                390,
                105,
                "New projects reached commercial operation near fiscal year-end.",
            ),
            Annual(
                1250,
                900,
                125,
                159,
                14,
                132,
                190,
                1800,
                1110,
                212,
                570,
                111,
                "Battery pack standardization lowered installation costs.",
            ),
            Annual(
                1100,
                825,
                134,
                172,
                -68,
                -55,
                210,
                2060,
                1420,
                176,
                790,
                114,
                "A delayed Nevada grid connection pushed acceptance milestones into FY2026.",
            ),
        ),
    ),
)

GROUPS = (
    (
        "Consolidated Statements of Operations",
        (
            "revenue",
            "cost_of_revenue",
            "gross_profit",
            "research_and_development",
            "sga",
            "operating_income",
            "net_income",
            "eps_diluted",
            "diluted_shares",
        ),
    ),
    ("Consolidated Statements of Cash Flows", ("operating_cash_flow", "capex")),
    (
        "Consolidated Balance Sheets",
        (
            "total_assets",
            "total_liabilities",
            "stockholders_equity",
            "cash",
            "long_term_debt",
        ),
    ),
)


def table_value(value: float, key: str) -> str:
    amount = f"{abs(value):.4f}" if key == "eps_diluted" else f"{abs(value):,.0f}"
    return f"({amount})" if value < 0 else amount


def passages(issuer: Issuer, index: int) -> list[tuple[str, str, str, str]]:
    year = YEARS[index]
    annual = issuer.annuals[index]
    sections = [
        ("1", "Business", "", issuer.business),
        ("1A", "Risk Factors", "", issuer.risk),
        (
            "7",
            "Management's Discussion and Analysis",
            "",
            (
                f"Fiscal {year} ended {issuer.end(year):%B %d, %Y}. "
                f"Revenue was ${annual.revenue:,} million. {annual.event}"
            ),
        ),
    ]
    for title, keys in GROUPS:
        column_count = 2 if title == "Consolidated Balance Sheets" else 3
        columns = list(range(index, max(-1, index - column_count), -1))
        heading = "| Metric | " + " | ".join(f"FY{YEARS[c]}" for c in columns) + " |"
        lines = [
            f"{title} (USD and shares in millions, except per-share amounts)",
            heading,
            "|---|" + "---|" * len(columns),
        ]
        for key in keys:
            cells = [table_value(issuer.annuals[c].metrics()[key], key) for c in columns]
            lines.append(f"| {LABELS[key]} | " + " | ".join(cells) + " |")
        sections.append(("8", "Financial Statements", title, "\n".join(lines)))
    return [
        (
            item,
            section,
            title,
            f"Synthetic filing · {issuer.name} ({issuer.ticker})\n{text}",
        )
        for item, section, title, text in sections
    ]


def load() -> None:
    filings = [
        (issuer, index, passages(issuer, index))
        for issuer in ISSUERS
        for index in range(len(YEARS))
    ]
    with session_scope() as session:
        tickers = [issuer.ticker for issuer in ISSUERS]
        ciks = [issuer.cik for issuer in ISSUERS]
        existing = session.scalar(
            select(Company.ticker).where(Company.ticker.in_(tickers) | Company.cik.in_(ciks))
        )
        if existing:
            raise SystemExit(
                f"Fixture company conflicts with {existing}. Use a fresh test database."
            )

        vectors = iter(embed_documents([part[3] for _, _, parts in filings for part in parts]))
        for issuer in ISSUERS:
            session.add(
                Company(
                    ticker=issuer.ticker,
                    cik=issuer.cik,
                    name=f"{issuer.name} (Synthetic)",
                    aliases=[issuer.alias],
                    exchange="Synthetic",
                    fiscal_year_end=f"{issuer.month:02}{issuer.day:02}",
                )
            )
        session.flush()
        fact_count = 0
        for issuer, index, parts in filings:
            year = YEARS[index]
            end = issuer.end(year)
            accession = f"{issuer.cik:010}-{year % 100:02}-000001"
            document = Document(
                ticker=issuer.ticker,
                kind="10-K",
                accession=accession,
                fiscal_year=year,
                period_end=end,
                filed_at=end + timedelta(days=65),
                chunk_count=len(parts),
                title=f"Synthetic {issuer.name} FY{year} 10-K",
                source_url=f"https://finrag-fixtures.invalid/{issuer.ticker.lower()}/{year}/10-k",
            )
            session.add(document)
            session.flush()
            for position, (item, section, title, text) in enumerate(parts):
                session.add(
                    Chunk(
                        id=f"mock-{issuer.ticker.lower()}-{year}-{position}",
                        document_id=document.id,
                        ticker=issuer.ticker,
                        fiscal_year=year,
                        position=position,
                        item=item,
                        section_name=f"Item {item}. {section}",
                        chunk_type="table" if title else "prose",
                        table_name=title,
                        text=text,
                        embedding=next(vectors),
                    )
                )
            for key, value in issuer.annuals[index].metrics().items():
                definition = BY_KEY.get(key)
                unit = definition.unit if definition else "USD"
                session.add(
                    FinancialFact(
                        ticker=issuer.ticker,
                        metric=key,
                        label=LABELS[key],
                        fiscal_year=year,
                        period_start=None
                        if definition and definition.instant
                        else issuer.end(year - 1) + timedelta(days=1),
                        period_end=end,
                        value=value if unit == "USD/shares" else value * MILLION,
                        unit=unit,
                        concept=definition.concepts[0] if definition else "derived",
                        accession=accession,
                        form="10-K",
                    )
                )
                fact_count += 1
    print(
        f"Loaded {len(ISSUERS)} synthetic companies, {len(filings)} filings, "
        f"{sum(len(parts) for _, _, parts in filings)} passages, and {fact_count} facts."
    )


if __name__ == "__main__":
    load()
