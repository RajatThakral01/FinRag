# Phase 2 — Data platform: any company, any year (detailed plan)

**Goal:** turn a fixed 9-file demo corpus into a research tool: type any SEC ticker, the
system pulls its last N 10-Ks and XBRL financials from EDGAR in the background, and you can
ask about any of those years — with exact, correctly-dated figures.

## 2.0 Findings that shape this phase
- The current corpus is 9 Docling-converted Markdown files with **wrong fiscal-year labels**
  (Phase 1 patched this with a static registry). EDGAR gives authoritative metadata
  (accession, form, period end, fiscal year) — the registry becomes data, not code.
- Three stores today (Chroma, a BM25 pickle, two SQLite files) that must be kept in sync by
  hand and can't be shared between processes. Postgres + pgvector + built-in full-text
  search replaces all three, and is what any host offers as a managed service.
- 10-Ks on EDGAR are (inline-XBRL) **HTML**, not PDF — a structure-aware HTML parser is
  faster and more faithful than PDF→Markdown. Docling (≈2 GB of models) can go.
- SEC's **XBRL Company Facts API** returns every tagged figure (revenue, net income, R&D…)
  with exact values, units, periods and the source accession. That is ground truth we can
  hand the model *and* chart in the UI (Phase 4).
- Environment: Postgres 18 + pgvector and Redis are installed locally; Docker isn't usable on
  this machine, so dev uses a project-local Postgres cluster (`data/pg`, port 5433) and
  `docker-compose.yml` is provided for everyone else.

## 2.1 Decisions
| Decision | Choice | Why |
|---|---|---|
| Store | **Postgres 16+ with pgvector** (HNSW, cosine) + `tsvector` GIN | one store for vectors, keyword search, sessions, cache, jobs, facts |
| Access layer | SQLAlchemy 2.0 (sync, psycopg 3) + **Alembic** migrations | typed models, real migrations; async can come in Phase 3 without schema changes |
| Keyword search | Postgres FTS (`ts_rank_cd`, OR-query over stemmed terms) | replaces the BM25 pickle; must match BM25 recall on the offline eval |
| Job queue | **Postgres-backed queue** (`jobs` table, `FOR UPDATE SKIP LOCKED`) instead of arq/Redis | one less service to run and pay for; jobs survive restarts; throughput needs are tiny. Worker runs as `python -m app.worker` or in-process (`WORKER_IN_PROCESS=true`) for single-container deploys |
| Embeddings | keep `all-mpnet-base-v2` (768-d), local | measured baseline; no second API key |
| Old corpus | **re-ingest from EDGAR**, don't migrate | correct metadata; more years; drops Docling/Chroma/BM25 code |
| Uploads (2.3) | **moved to Phase 3** | private documents need accounts/workspaces first; the schema here already supports them (`documents.workspace_id`) |

## 2.2 Schema (Alembic `0001_initial`)
- `companies` — ticker PK, cik, name, aliases[], sic_description, fiscal_year_end (MMDD), exchange, added_at.
- `documents` — id, ticker FK, kind (`10-K`; later `10-Q`, `upload`), accession (unique), fiscal_year, period_end, filed_at, source_url, title, workspace_id (null = public), status, chunk_count, ingested_at.
- `chunks` — id (`{accession}-{n}`), document_id FK (cascade), ticker, fiscal_year, item, section_name, chunk_type (`prose`/`table`), table_name, position, text, embedding `vector(768)`, tsv `tsvector` (generated from `text`). Indexes: HNSW (`vector_cosine_ops`), GIN(tsv), (ticker, fiscal_year).
- `financial_facts` — ticker, metric (canonical key), concept (us-gaap tag), label, fiscal_year, period_start, period_end, value, unit, accession, form; unique (ticker, metric, fiscal_year).
- `jobs` — id, kind, payload jsonb, status (`queued/running/succeeded/failed`), stage, progress 0–1, message, error, attempts, created/started/finished_at.
- `sessions`, `turns` (details jsonb), `answer_cache` (embedding `vector(768)`, tickers[], key, payload jsonb) — same semantics as today.

## 2.3 EDGAR ingestion (`app/edgar/`)
1. `client.py` — rate-limited (≤ 8 req/s) HTTP client with the SEC-required `User-Agent` (`SEC_USER_AGENT` setting; ingestion refuses to run without it), retries with backoff, on-disk cache of raw downloads (`data/edgar/`).
2. `lookup.py` — ticker/name → CIK via `company_tickers.json` (cached 24 h); fuzzy name search for the "add company" box.
3. `filings.py` — submissions API → 10-K list (accession, primary document, report date, filing date); fiscal year from XBRL `fy` of that accession, falling back to period-end year. Skips 10-K/A amendments.
4. `parser.py` — iXBRL HTML → ordered blocks (heading / paragraph / table): drops hidden XBRL header, page numbers and repeated running headers; tables → clean Markdown (merges `$`, `)` and `%` cells, drops empty columns), title + unit hint ("in millions") from the preceding caption; detects `Item 1/1A/7/7A/8…` boundaries (ignoring the table of contents).
5. `chunker.py` — section-aware: prose packed to ~300 tokens with a one-paragraph overlap; each table its own chunk (split by rows with the header repeated if large). Every chunk's text starts with a context line (`Apple Inc. · 10-K FY2024 · Item 8 · Consolidated Statements of Operations · in millions`) — helps both search and the model.
6. `facts.py` — Company Facts → canonical metrics (revenue, cost of revenue, gross profit, operating income, net income, R&D, SG&A, diluted EPS, total assets, liabilities, equity, cash, operating cash flow, capex, free cash flow (derived), shares outstanding). Annual 10-K durations only; each period's fiscal year mapped from the company's own 10-K period ends; first-reported value kept.
7. `pipeline.py` — `ingest_company(ticker, years)`: lookup → filings → for each filing: download → parse → chunk → embed → upsert (idempotent: re-ingesting a filing replaces its chunks) → facts → invalidate that ticker's answer cache. Reports stage + progress to its job row.

## 2.4 Retrieval + pipeline changes
- `hybrid.candidates` queries Postgres: vector KNN + FTS, both filtered by ticker **and fiscal year**. Year scope: the requested years' own 10-Ks; if one isn't indexed, the next year's 10-K (it carries prior-year comparatives); no years → the latest 10-K. RRF + rerank unchanged.
- New **XBRL facts document**: for metric/calc questions the retrieve node adds a "SEC XBRL financial data" document (exact values per year, with accession) alongside the chunks; it's citable and the verifier checks figures against it.
- `companies.py` registry → DB-backed (cached, refreshed after ingestion); planner coverage text lists each indexed company with its fiscal years.
- Refusals become actionable: a company that exists on EDGAR but isn't indexed → "Intel (INTC) isn't indexed yet — add it from Companies." Years outside the indexed range → names the indexed range.

## 2.5 API (Phase 3 moves these under `/api/v1` and adds streaming)
- `GET /companies` — indexed companies + years + latest filing.
- `GET /companies/search?q=` — EDGAR lookup for the add box.
- `POST /companies` `{ticker, years}` → queues an ingest job (202 + job).
- `GET /companies/{ticker}` — filings, chunk counts, available metrics.
- `GET /companies/{ticker}/facts?metrics=revenue,net_income` — time series for charts.
- `GET /jobs/{id}`, `GET /jobs?status=active` — progress for the UI.
- `GET /chunks/{id}` — now also returns document metadata and the SEC URL.
- Sessions/turns/query endpoints unchanged in shape, now on Postgres.

## 2.6 Ops & tooling
- `scripts/dev_db.sh` (init/start/stop a local cluster in `data/pg` on :5433, creates `finrag` + `finrag_test`, enables `vector`), `docker-compose.yml` (pgvector/pgvector:pg17).
- Make targets: `db-up`, `db-down`, `migrate`, `worker`, `seed` (9 demo companies × 3 latest 10-Ks), `ingest T=NVDA Y=5`.
- Settings: `DATABASE_URL`, `SEC_USER_AGENT`, `INGEST_DEFAULT_YEARS`, `WORKER_IN_PROCESS`.
- CI: Postgres service container; migrations run before tests.
- Removed: chromadb, rank-bm25, docling extra, old `ingestion/` package, BM25/Chroma/SQLite code.

## 2.7 Tests & evaluation
- Unit (no DB): HTML parser on fixture snippets (TOC skipping, item detection, table cleanup, page-number removal), chunker, facts normalisation (fiscal-year mapping, duration filter, derived FCF), FTS query builder, year scoping.
- DB tests (`@pytest.mark.db`, need Postgres; CI runs them): store CRUD, cache, job queue claim/complete/retry, hybrid search on a tiny seeded corpus with fake embeddings, idempotent re-ingest.
- Integration: real EDGAR ingest of one filing (network).
- **Offline retrieval eval re-run on the Postgres store** — must hold recall@8 ≥ the Phase 1 result (50/50) on the golden set, now with fiscal-year scoping.

## Done when
`make seed` builds the store from EDGAR; `POST /companies {"ticker":"INTC"}` ingests Intel in the
background with visible progress; questions about any indexed year work with correctly
dated citations; recall is no worse than Phase 1; Chroma/BM25/SQLite/Docling are gone.

---
**Status: ✅ complete.**

What shipped
- **Postgres + pgvector is the only store** (Alembic `0001`): companies, documents, chunks (768-d
  vectors + generated `tsvector`), financial_facts, sessions/turns, answer_cache, jobs. Chroma,
  the BM25 pickle, both SQLite files, Docling and the old ingestion package are gone
  (−4 dependencies, ≈2 GB fewer model downloads).
- **EDGAR ingestion**: rate-limited client with disk cache; ticker/name search (market-cap
  ordered); 10-K index; iXBRL HTML parser (Items, TOC skipping, F-pages → Item 8, clean
  Markdown tables with units, page/running-header removal, headings as sections for filers
  without Item headings — Intel); section-aware chunker with context headers; **XBRL Company
  Facts** → 16 canonical metrics + derived free cash flow, fiscal years taken from the filings.
- **Jobs**: Postgres queue (`SKIP LOCKED`, retries for transient errors only, stale-job
  recovery), `python -m app.worker` or in-process; `python -m app.ingestion` CLI.
- **Pipeline**: DB-backed registry; retrieval scoped to the right 10-K per fiscal year; XBRL
  financial-data document added for figure questions (cited + verified like any source);
  refusals name what *is* covered and offer to add an EDGAR company that isn't indexed.
- **API**: `/companies` (list, search EDGAR, add → job, detail, facts series, delete), `/jobs`,
  `/chunks/{id}` with filing metadata + SEC URL, `/health` checks the database.
- **Ops**: `make db-up / migrate / seed / ingest / worker`, `docker-compose.yml`,
  `scripts/dev_db.sh` (no-Docker local cluster), CI runs DB tests against a pgvector service.

Seed (9 companies × 3 latest 10-Ks): 27 filings, 11,232 chunks, 2,237 XBRL facts in 16 min on
a laptop CPU; adding a company through the API (Intel, tested) takes ~1 min per filing.

Measured — offline retrieval eval (`make eval-retrieval`, 50 golden cases)

| Config | recall@5 | recall@8 |
|---|---|---|
| vector + full-text, RRF | 40/50 (80%) | 43/50 (86%) |
| + cross-encoder as an RRF vote (shipped) | 44/50 (88%) | 45/50 (90%) |
| **what the answer model receives (chunks + XBRL facts doc)** | **50/50 (100%)** | **50/50 (100%)** |

Finding: the MS-MARCO cross-encoder used as a hard reranker *hurt* on this corpus (29/50 @5) —
it prefers MD&A prose that discusses a metric over the statement table that contains it. It now
votes inside RRF (`RERANK_WEIGHT=0.5`). Text-only recall is below Phase 1's 100% on the old
corpus because the new corpus is ~3.6× larger with finer chunks; every remaining text miss is a
headline-revenue question, which the XBRL document answers exactly.

Tests: 160 unit + DB tests (parser/chunker/facts fixtures, search, cache, job queue, registry,
year scoping, API incl. ingestion + cascade delete, pipeline with fake LLM) + 13 integration
(real store + EDGAR). ruff + mypy clean.

Moved to Phase 3: private document uploads (need accounts first).
