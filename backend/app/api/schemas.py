"""Response and request models — the API contract (exported to OpenAPI → TypeScript)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.config import settings

# ── shared ──────────────────────────────────────────────────────────────────


class Ok(BaseModel):
    ok: bool = True


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str | None = None
    fields: list[dict[str, str]] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


# ── auth / usage ────────────────────────────────────────────────────────────


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=200)


class UserOut(BaseModel):
    id: str
    kind: Literal["anonymous", "account"]
    role: Literal["user", "admin"]
    email: str | None
    can_ingest: bool


class ApiKeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class ApiKeyOut(BaseModel):
    id: int
    name: str
    prefix: str
    created_at: str | None = None
    last_used: str | None = None


class ApiKeyCreated(ApiKeyOut):
    key: str = Field(description="Shown once. Send as `Authorization: Bearer <key>`.")


class UsageOut(BaseModel):
    questions_today: int
    quota: int | None
    remaining: int | None
    cost_today_usd: float
    resets_at: str


# ── sessions & answers ──────────────────────────────────────────────────────


class SessionCreate(BaseModel):
    title: str | None = Field(None, max_length=120)


class TitleUpdate(BaseModel):
    title: str = Field(max_length=120)


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


class SessionDocuments(BaseModel):
    document_ids: list[int] = Field(max_length=20)


class SessionOut(BaseModel):
    session_id: str
    title: str | None
    shared: bool = False
    featured: bool = False
    created_at: str | None
    last_active: str | None


class SessionCreated(BaseModel):
    session_id: str
    created_at: str | None


class Citation(BaseModel):
    n: int
    chunk_id: str
    company: str
    ticker: str
    fiscal_year: int | None = None
    section_name: str | None = None
    table_name: str | None = None
    chunk_type: str | None = None
    source_url: str | None = None
    period_end: str | None = None
    quotes: list[str] = []


class ComputationInput(BaseModel):
    label: str
    value: float
    source: str | None = None


class Computation(BaseModel):
    operation: str
    inputs: list[ComputationInput]
    result: float
    result_label: str | None = None
    display: str
    inputs_verified: bool | None = None


class FigureCheck(BaseModel):
    text: str
    kind: str
    value: float
    status: Literal["verified", "computed", "given", "unverified"]
    source: str | None = None


class Verification(BaseModel):
    status: Literal["verified", "partial", "unverified", "no_figures", "not_applicable"] | None = (
        None
    )
    total: int = 0
    verified: int = 0
    computed: int = 0
    unverified: int = 0
    figures: list[FigureCheck] = []


class ChunkSource(BaseModel):
    chunk_id: str
    company: str | None = None
    ticker: str | None = None
    fiscal_year: int | None = None
    section_name: str | None = None
    item_number: str | None = None
    chunk_type: str | None = None
    table_name: str | None = None
    rerank_score: float | None = None
    source_url: str | None = None
    period_end: str | None = None
    document_id: int | None = None


class ChartPoint(BaseModel):
    x: str
    y: float


class ChartSeries(BaseModel):
    name: str
    points: list[ChartPoint]


class Chart(BaseModel):
    title: str
    metric: str
    unit: str
    series: list[ChartSeries]


class NodeUsage(BaseModel):
    node: str
    effort: str | None = None
    latency_ms: int
    input_tokens: int
    output_tokens: int


class Usage(BaseModel):
    llm_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    llm_latency_ms: int = 0
    latency_ms: int = 0
    by_node: list[NodeUsage] = []


AnswerSource = Literal["generated", "direct", "refusal", "withheld", "no_evidence", ""]


class QueryResponse(BaseModel):
    raw_question: str
    resolved_question: str
    question_was_resolved: bool
    final_answer: str
    answer_source: AnswerSource
    error_message: str | None
    cache_hit: bool
    route: str
    tickers: list[str]
    confidence: str
    citations: list[Citation]
    computations: list[Computation]
    verification: Verification
    chunk_sources: list[ChunkSource]
    chart: Chart | None = None
    suggested_tickers: list[str] = []
    replayed: bool = False  # shown from an earlier identical question (daily budget reached)
    usage: Usage


class TurnDetails(BaseModel):
    answer_source: AnswerSource | None = None
    citations: list[Citation] = []
    computations: list[Computation] = []
    verification: Verification | None = None
    confidence: str | None = None
    chunk_sources: list[ChunkSource] = []
    cache_hit: bool | None = None
    replayed: bool = False
    chart: Chart | None = None
    suggested_tickers: list[str] = []
    usage: Usage | None = None


class TurnOut(BaseModel):
    turn_id: int
    turn_number: int
    raw_question: str
    resolved_question: str
    route: str
    companies: list[str]
    final_answer: str
    error_message: str | None
    details: TurnDetails
    created_at: str | None


# ── sources / documents ─────────────────────────────────────────────────────


class ChunkOut(BaseModel):
    chunk_id: str
    text: str
    metadata: dict[str, Any]


class ChunkContext(BaseModel):
    chunk: ChunkOut
    before: list[ChunkOut]
    after: list[ChunkOut]


class Deleted(BaseModel):
    threads: int
    documents: int


class ShowcaseItem(BaseModel):
    token: str
    title: str | None
    turn: TurnOut


class ShareOut(BaseModel):
    token: str


class SharedThread(BaseModel):
    title: str | None
    created_at: str | None
    turns: list[TurnOut]


class Stats(BaseModel):
    companies: int
    filings: int
    passages: int
    facts: int


class DocumentOut(BaseModel):
    id: int
    title: str
    filename: str | None
    status: Literal["processing", "ready", "failed"]
    error: str | None
    chunks: int
    created_at: str | None


class DocumentCreated(DocumentOut):
    job_id: int


# ── companies / jobs ────────────────────────────────────────────────────────


class AddCompany(BaseModel):
    ticker: str = Field(min_length=1, max_length=12, pattern=r"^[A-Za-z0-9.\-]+$")
    years: int = Field(default=settings.ingest_default_years, ge=1, le=10)
    force: bool = False


class CompanyOut(BaseModel):
    ticker: str
    name: str
    sector: str
    fiscal_year_end: str
    filing_years: list[int]
    figures_years: list[int]
    latest_period_end: str | None


class FilingOut(BaseModel):
    fiscal_year: int | None
    period_end: str | None
    filed_at: str | None
    accession: str | None
    url: str | None
    chunks: int


class SectionCount(BaseModel):
    section: str
    chunks: int


class CompanyDetail(CompanyOut):
    filings: list[FilingOut]
    sections: list[SectionCount]
    metrics: dict[str, str]


class RegistrantOut(BaseModel):
    ticker: str
    name: str
    cik: int
    indexed: bool


class FactPoint(BaseModel):
    fiscal_year: int
    period_end: str
    value: float
    unit: str
    accession: str


class FactsOut(BaseModel):
    ticker: str
    labels: dict[str, str]
    series: dict[str, list[FactPoint]]


class JobOut(BaseModel):
    id: int
    kind: str
    payload: dict[str, Any]
    status: Literal["queued", "running", "succeeded", "failed"]
    stage: str
    progress: float
    message: str
    error: str | None
    result: dict[str, Any]
    attempts: int
    created_at: str | None
    started_at: str | None
    finished_at: str | None


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    database: str | None = None  # only checked by /ready


# ── admin ───────────────────────────────────────────────────────────────────


class MetricsSummary(BaseModel):
    questions: int
    errors: int
    cost_usd: float
    cache_hit_rate: float | None
    verified_rate: float | None
    latency_p50_ms: int | None
    latency_p95_ms: int | None
    answer_sources: dict[str, int]
    verification: dict[str, int]
    replayed: int


class MetricsDay(MetricsSummary):
    day: str


class MetricsTotals(MetricsSummary):
    active_visitors: int
    accounts: int
    documents: int


class FailedJob(BaseModel):
    id: int
    kind: str
    message: str
    attempts: int
    finished_at: str | None


class Budget(BaseModel):
    daily_usd: float
    spent_today_usd: float


class Metrics(BaseModel):
    days: int
    totals: MetricsTotals
    series: list[MetricsDay]
    jobs: dict[str, int]
    failed_jobs: list[FailedJob]
    budget: Budget
