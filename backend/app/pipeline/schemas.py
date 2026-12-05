"""Structured-output schemas (validated by the Anthropic SDK via Pydantic)."""

from typing import Literal

from pydantic import BaseModel, Field

MetricCategory = Literal[
    "revenue",
    "net_income",
    "operating_income",
    "gross_profit",
    "cash_flow",
    "balance_sheet",
    "r_and_d",
    "sg_and_a",
    "eps",
    "tax",
    "segments",
    "business_description",
    "risk_factors",
    "general",
]


class QueryPlan(BaseModel):
    """How to answer one (already standalone) question."""

    route: Literal["retrieve", "calculate", "direct", "out_of_scope"] = Field(
        description=(
            "retrieve: facts/figures stated in filings. calculate: needs arithmetic on filing "
            "figures (growth, margins, ratios, rankings). direct: general finance concept, no "
            "filing needed. out_of_scope: company or period not covered, forecasts, or not a "
            "finance question."
        )
    )
    tickers: list[str] = Field(
        description="Tickers of covered companies the question is about. All covered tickers for "
        "cross-company questions that name none. Empty for direct."
    )
    unindexed_companies: list[str] = Field(
        description="Companies or tickers the question names that are NOT in the covered list "
        "(e.g. ['Intel']). Empty otherwise."
    )
    fiscal_years: list[int] = Field(
        description="Fiscal years the answer needs, e.g. [2023, 2024] for growth from 2023 to 2024, "
        "or the explicit list of years for 'the last 3 years' (count back from the company's latest "
        "10-K year). Empty when no period is mentioned (the latest filing is used)."
    )
    metric_category: MetricCategory = Field(
        description="Primary metric. 'general' if several metrics or unclear."
    )
    search_queries: list[str] = Field(
        description="1-3 short search queries in 10-K wording (line-item names, section names) "
        "that would find the needed passages, e.g. 'consolidated statements of operations total "
        "net sales'. Empty for direct/out_of_scope."
    )
    out_of_scope_reason: str = Field(
        description="One sentence explaining why, when route is out_of_scope; otherwise empty."
    )
