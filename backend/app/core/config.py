"""
Application settings, read from environment variables and the repo-root .env.

Every tunable lives here. Import `settings` (or call `get_settings()`) — never
read os.environ directly elsewhere.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ── Runtime ──────────────────────────────────────────────────────────
    environment: str = "development"  # development | production | test
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    # ── Anthropic — every LLM call uses this key and model ─────────────────
    anthropic_api_key: str | None = None
    anthropic_max_retries: int = 3
    llm_model: str = "claude-haiku-5-5"
    llm_max_tokens: int = 16000  # ceiling only; thinking + answer tokens count toward it

    # Effort per node (low | medium | high | xhigh | max)
    effort_planner: str = "low"  # route + entities + search queries (structured output)
    effort_resolver: str = "low"  # follow-up rewriting
    effort_direct: str = "low"  # concept questions, no retrieval
    effort_answer: str = "medium"  # grounded answer with citations + compute tool

    # Pricing for cost reporting (USD per million tokens, Haiku 5.5 ≤100K-token prompts)
    price_input_per_mtok: float = 0.10
    price_output_per_mtok: float = 0.50

    # ── Accounts, limits, budgets ────────────────────────────────────────
    secret_key: str | None = None  # signs session cookies; generated into data/ if unset (dev)
    admin_emails: list[str] = []  # these accounts are admins; if empty, the first account is
    allow_public_ingest: bool | None = None  # anyone may add companies (default: dev yes, prod no)
    quota_anonymous: int = 20  # questions per day for visitors without an account
    quota_user: int = 200  # questions per day for signed-in users (admins unlimited)
    ip_questions_per_minute: int = 10
    ip_anonymous_questions_per_day: int = 60  # all visitors without an account on one IP
    ip_logins_per_minute: int = 10  # sign-in and register attempts per IP
    visitor_retention_days: int = 30  # visitors who never saved anything are deleted after this
    daily_budget_usd: float = 10.0  # all users together, per UTC day; 0 = no cap
    max_question_chars: int = 1000
    max_upload_mb: int = 20
    max_json_kb: int = 64  # request bodies other than uploads

    # ── Operations ───────────────────────────────────────────────────────
    web_dist: Path | None = None  # built frontend to serve from the API (set in the Docker image)
    alert_webhook_url: str | None = None  # Slack/Discord-compatible incoming webhook
    sentry_dsn: str | None = None  # error reporting (optional; needs the sentry-sdk extra)
    alert_cooldown_seconds: int = 600  # same alert at most once per this window

    # ── Database (Postgres + pgvector: chunks, facts, sessions, cache, jobs) ──
    database_url: str = "postgresql+psycopg://finrag@localhost:5433/finrag"
    db_pool_size: int = 5

    # ── SEC EDGAR ingestion ──────────────────────────────────────────────
    # SEC requires a User-Agent naming you and a contact email, e.g. "Acme Research ops@acme.com".
    sec_user_agent: str | None = None
    sec_max_requests_per_second: float = 8.0  # SEC limit is 10
    ingest_default_years: int = 5
    seed_tickers: list[str] = [  # 30 well-known companies across sectors (the demo corpus)
        # technology & communication
        "AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "NFLX", "ADBE", "CRM", "INTC", "AMD",
        "ORCL",
        # financials
        "JPM", "BAC", "V", "MA", "BRK-B",
        # healthcare
        "JNJ", "UNH", "PFE", "LLY",
        # consumer
        "TSLA", "WMT", "KO", "PEP", "NKE", "MCD", "DIS",
        # energy & industrials
        "XOM", "CAT",
    ]  # fmt: skip
    seed_years: int = 5
    worker_in_process: bool = False  # run the ingestion worker inside the API process
    worker_poll_seconds: float = 2.0

    # ── Retrieval ────────────────────────────────────────────────────────
    embedding_model: str = "sentence-transformers/all-mpnet-base-v2"
    embedding_dim: int = 768  # must match the vector column (migration 0001)
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    rerank_enabled: bool = True
    rerank_weight: float = 0.5  # reranker's vote relative to the fused order (0 = off)
    chunk_tokens: int = 300  # prose chunk target (embedding model reads ~384 word pieces)
    table_chunk_tokens: int = 700  # tables split by rows above this
    candidates_per_query: int = 40  # vector + BM25 candidates per search query
    rerank_pool: int = 60  # fused candidates sent to the cross-encoder
    chunks_single_company: int = 8  # chunks given to the answer model
    chunks_per_company_multi: int = 5
    low_confidence_score: float = 0.0  # top rerank logit below this → low-confidence warning
    max_tool_rounds: int = 4
    max_repairs: int = 1

    # ── Sessions & cache ─────────────────────────────────────────────────
    context_window: int = 5
    cache_similarity_threshold: float = 0.88

    # ── Paths ────────────────────────────────────────────────────────────
    data_dir: Path = Field(default=REPO_ROOT / "data")  # EDGAR download cache, local Postgres

    @field_validator("anthropic_api_key", "sec_user_agent", "alert_webhook_url", "sentry_dsn")
    @classmethod
    def _unset_placeholders(cls, value: str | None) -> str | None:
        """Values copied unchanged from .env.example count as not configured."""
        if value is None or not value.strip():
            return None
        lowered = value.lower()
        if lowered.startswith("your_") or "yourcompany.com" in lowered:
            return None
        return value.strip()

    @field_validator("database_url")
    @classmethod
    def _psycopg_driver(cls, url: str) -> str:
        """Accept the plain postgres:// URLs hosting providers hand out."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix) :]
        return url

    @property
    def edgar_cache_path(self) -> Path:
        return self.data_dir / "edgar"

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def public_ingest(self) -> bool:
        return (
            self.allow_public_ingest
            if self.allow_public_ingest is not None
            else not self.is_production
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
