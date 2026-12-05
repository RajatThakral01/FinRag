# Phase 0 — Foundation & Cleanup (detailed plan)

**Goal:** same behaviour, professional codebase. Every later phase builds on this layout.

## 0.1 Target layout

```
RAG_Project/
├── backend/
│   ├── pyproject.toml          # uv-managed; ruff, mypy, pytest config
│   ├── app/
│   │   ├── core/               # config (pydantic-settings), logging, llm gateway, errors
│   │   ├── api/                # FastAPI app factory, middleware, routes/
│   │   ├── pipeline/           # LangGraph: state, prompts, nodes, edges, graph
│   │   ├── retrieval/          # vector store, bm25, fusion, calculator, companies, parsers
│   │   ├── sessions/           # session store, context resolver, retrieval cache
│   │   └── ingestion/          # (moved as-is; rewritten in Phase 2)
│   └── tests/
│       ├── unit/               # no network, no models, no data files
│       └── integration/        # need data/ (vector store + bm25)
├── frontend/
├── data/                       # gitignored: chroma_db, bm25_index.pkl, session_data.db, extracted_text
├── docs/
├── .github/workflows/ci.yml
├── Makefile                    # dev entry points
└── .env / .env.example
```

## 0.2 Removals
| Item | Action |
|---|---|
| `tools/__init__.py` sys.modules alias shim | Deleted; every import is a real path under `app.` |
| `graph/`, `tools/`, `api.py`, `config.py`, `requirements.txt` at root | Moved into `backend/app/...` |
| `bm25_index.pkl`, `session_data.db` tracked in git | `git rm --cached`; files moved to `data/` |
| `langchain`, `langchain-community`, `langchain-groq`, `pymupdf` | Dropped from deps |
| `langchain-chroma`, `langchain-huggingface` wrappers | Replaced by a thin `VectorStore` class over `chromadb` + `sentence-transformers` (same embeddings, same collection) — prepares the swap to Postgres in Phase 2 |
| `print()` diagnostics in library code | `logging` |

## 0.3 Bug fixes
1. CORS: allow `PUT` and `DELETE`; origins from settings (`CORS_ORIGINS`).
2. Frontend `updateSessionTitle` ignores HTTP errors → route through `handleResponse`.
3. `retrieval_cache` schema: add `metric_category` to `CREATE TABLE` + an idempotent migration (`ALTER TABLE … ADD COLUMN` when missing) for old DB files.
4. Dependencies complete and pinned in `pyproject.toml` (+ `uv.lock`).
5. `ingestion/` scripts used sibling imports (`from chunker import …`) — fixed to package imports.
6. `GET /sessions/{id}/turns` returns `companies_json` as a raw string in some paths — normalize.

## 0.4 Core modules
- `app/core/config.py` — `Settings(BaseSettings)` reading the repo-root `.env`: API key, model, effort map, paths (all under `DATA_DIR`), CORS origins, log level. Single `get_settings()` (cached).
- `app/core/logging.py` — JSON logs in prod, readable logs in dev; `request_id` contextvar injected into every record.
- `app/core/llm.py` — the Anthropic gateway (from `tools/llm.py`), now also logs model/effort/latency/tokens per call.
- `app/api/main.py` — `create_app()` factory, request-ID middleware (`X-Request-ID` echoed), CORS, routers.

## 0.5 Tooling
- `uv` + Python 3.12; `ruff` (lint+format), `mypy` (non-strict baseline), `pytest` with `unit` / `integration` markers.
- `.pre-commit-config.yaml` (ruff, end-of-file, trailing whitespace).
- GitHub Actions `ci.yml`: backend (ruff, mypy, unit tests) + frontend (lint, build).
- `Makefile`: `install`, `dev-api`, `dev-web`, `test`, `lint`, `fmt`.

## 0.6 Verification
- Unit tests pass (`make test`).
- Integration retrieval tests pass against `data/` (vector + BM25 return same results as before the move).
- API boots (`/health`), frontend builds, title rename works through CORS.

## Out of scope (later phases)
Pipeline logic changes (Phase 1), Postgres (Phase 2), streaming/auth (Phase 3), UI (Phase 4).

---
**Status: ✅ complete.** 109 unit + 51 integration tests green; ruff/mypy clean; API verified end to end (CORS PUT, rename, delete, chunk fetch, clear missing-key error). Found and fixed a latent bug during the move: three nodes called `vs.embeddings.embed_query` (LangChain attribute) — caught by mypy.
