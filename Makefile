# FinRAG developer commands. Run `make help` for the list.
.DEFAULT_GOAL := help
BACKEND := backend
FRONTEND := frontend
# `docker info` can hang when Docker Desktop is wedged: give it 5 seconds
DOCKER_OK := perl -e 'alarm 5; exec @ARGV' docker info >/dev/null 2>&1

help: ## Show this help
	@grep -E '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

install: ## Install backend (uv) and frontend (npm) dependencies
	cd $(BACKEND) && uv sync
	cd $(FRONTEND) && npm install

db-up: ## Start Postgres+pgvector (Docker if available, else a local cluster in data/pg)
	@if pg_isready -q -h localhost -p 5433 2>/dev/null; then echo "database already running on :5433"; \
	elif $(DOCKER_OK); then docker compose up -d --wait db; else scripts/dev_db.sh start; fi

db-down: ## Stop the database
	@if $(DOCKER_OK); then docker compose stop db; else scripts/dev_db.sh stop; fi

migrate: ## Apply database migrations
	cd $(BACKEND) && uv run alembic upgrade head

seed: ## Ingest the demo companies from SEC EDGAR (needs SEC_USER_AGENT)
	cd $(BACKEND) && uv run python -m app.ingestion

ingest: ## Ingest companies now, e.g. make ingest T="NVDA INTC" Y=5
	cd $(BACKEND) && uv run python -m app.ingestion $(T) --years $(or $(Y),5)

worker: ## Run the background ingestion worker
	cd $(BACKEND) && uv run python -m app.worker

dev: ## Start everything for local development: db, migrations, API :8000, worker, web :3000
	@scripts/dev.sh

dev-api: ## Run the API with auto-reload on :8000
	cd $(BACKEND) && uv run uvicorn app.api.main:app --reload --port 8000

dev-web: ## Run the frontend dev server on :3000
	cd $(FRONTEND) && npm run dev

test: ## Backend unit + database tests (needs make db-up; DB tests skip without it)
	cd $(BACKEND) && uv run pytest

test-web: ## Frontend unit + component tests
	cd $(FRONTEND) && npm test

test-integration: ## Integration tests against the seeded database + EDGAR
	cd $(BACKEND) && uv run pytest -m integration

eval: ## Full-pipeline eval on the golden set (uses the Anthropic API; ARGS="--types metric --limit 5")
	cd $(BACKEND) && PYTHONPATH=. uv run python evals/run_eval.py $(ARGS)

scorecard: ## Regenerate the landing page scorecard from eval results and test counts
	cd $(BACKEND) && PYTHONPATH=. uv run python scripts/scorecard.py

eval-retrieval: ## Offline retrieval recall eval (no API calls)
	cd $(BACKEND) && PYTHONPATH=. uv run python evals/retrieval_eval.py --k 5 8

lint: ## Lint + type-check backend, lint frontend
	cd $(BACKEND) && uv run ruff check app tests evals alembic scripts && uv run ruff format --check app tests evals alembic scripts && uv run mypy app
	cd $(FRONTEND) && npm run lint && npm run format:check

fmt: ## Auto-format backend code
	cd $(BACKEND) && uv run ruff check app tests evals scripts --fix && uv run ruff format app tests evals scripts

api-types: ## Export the OpenAPI schema and regenerate frontend API types
	cd $(BACKEND) && PYTHONPATH=. uv run python scripts/export_openapi.py ../$(FRONTEND)/src/api/openapi.json
	cd $(FRONTEND) && npm run api-types

build-web: ## Production build of the frontend
	cd $(FRONTEND) && npm run build

serve: build-web ## Serve the production web build from the API (same origin, like the container) on :8000
	cd $(BACKEND) && WEB_DIST=../$(FRONTEND)/dist uv run uvicorn app.api.main:app --port $(or $(PORT),8000)

e2e: ## Playwright end-to-end tests against a running server (E2E_BASE_URL, default :8000)
	cd $(FRONTEND) && npx playwright test

e2e-fixtures: ## Load the small e2e fixture dataset (Apple, Microsoft) into DATABASE_URL
	cd $(BACKEND) && PYTHONPATH=. uv run python scripts/e2e_fixtures.py load

up: ## Build and start the full stack in Docker (db + api + worker) on :8000
	docker compose up -d --build --wait

down: ## Stop the Docker stack (data volumes are kept)
	docker compose down

logs: ## Follow the Docker stack's logs
	docker compose logs -f api worker

backup: ## Back up the database to backups/ (KEEP_DAYS=7)
	scripts/backup.sh

restore: ## Restore a backup into a new database, e.g. make restore F=backups/x.dump DB=finrag_restore
	scripts/restore.sh $(F) $(DB)

.PHONY: help install db-up db-down migrate seed ingest worker dev dev-api dev-web test test-web test-integration lint fmt build-web serve e2e e2e-fixtures up down logs backup restore eval eval-retrieval scorecard api-types
