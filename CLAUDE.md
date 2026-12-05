# FinRAG

Financial research assistant over SEC 10-K filings and XBRL data. Current state, open items and
to-dos: [docs/STATUS.md](docs/STATUS.md). Test results: [docs/QA_REPORT.md](docs/QA_REPORT.md).

## Layout

- `backend/app/`: FastAPI (`api/`), answer pipeline (`pipeline/`: plan → retrieve → answer →
  verify → repair → finalize), retrieval and calculator (`retrieval/`), EDGAR parser and chunker
  (`edgar/`), ingestion (`ingestion/`), Postgres job queue (`jobs.py`, `worker.py`), auth and
  limits (`auth.py`, `limits.py`), LLM client (`core/llm.py`), settings (`core/config.py`)
- `backend/alembic/`: migrations (head `0006`). `backend/evals/`: golden set, eval and audit scripts
- `frontend/`: React + TypeScript + Vite; `e2e/` holds the Playwright tests
- `docs/`: case study, roadmap and phases, QA plan/report, deploy and runbook

## Rules

- **LLM:** Claude Haiku 5.5 only (`claude-haiku-5-5`), one Anthropic key. Don't add other providers.
- **Numbers must be factual.** Any change to `pipeline/verify.py`, `retrieval/calculator.py`,
  `retrieval/facts.py` or the parser/chunker needs the adversarial tests in
  `tests/unit/test_verify_adversarial.py` and `tests/unit/test_qa_phase_d.py` to pass. A wrong figure must never be marked verified.
- Never print or commit `ANTHROPIC_API_KEY`, `SEC_USER_AGENT` (it holds the owner's email) or
  `SECRET_KEY`. `.env` is gitignored.
- Eval runs (`make eval`, `evals/phase_d_run.py`) cost real API calls: about $0.002 per answer.

## Commands

```
make dev                 # db, migrations, API :8000, worker, web :3000
make lint                # ruff, mypy, oxlint, prettier
make test                # backend unit + DB tests (needs make db-up)
make test-web            # frontend unit tests
make test-integration    # against the seeded DB + EDGAR
make e2e                 # Playwright, against a running server
make eval                # golden-set eval (Anthropic API)
make scorecard           # regenerate the landing page scorecard
```
