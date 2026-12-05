# FinRAG — verified answers from SEC filings

> Ask questions about any US public company in plain English. FinRAG pulls its 10-K filings and
> XBRL financials straight from SEC EDGAR, answers with sentence-level citations, and checks
> every figure against the source before you see it.

![FinRAG landing page](docs/images/landing-dark.png)

**Read more:** [Case study](docs/CASE_STUDY.md) · [Deploy](docs/DEPLOY.md) ·
[Runbook](docs/RUNBOOK.md) · [Demo script](docs/DEMO_SCRIPT.md) · [Roadmap](docs/ROADMAP.md) · [QA report](docs/QA_REPORT.md) · [Status](docs/STATUS.md)

## Results

Latest measured results (5 December 2026). `make scorecard` regenerates them from
`backend/evals/results` and the test suites into the file the landing page reads:

| Result | What it measures |
|---|---|
| **50/50** golden questions | the evidence needed reached the model (hybrid search + XBRL facts, recall@8) |
| **90 %** recall@8 | retrieval on filing text alone (vector + full-text, RRF, cross-encoder rerank) |
| **100 %** of figures checked | each number matched to a cited passage, XBRL fact or calculation; anything unmatched is flagged |
| **100 %** correct answers | 63 golden questions, full pipeline (Claude Haiku 5.5), p95 14 s, $0.0019 per answer |
| **88 %** fully verified | answers where every figure matched a source; no wrong figure was ever marked verified in QA |
| **507** automated tests | 455 backend unit/DB, 13 integration, 28 frontend unit, 11 Playwright end-to-end |

Accuracy, verification, latency and cost come from `make eval` (needs the API key) and are added
to the scorecard automatically. The independent QA pass that checked every figure against SEC data
is in [QA_REPORT](docs/QA_REPORT.md); current state and open items are in [STATUS](docs/STATUS.md).

---

## What it does

- **Any company, any year** — type a ticker; a background job downloads its last 5 10-Ks and
  ~15 years of XBRL financial data from EDGAR, parses and indexes them (≈1 min per filing).
- **Cited answers** — every sentence links to the exact passage it came from (Claude citations).
- **Verified figures** — each number in an answer is traced to a source passage, the XBRL data, or
  a deterministic calculation. Untraceable figures are repaired once; any left are flagged in the
  answer, and an answer with no traceable figures is withheld.
- **Exact math** — growth rates, margins and ratios come from a calculator tool, never the model.
- **Correct fiscal periods** — fiscal years come from the filings themselves (NVIDIA's FY2025
  ended January 2025; Apple's ends in September).
- **Conversational** — follow-ups ("what about Microsoft?") are resolved against the session.
- **Cost-aware** — a typical answer is 2 Claude Haiku 5.5 calls; tokens, cost and latency are
  reported per answer.
- **Your own documents** — upload PDFs, HTML or text and ask across them and the filings.
- **A research workspace** — answers stream stage by stage; citation chips open the source passage
  highlighted in its filing; verification badges list every figure; charts and company pages
  come straight from XBRL data; compare companies side by side; share or export threads.
- **Accounts and an API** — use it as a guest, create an account to keep your work, or call the
  same REST API (with streaming) from scripts using API keys.
- **Production-ready** — one Docker image (API + web app + worker), quotas and a daily spend cap
  (verified answers are replayed from history once it's spent), security headers and CSP, an
  operations dashboard, webhook alerts, tested backups, CI with end-to-end and nightly answer-quality
  gates. See [DEPLOY](docs/DEPLOY.md) and the [runbook](docs/RUNBOOK.md).

---

## Screenshots

| | |
|---|---|
| ![Company page with XBRL charts](docs/images/company.png) | ![Comparing companies](docs/images/compare.png) |
| **Company pages** built from XBRL data: KPIs, 15-year history, filings | **Compare** any metric across companies |
| ![Research workspace](docs/images/workspace.png) | ![Light theme](docs/images/landing-light.png) |
| **Workspace**: threads, streaming stages, citations, evidence panel | Light and dark themes |

<img src="docs/images/mobile-company.png" alt="Company page on a phone" width="260">

---

## Architecture

```mermaid
flowchart LR
  UI["React app<br/>(served by the API)"] -- "REST + SSE" --> API[FastAPI]
  API --> R[Resolve follow-up]
  R --> P{Plan}
  P -- direct --> F[Finalize]
  P -- refuse --> F
  P -- retrieve --> S["Hybrid search<br/>pgvector KNN + full-text<br/>→ RRF → rerank<br/>+ XBRL facts"]
  S --> A["Answer<br/>Claude Haiku 5.5<br/>citations + compute tool"]
  A --> V{"Verify<br/>every figure"}
  V -- "fails once" --> A
  V --> F
  S <--> DB[("Postgres + pgvector<br/>passages · facts · threads<br/>cache · jobs · uploads")]
  W[Ingestion worker] --> DB
  EDGAR[(SEC EDGAR)] --> W
  API -- "queue job" --> DB
```

| Stage | What happens |
|---|---|
| **Plan** | One structured-output call: route, tickers, fiscal years, metric, 10-K-style search queries |
| **Retrieve** | Per company, scoped to the right 10-K(s): vector + full-text → RRF → rerank; XBRL table added for figure questions |
| **Answer** | Chunks sent as citable documents; a strict `compute` tool for all arithmetic |
| **Verify** | Deterministic: every figure matched to a source, XBRL value or compute result (unit/scale/rounding aware) |
| **Finalize** | Verified → answer; partly verified → answer + warning; unverified after one repair → withheld |

---

## Tech stack

**Backend:** Python 3.12 · FastAPI · LangGraph · Anthropic API (Claude Haiku 5.5) · Postgres 17 +
pgvector · SQLAlchemy 2 + Alembic · sentence-transformers (`all-mpnet-base-v2`, local) ·
cross-encoder reranker (local) · lxml

**Frontend:** React 19 + TypeScript · Vite · Tailwind CSS v4 · Radix UI · TanStack Query ·
Recharts · cmdk · types generated from the OpenAPI schema · Vitest + Testing Library · Playwright

**Operations:** Docker (multi-stage, CPU-only torch, models baked in) · docker compose · Render
blueprint · GitHub Actions (tests, e2e, image smoke test, nightly evals, release to GHCR) ·
Dependabot · optional Sentry

---

## Running locally

### Prerequisites
- Python 3.12 and [uv](https://docs.astral.sh/uv/), Node.js 20+
- Postgres 16+ with pgvector — Docker (`make db-up` uses `docker-compose.yml`), or a local
  install (`brew install postgresql@17 pgvector`; `make db-up` then runs a cluster in `data/pg`)
- An [Anthropic API key](https://console.anthropic.com/settings/keys)

### Setup
```bash
cp .env.example .env        # add ANTHROPIC_API_KEY and SEC_USER_AGENT ("Name you@company.com")
make install                # uv sync + npm install (+ npx playwright install chromium for e2e)
make seed                   # 30 companies × 5 years from EDGAR (~2.5 h once; resumable) — or fewer:
                            #   make ingest T="AAPL MSFT NVDA" Y=3   (~10 min)
make dev                    # database + migrations + API :8000 + worker + web :3000, one terminal
```

Open http://localhost:3000. Ports taken? `API_PORT=8010 WEB_PORT=3010 make dev`. The separate
targets (`make db-up`, `migrate`, `dev-api`, `worker`, `dev-web`) still work on their own.

Add more companies any time from **Library → Add company**, `make ingest T="INTC AMD" Y=5`, or
`POST /api/v1/companies`.

### Run it like production
```bash
make serve                  # API serves the built web app on :8000 (one origin, as in the image)
make up                     # or the whole stack in Docker: db + api + worker (needs SECRET_KEY in .env)
```
Deploying to a server, Render or Fly.io: [docs/DEPLOY.md](docs/DEPLOY.md).

### Quality checks
```bash
make lint                   # ruff + mypy + frontend lint/format
make test-web               # frontend unit + component tests
make test                   # unit + database tests
make test-integration       # retrieval + EDGAR parsing against real data
make eval-retrieval         # offline retrieval recall on the golden set (no API calls)
make eval                   # full answer accuracy on 63 golden questions (uses the API)
make scorecard              # regenerate the landing page / README results from eval output
make e2e                    # Playwright end-to-end tests against a running server
```

---

## Key design decisions

| Decision | Rationale |
|---|---|
| **Postgres is the only store** | Vectors, full-text, facts, sessions, cache and the job queue in one place — one thing to back up, migrate and host |
| **EDGAR HTML, not PDFs** | Filings are published as HTML; parsing structure (Items, tables, units) directly beats PDF conversion |
| **XBRL facts alongside text** | Headline figures come from what the company tagged, exactly; text explains them |
| **Verification is code, not a second LLM** | It can name the exact figure that failed, and it is free |
| **Cache stores retrieval, not answers** | Answering and verification always run fresh; entries are dropped when a company is re-ingested |
| **Stream stages, not tokens** | Unverified text never reaches the user; the UI shows each pipeline stage live instead |

---

## API

All endpoints live under `/api/v1` (OpenAPI docs at `/docs`; TypeScript types via `make api-types`).
Errors share one shape: `{"error": {"code", "message", "request_id"}}`. Request bodies are
limited (64 KB JSON, `MAX_UPLOAD_MB` uploads); over the daily budget, questions return `budget_exceeded`
unless a verified answer to the same question can be replayed.

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` · `/ready` | Liveness · readiness (database reachable and migrated); also unversioned for probes |
| `GET` | `/me` · `POST` `/auth/register` · `/auth/login` · `/auth/logout` | Identity: every browser gets a visitor cookie; registering keeps its work |
| `GET` | `/usage` | Questions today, daily quota, remaining |
| `GET` / `POST` / `DELETE` | `/api-keys` | Keys for scripts (`Authorization: Bearer frk_…`) |
| `POST` | `/sessions` · `GET` `/sessions` | Create / list your conversations |
| `POST` | `/sessions/{id}/query` | Ask (answer, citations, verification, chart, usage) |
| `POST` | `/sessions/{id}/query/stream` | Same, as Server-Sent Events: `stage` → `chart` → `answer` → `done` |
| `GET` | `/sessions/{id}/turns` | Full history with answer details |
| `PUT` | `/sessions/{id}/documents` | Attach your uploaded documents to a conversation |
| `PUT` / `DELETE` | `/sessions/{id}/title`, `/sessions/{id}` | Rename / delete |
| `POST` / `GET` / `DELETE` | `/documents` | Upload PDF/HTML/TXT/MD (indexed in the background), list, delete |
| `GET` | `/companies` | Indexed companies with filing and data years |
| `GET` | `/companies/search?q=` | Find any SEC registrant by ticker or name |
| `POST` / `DELETE` | `/companies`, `/companies/{ticker}` | Queue ingestion `{ticker, years}` → job / remove (admins in production) |
| `GET` | `/companies/{ticker}`, `/companies/{ticker}/facts?metrics=` | Filings, sections, metrics; XBRL time series |
| `GET` | `/jobs`, `/jobs/{id}` | Ingestion progress |
| `GET` | `/chunks/{id}`, `/chunks/{id}/context` | Source passage + filing metadata and SEC link; neighbouring passages |
| `POST` / `DELETE` | `/sessions/{id}/share` · `GET` `/shared/{token}` | Read-only share links |
| `GET` | `/stats` | Corpus size (companies, filings, passages, facts) |
| `GET` | `/showcase` | Public: up to 3 verified answers an admin featured on the landing page |
| `POST` / `DELETE` | `/sessions/{id}/feature` | Admins: feature a thread on the landing page (also shares it) / remove it |
| `DELETE` | `/me` | Delete the caller's identity and everything attached (threads, uploads, keys) |
| `GET` | `/admin/metrics?days=14` | Admins: questions, verification, latency, cost, jobs per day |
| `POST` | `/jobs/{id}/retry` | Admins: re-queue a failed job |

---

## Project structure

```
RAG_Project/
├── backend/
│   ├── app/
│   │   ├── core/        settings, logging, Anthropic gateway (llm.py)
│   │   ├── api/         FastAPI app + routes
│   │   ├── pipeline/    LangGraph graph, nodes, prompts, verification
│   │   ├── retrieval/   hybrid search, reranker, embeddings, company registry, XBRL facts, calculator
│   │   ├── edgar/       EDGAR client, filing index, 10-K HTML parser, chunker, XBRL normalisation
│   │   ├── ingestion/   ingest_company pipeline + CLI
│   │   ├── sessions/    conversation store, follow-up resolver, retrieval cache
│   │   ├── db/          SQLAlchemy models + engine
│   │   ├── jobs.py      Postgres job queue
│   │   └── worker.py    ingestion worker
│   ├── alembic/         migrations
│   ├── evals/           golden set, retrieval eval, full answer eval
│   └── tests/           unit/ · db/ · integration/
├── frontend/            React + TypeScript UI (e2e/ = Playwright tests)
├── docker/              container entrypoint
├── scripts/             dev.sh (make dev), local Postgres, backup.sh, restore.sh
├── Dockerfile           one image: API + web app + worker
├── docker-compose.yml   db + api + worker
├── render.yaml          Render blueprint
├── data/                EDGAR download cache, local Postgres (gitignored)
└── docs/                roadmap, per-phase plans, DEPLOY, RUNBOOK
```

---

## Environment variables

| Variable | Required | Description |
|---|:---:|---|
| `ANTHROPIC_API_KEY` | ✅ | Every LLM call uses this key ([console.anthropic.com](https://console.anthropic.com/settings/keys)) |
| `SEC_USER_AGENT` | ✅ to ingest | Your name and contact email — SEC requires it for automated access |
| `DATABASE_URL` | ✅ | Postgres with pgvector (default `postgresql+psycopg://finrag@localhost:5433/finrag`) |
| `WORKER_IN_PROCESS` | | `true` runs the ingestion worker inside the API (single-container deploys) |
| `SECRET_KEY` | prod | Signs visitor cookies (dev generates one in `data/.secret_key`) |
| `ADMIN_EMAILS` | | Accounts that become admins (the first account always does) |
| `QUOTA_ANONYMOUS` / `QUOTA_USER` | | Questions per day (default 20 / 200; admins unlimited) |
| `DAILY_BUDGET_USD` | | Spend cap for all users per UTC day (default 10; 0 = no cap) |
| `ALLOW_PUBLIC_INGEST` | | Let anyone add companies (default: yes in dev, admins only in production) |
| `ENVIRONMENT` | | `production` turns on JSON logs, HSTS and startup config checks |
| `ALERT_WEBHOOK_URL` | | Slack/Discord webhook for spend (80 %/100 %), failed jobs and errors |
| `SENTRY_DSN` | | Error reporting |
| `WEB_DIST` | | Serve a built web app from the API (set in the Docker image) |

All other settings live in `backend/app/core/config.py` (see `.env.example`).

**Web build (operator details for the footer, privacy and terms pages):** `VITE_OPERATOR_NAME`,
`VITE_OPERATOR_URL`, `VITE_CONTACT_EMAIL`, `VITE_JURISDICTION`, `VITE_SITE_URL`,
`VITE_BUILT_BY_NAME`, `VITE_BUILT_BY_URL`, `VITE_SOURCE_URL` — see `frontend/.env.example`.

---

> **Disclaimer:** For research purposes only. Not financial advice. Data from SEC EDGAR.
