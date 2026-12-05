# FinRAG → Production Roadmap

Turning a college RAG demo into a financial research tool people actually use, and a flagship portfolio piece.

> **Status (5 December 2026): all seven phases are complete, and the QA pass is done.** This page
> is the original plan, kept as written. Where the build went a different way:
> - **Background work:** a job queue in Postgres (`SELECT … FOR UPDATE SKIP LOCKED`, heartbeats),
>   not Redis + `arq`. Rate limits are in-process. There is no Redis.
> - **Hosting:** one Docker image (API, web app and worker) on Render or Fly.io with Postgres +
>   pgvector, not a split Vercel/Upstash setup.
> - **LLM client:** `backend/app/core/llm.py` and the pipeline in `backend/app/pipeline/`, not `tools/llm.py`.
>
> What was built in each phase: [docs/phases/](phases/). Current state and open items:
> [STATUS.md](STATUS.md).

**Where we are:** 9 companies, one year (2024), a pre-built corpus, Haiku 5.5 behind a LangGraph pipeline built around the weaknesses of small free models, SQLite + Chroma + a pickled BM25 index, a single chat screen, no deployment.

**Where we're going:** any US-listed company and any filing year, pulled live from SEC EDGAR. Answers stream in with sentence-level citations, verified figures and charts. It's deployed, monitored, measured, and has a landing page and case study.

---

## Guiding decisions

| Decision | Choice | Why |
|---|---|---|
| LLM | Claude Haiku 5.5 for every call, one key (`tools/llm.py`) | Already done. Cheap enough to run a public demo. |
| Orchestration | Keep LangGraph, drop LangChain wrappers | The graph is a real, recognisable pattern. The wrappers add nothing on top of the Anthropic SDK. |
| Structured output | Claude structured outputs (JSON schema) | Replaces regex parsing in `output_parsers.py` and removes a whole class of bugs. |
| Grounding | Claude citations + a deterministic number check | Replaces "an LLM checks another LLM". Every figure is traced to a source span in code. |
| Numbers | SEC XBRL "company facts" for financial metrics, filing text for narrative | XBRL gives exact reported values. Text search is only needed for the *why*. |
| Storage | One Postgres: pgvector (vectors) + full-text search (BM25-style) + app tables | Replaces Chroma + SQLite + the pickle. One thing to back up, scale and host. |
| Embeddings | Keep local `sentence-transformers` (runs on the server) | No second API key; all LLM calls stay on Anthropic. |
| Background work | Redis + `arq` worker | Ingestion takes minutes and must not block the API. |
| Frontend | React + TypeScript + Vite, **Tailwind + shadcn/ui (Radix)**, TanStack Query, Recharts | Accessible components, consistent design system, much less hand-written CSS. |
| Hosting | Docker everywhere; Fly.io/Railway (API + worker), Vercel (frontend), Neon/Supabase (Postgres), Upstash (Redis) | Cheap, quick to set up, has preview deploys. |

**Estimates** assume one full-time developer working with Claude Code. Total ≈ 10–12 weeks. Every phase ends with something you can demo, and the project is never left half-migrated.

---

## Phase 0 — Foundation and cleanup (week 1)

**Goal:** a clean, professional codebase that a senior engineer would be comfortable opening.

**Remove**
- `tools/__init__.py` `sys.modules` aliasing shim → fix the imports properly.
- Committed binaries: `bm25_index.pkl`, `session_data.db` (remove from git history going forward; add to `.gitignore`).
- `langchain`, `langchain-community`, `langchain-groq`, `pymupdf` (unused), the old Groq naming everywhere.
- Llama-era prompt crutches (long "do NOT…" lists, few-shot examples written for 8B models). Re-tune them in Phase 1, measured against the eval set.

**Fix the known bugs**
- CORS blocks `PUT /sessions/{id}/title` (only GET/POST allowed). Frontend ignores the failed response.
- `retrieval_cache` `CREATE TABLE` lacks `metric_category` → a fresh database breaks caching.
- `requirements.txt` missing `rank_bm25`, `docling`, `numpy`. LangChain/LangGraph pins are ~2 years old.

**Restructure**
```
backend/
  app/
    api/            # FastAPI routers (sessions, query, companies, ingest, health)
    core/           # settings (pydantic-settings), logging, errors, llm.py
    pipeline/       # LangGraph: state, nodes/, edges, graph
    retrieval/      # hybrid search, rerank, fusion
    ingestion/      # EDGAR client, parsers, chunker, embedder
    db/             # SQLAlchemy models, Alembic migrations
    workers/        # arq jobs
  tests/
  pyproject.toml    # uv-managed, pinned
frontend/
docs/
docker-compose.yml
```
- `pyproject.toml` + `uv` lockfile; `ruff` (lint + format), `mypy` (strict on `core/`, `pipeline/`).
- Settings from env via `pydantic-settings`. Structured JSON logging with a request ID on every line.
- Pre-commit hooks. A GitHub Actions workflow runs lint, type checks and unit tests.

**Done when:** `uv run pytest` and `npm run build` pass in CI, no files are imported through aliases, and the app runs exactly as it does today.

---

## Phase 1 — An answer engine built for Claude (weeks 2–3)

**Goal:** answers that are more accurate, faster and provably grounded, with numbers to back that up.

### 1.1 Build the eval harness first
- `evals/golden.jsonl`: 80–100 questions with expected answers, covering single metrics, multi-company comparisons, growth calculations, risk-factor narratives, follow-ups, trick questions (unsupported company or year → must refuse honestly).
- `evals/run.py`: measures **answer accuracy** (number within tolerance), **citation precision** (each cited span really supports its claim), **refusal correctness**, **p50/p95 latency**, **cost per query** (from `response.usage`).
- Record a baseline of the current pipeline before changing anything. Every later change has to beat it.

### 1.2 Simplify the graph
| Today | After |
|---|---|
| 2 router calls + regex parsing | **1 call with a structured-output schema**: `{route, companies[], years[], metrics[], metric_category}` |
| grade → rewrite → retrieve loop (up to 3×) | Retrieval improved instead (1.3). At most **one** query-expansion retry, only when retrieval comes back empty. |
| LLM extracts numbers → Python computes | Claude calls a **`compute` tool** (strict schema). The arithmetic stays deterministic in Python. |
| 8B "hallucination check" LLM call | **Citations API**: chunks passed as `document` blocks with `citations.enabled`. Then a **deterministic verifier** checks that every number in the answer appears in a cited span (normalising "$391.0 billion" ↔ "391,035"). |
| Retry generate up to 3× on failure | One repair attempt that sends back the list of failed figures; otherwise an honest failure |

### 1.3 Better retrieval
- Metadata filters for **company + fiscal year + filing item** (Item 7 MD&A, Item 8 statements, Item 1A risks) taken from the router output.
- Hybrid search (vector + full-text) → **Reciprocal Rank Fusion** (keep the existing logic) → **rerank** the top 30 with a local cross-encoder (`bge-reranker-base`) → top 8.
- Table-aware chunks: keep table rows together with their column headers (the current header trick, made formal).

### 1.4 Use the API well
- Prompt caching on the system prompts and tool definitions.
- Per-node `effort` tuned against the eval, not guessed.
- Typed error handling (`RateLimitError`, `APIConnectionError`, refusal) mapped to clear messages for the user.

**Done when:** the eval scorecard beats the baseline on accuracy and citation precision, average latency is down at least 40%, and every answer sentence carries a citation.

---

## Phase 2 — Data platform: any company, any year (weeks 4–5)

**Goal:** move from a fixed demo corpus to a live research tool.

### 2.1 Postgres becomes the single store
- Tables: `companies`, `filings`, `chunks` (text, `vector(768)`, `tsvector`, item, page, table flag), `financial_facts`, `sessions`, `turns`, `query_traces`, `answer_cache`, `users`.
- `pgvector` HNSW index plus a GIN full-text index. Alembic migrations. A one-off script migrates the existing 3,063 chunks.
- Chroma, the pickle and SQLite are gone after this phase.

### 2.2 SEC EDGAR ingestion
- Ticker → CIK lookup (`company_tickers.json`). Filing index for 10-K (later 10-Q, 8-K).
- Download the primary HTML document and parse it with a structure-aware HTML parser (filings are HTML, so Docling/PDF isn't needed for EDGAR). Detect Item boundaries and tables.
- **XBRL Company Facts API** → `financial_facts` (Revenue, NetIncome, OperatingIncome, R&D, EPS, Assets, Cash flow…, per fiscal year, with units). Metric questions are answered from here first, with a link to the filing.
- Follow SEC rules: a descriptive User-Agent, at most 10 requests per second, cache raw downloads.
- `arq` jobs: `ingest_company(ticker, years)` with progress stages (download → parse → chunk → embed → index), retries, and idempotency (re-running a filing replaces its rows).

### 2.3 Users bring their own documents (paid-tool feature)
- Upload PDF/DOCX/HTML → same pipeline, scoped to a private "workspace" collection.
- Lets agency clients point the tool at their own reports. This is the bridge from portfolio demo to product.

**Done when:** a user types any ticker, ingestion runs in the background with visible progress, and they can then ask about any of that company's last five 10-Ks. Year-over-year questions work.

---

## Phase 3 — API, streaming and accounts (week 6)

**Goal:** a production-grade backend contract that the new UI is built against.

- **API under `/api/v1`**, with OpenAPI docs and a typed client generated for the frontend (`openapi-typescript`).
- **Server-Sent Events** on `POST /api/v1/sessions/{id}/query`:
  - `stage` events: `resolving → routing → retrieving (n passages) → computing → verifying (k/k figures) → done`
  - `answer` event: the **verified** answer with its citations (still never shows unverified text)
  - `chart` event: structured series when the question is comparative or covers several years
  - `trace` event: tokens, cost, latency for each node
- **Async** FastAPI + async SQLAlchemy. No blocking calls in request handlers.
- **Auth:** email magic link or Google OAuth (Clerk or Auth.js). Each user has their own sessions and workspaces. A demo mode allows anonymous use with a quota.
- **Rate limiting and budgets:** per-user and per-IP limits (Redis), a daily token budget, and an input length cap.
- **Errors:** one consistent error format `{code, message, request_id}`.
- **Answer cache:** keep the semantic cache idea, keyed on (structured route output + embedding), stored in Postgres, invalidated when a filing is re-ingested.

**Done when:** the frontend runs entirely on the generated client, streams stages live, and anonymous demo users are limited by quota.

---

## Phase 4 — UI/UX redesign (weeks 7–9)

**Goal:** an interface that looks like a funded fintech product, not a chat clone, and that shows off what the system can actually do.

### 4.1 Design system
- **Brand:** your agency's typography and colour. One primary accent plus proper semantic colours (verified = green, warning = amber, failure = red). Today everything is grey, which hides the system's best feature: verification.
- **Light and dark themes**, design tokens in Tailwind config. Tabular figures (`font-variant-numeric: tabular-nums`) for all numbers.
- shadcn/ui components (Dialog, Command, Tabs, Tooltip, Sheet, Toast) → accessible by default.
- Replace ~1,700 lines of CSS modules and all inline styles.

### 4.2 Information architecture
```
/                 Landing page (what it is, live demo CTA, how it works, scorecard)
/app              Research workspace
/app/c/:ticker    Company page (key metrics, charts, filings, "ask about this company")
/app/compare      Side-by-side company comparison
/app/s/:session   A saved research thread
/app/library      Ingested companies + uploaded documents, ingestion status
/settings         Account, usage, API budget
```

### 4.3 Research workspace (the main screen)
- **Three panes:** threads (left), answer (centre), **evidence panel** (right) showing the cited passages and the filing viewer.
- **Answer cards** instead of chat bubbles: headline figure, explanation, inline citation chips `[1]`. Hovering a chip shows the exact quoted span; clicking it opens the filing in the evidence panel **scrolled to the span and highlighted**.
- A **verification badge** on each answer: "4/4 figures verified against source" (expands to show each figure → its source).
- **Live pipeline timeline** driven by SSE stages. It replaces the spinner and doubles as the "how it works" demo.
- **Charts** (Recharts) for comparisons and multi-year trends, with download as PNG/CSV.
- **Composer:** company and year chips (`@AAPL`, `FY2023`) with autocomplete, plus suggested follow-up questions after each answer.
- **Command palette** (⌘K): jump to company, new thread, switch theme.
- **Export:** a thread to PDF/Markdown; a share link (read-only).
- **Trace drawer** (power users and demo): node-by-node timing, tokens, cost.

### 4.4 Quality bar
- Responsive down to a 375px screen (the evidence panel becomes a bottom sheet).
- WCAG AA contrast, full keyboard navigation, visible focus, screen-reader labels.
- Empty, loading (skeletons), error and offline states designed for every view.
- Performance: route-level code splitting, Lighthouse ≥ 90.

**Done when:** a first-time visitor can land, run the demo, see a cited and verified answer with a chart, and click through to the exact line in the 10-K in under 60 seconds.

---

## Phase 5 — Production hardening (week 10)

**Goal:** safe to leave running in public and safe to hand to a client.

- **Containers:** multi-stage Dockerfiles (API, worker, frontend), `docker-compose.yml` for local development (Postgres, Redis, API, worker, web).
- **CI/CD:** GitHub Actions → lint, types, unit, integration (with a Postgres service), **eval smoke test** (20-question subset, blocks the merge on regression), Playwright end-to-end tests → deploy to staging on merge, to production on tag. Preview deploys for PRs.
- **Observability:** OpenTelemetry traces (API → graph nodes → Anthropic calls), Sentry for errors front and back, a dashboard of latency, error rate, cost per day and cache hit rate.
- **Security:**
  - Secrets only in the host's secret store.
  - CORS locked to the real domain, security headers, request size limits.
  - **Prompt-injection defence:** filing text and uploads are untrusted. Keep them in document blocks, never in system prompts, and have the verifier reject answers whose figures aren't in the sources.
  - Uploaded files: type and size checks, a malware scan, per-user isolation.
  - Dependency scanning (Dependabot).
- **Reliability:** health/readiness endpoints, graceful shutdown, a dead-letter queue for failed ingestion jobs, nightly Postgres backups, a runbook in `docs/`.
- **Cost controls:** a global daily spend cap with alerting. When over budget, demo mode falls back to cached answers.

**Done when:** a one-command deploy works, alerts fire on errors and overspend, and a restore from backup has been tested once.

---

## Phase 6 — Portfolio and launch (weeks 11–12)

**Goal:** make the work visible and credible to agency clients.

- **Landing page:** a hero with a live example answer, a "How it works" section with an animated pipeline diagram, the eval scorecard (accuracy, citation precision, p95 latency, cost per answer), the tech stack, and a CTA to try it.
- **Case study** on the agency site: problem → constraints → architecture → key decisions (the table at the top of this file) → results with numbers → what's next.
- **A 90-second demo video:** type a ticker → ingestion → ask a comparison → chart → click a citation → highlighted filing line.
- **README rewrite:** screenshots/GIF, an architecture diagram, one-command local start, a link to the eval results.
- **Seed data:** pre-ingest around 30 well-known companies over 5 years, so the demo is instant.
- **Legal:** "not financial advice" disclaimer, privacy policy (uploads), SEC data attribution.
- **Optional extras later:** 10-Q/8-K support, watchlists with "new filing" email alerts, a Slack bot, a public API with keys.

**Done when:** the live URL, case study, video and README are published and linked from the agency portfolio.

---

## Timeline at a glance

| Phase | Weeks | You can demo |
|---|---|---|
| 0 Foundation | 1 | Same app, clean repo, green CI |
| 1 Answer engine | 2–3 | Cited, verified answers + eval scorecard |
| 2 Data platform | 4–5 | Any ticker, any year, live ingestion |
| 3 API & streaming | 6 | Live pipeline stages, accounts, quotas |
| 4 UI/UX redesign | 7–9 | The new product experience |
| 5 Hardening | 10 | Deployed, monitored, secured |
| 6 Launch | 11–12 | Landing page, case study, video |

## Running costs (rough, for a public demo)
- Claude Haiku 5.5 ($0.10 / $0.50 per million tokens): a full answer (4–5 calls, ~8k tokens of context each) costs about **$0.002–0.005**. That's ~1,000 demo queries for a few dollars.
- Hosting: ~$0–40/month on free/hobby tiers (Neon, Upstash, Vercel, a small Fly/Railway instance with enough RAM for the embedding and rerank models).
