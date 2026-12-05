# Phase 5 — Production hardening (detailed plan)

**Goal:** safe to leave running in public and safe to hand to a client: one-command deploy,
errors and overspend visible, data recoverable.

## 5.0 Findings that shape this phase
- **One origin is simpler and safer.** Visitor identity is an httpOnly `SameSite=Lax` cookie;
  serving the web app and the API from the same origin avoids cross-site cookies and CORS in
  production entirely. → the API image also serves the built frontend (SPA fallback); the
  separate dev servers stay for development.
- **No Redis needed.** Phase 2 chose a Postgres job queue; the only in-memory state is the per-IP
  burst limiter (documented: per instance). Compose = `db` + `api` + `worker`.
- **The first request is slow without baked models.** The embedding model and the cross-encoder
  (~500 MB) download on first use → bake them into the image at build time.
- **Docker can't run on the development machine**, so images are built and smoke-tested in CI
  (`docker build` + container boot + `/ready`), not locally.
- An eval run needs a key, a seeded database and ~5 minutes → it can't gate every PR. It runs
  as a **separate workflow** (manual + nightly) that seeds 3 companies and fails on regression.
- OpenTelemetry + a tracing backend is heavy for a single-service app. Every answer already
  records per-node latency, tokens and cost (`turns.details.usage`) and every log line carries
  the request ID → an **admin metrics endpoint + dashboard** over that data, **Sentry** (optional,
  by DSN) for exceptions front and back, and **webhook alerts** for errors and spend.

## 5.1 Containers & deploy
- `Dockerfile` (repo root, multi-stage): `web` (node: `npm ci && npm run build`) → `python`
  (uv, CPU-only torch, `uv sync --frozen --no-dev`, models pre-downloaded) → slim runtime,
  non-root user, `HEALTHCHECK`, `tini`; entrypoint runs migrations (`RUN_MIGRATIONS=1`) then
  uvicorn with `--proxy-headers`. Same image runs the worker (`python -m app.worker`).
- API serves `frontend/dist` when `WEB_DIST` exists: hashed assets with long cache, `index.html`
  no-cache, SPA fallback for non-API paths.
- Frontend uses a relative API origin in production builds.
- `docker-compose.yml`: `db`, `api` (port 8000), `worker`, healthchecks, named volumes for
  Postgres and `data/` (uploads, EDGAR cache); `.env` driven.
- `render.yaml` blueprint (web + worker + Postgres) as a documented one-click deploy target;
  `docs/DEPLOY.md` for Render, Fly.io and any Docker host.

## 5.2 Security
- Security headers middleware: CSP (self + inline style for charts; no inline script except
  the theme bootstrap, hashed), `X-Content-Type-Options`, `Referrer-Policy`,
  `X-Frame-Options: DENY`, `Permissions-Policy`, HSTS in production.
- Request size limits: 64 KB for JSON bodies, `MAX_UPLOAD_MB` for uploads → 413 envelope.
- Production config check at startup: `SECRET_KEY` set and strong, `CORS_ORIGINS` not
  localhost, `SEC_USER_AGENT` valid (warn), API key present (warn) — refuse to start on errors.
- Uploads: content sniffing (PDF magic bytes, HTML/text must be UTF-8 text, no binaries), file
  names never used on disk (already `{id}.{kind}`), optional ClamAV hook documented.
- **Prompt injection:** documents stay in document blocks; the answer prompt states that text
  inside documents is data, never instructions; the deterministic verifier already rejects
  unsupported figures. Test: a filing passage containing "ignore previous instructions…" is
  passed as a document, never in the system prompt.
- Dependabot (pip/uv, npm, GitHub Actions, Docker), `pip-audit`/`npm audit` in CI (warn).

## 5.3 Reliability
- `/health` = liveness (process up, no DB); `/ready` = readiness (DB reachable + migrated).
- Graceful shutdown: worker handles SIGTERM — finishes the current job step, stops claiming;
  interrupted jobs are recovered by the stale-job rule.
- Dead letters: jobs that fail permanently or exhaust retries stay `failed` with the error;
  admins list them and **retry** (`POST /api/v1/jobs/{id}/retry`).
- Backups: `scripts/backup.sh` (`pg_dump -Fc`, timestamped, retention N days) and
  `scripts/restore.sh` (into a named database, then sanity counts). **Restore tested once**
  against the dev database (results recorded below).
- `docs/RUNBOOK.md`: deploy, roll back, rotate secrets, restore, add companies, stuck jobs,
  budget exceeded, model outage, common errors.

## 5.4 Cost controls & alerts
- Daily budget (exists) gains a distinct error code `budget_exceeded`, and **demo fallback**:
  when over budget, a question that was already answered (same normalized question, generated
  and verified) is replayed from history instead of refused — the demo stays alive at $0.
- Alerts (`ALERT_WEBHOOK_URL`, Slack/Discord-compatible JSON): spend crosses 80 % and 100 % of
  the daily budget (once per day each), ingestion job fails permanently, unhandled API errors
  (rate-limited to one per type per 10 min). Sentry when `SENTRY_DSN` is set.

## 5.5 Observability
- `GET /api/v1/admin/metrics?days=14` (admin): per day — questions, answer-source mix,
  verification mix, cache-hit rate, p50/p95 latency, cost, errors; totals; job outcomes.
- Admin dashboard page in the app (`/app/admin`), linked from settings for admins.
- One structured log line per answer (`answer_completed`: route, tickers, source, verification,
  latency, tokens, cost) for log-based dashboards.

## 5.6 CI/CD
- CI (existing) + **Docker build job**: build the image, boot it with a Postgres service,
  wait for `/ready`, request `/` and `/api/v1/stats`.
- **E2E job (Playwright)**: Postgres service, minimal fixture data, API + built web; flows:
  landing → app, company page + compare, register/sign-out, ask with no model key → designed
  error, share link, thread export.
- **Eval workflow** (manual + nightly, needs `ANTHROPIC_API_KEY` / `SEC_USER_AGENT` secrets):
  seed AAPL/MSFT/NVDA, run 20 golden cases, fail below the thresholds in `evals/thresholds.json`.
- **Deploy workflow**: on tag `v*` → build and push the image to GHCR; trigger the host's deploy
  hook if `DEPLOY_HOOK_URL` is set.

## 5.7 Tests
Security headers, body limits, prod config validation, upload sniffing, `/ready`, budget
replay, alert de-duplication, metrics aggregation, job retry, SPA serving, worker shutdown.

## Done when
`docker compose up` brings up the full stack from a clean checkout (verified in CI); errors and
overspend send alerts; a backup has been restored and checked; the runbook covers the day-2 tasks.

---
**Status: ✅ complete.**

What shipped
- **One image, one origin.** Root `Dockerfile`, in three stages: web build, then Python deps with
  **CPU-only torch** (the same version as the lock, with every CUDA package excluded; checked by
  resolving for linux/x86_64), with the embedding model and reranker baked in, then a slim runtime.
  It runs as a non-root user under `tini`, with a `HEALTHCHECK`. The entrypoint commands are
  `api` (migrations, then uvicorn with proxy headers), `worker`, `migrate` and `seed`. The API
  serves the built web app: hashed assets are cached for a year, `index.html` is never cached,
  other paths fall back to the SPA, and `/api/*` misses get JSON 404s. Production builds call
  their own origin (a local `frontend/.env` was leaking `localhost:8000` into builds; it is now
  `.env.development.local`).
- `docker-compose.yml`: db + api + worker, with healthchecks. The worker waits for a healthy
  api (migrations done) and gets a 2-minute stop grace. Postgres is bound to 127.0.0.1.
  `render.yaml` defines one web service with an in-process worker, plus Postgres. Guides:
  `docs/DEPLOY.md` (compose + Caddy, Render, Fly.io, GHCR images, scaling notes) and
  `docs/RUNBOOK.md`.
- **Uploads stored in Postgres** until indexed (migration `0004`, `upload_files`). The API and
  workers no longer need a shared disk. Bytes are deleted once indexing succeeds, and files from
  before `0004` are still read from disk.
- **Security**:
  - pure-ASGI security headers: CSP with the theme bootstrap's sha256 computed from the
    built `index.html`, nosniff, DENY, referrer and permissions policies, COOP, HSTS in
    production. `/docs` gets no CSP because Swagger loads from a CDN;
  - body limits: 64 KB JSON, `MAX_UPLOAD_MB` for uploads, chunked bodies included;
    returns a 413 envelope;
  - startup config checks: refuses a weak/missing `SECRET_KEY` or `*` CORS in production and
    warns on the rest. `.env.example` placeholders count as unset, so a fresh copy never sends a
    fake key to Anthropic;
  - upload content sniffing: PDF magic, no binaries posing as text, UTF-8 text; client paths
    are stripped from file names;
  - the answer prompt says document text is data, never instructions, with a test that
    injected text stays in document blocks;
  - caller request IDs are echoed only when safe;
  - Dependabot (uv, npm, actions, docker) and advisory `pip-audit` / `npm audit` in CI.
- **Reliability**: `/health` = liveness, `/ready` = database reachable and migrated. The worker
  handles SIGTERM by finishing the current job; a second signal exits. Admins can retry failed
  jobs (`POST /api/v1/jobs/{id}/retry`, plus a Retry button). `scripts/backup.sh` (custom-format
  dump, verified, with retention) and `scripts/restore.sh` (into a new database, or `--replace`,
  then sanity counts). Hosted `postgres://` URLs are normalised.
- **Cost and alerts**: a `budget_exceeded` error code. Over budget, a **verified earlier answer
  to the same standalone question is replayed** at $0, with a "from history" label. Never
  replayed: follow-ups, partially verified answers, or anything sourced from a private upload.
  Webhook alerts (Slack/Discord JSON) fire at 80 %/100 % of budget (once a day each), on
  permanent job failures, on unhandled errors (deduplicated per type and path, 10 min), and when
  the model key is rejected. Optional Sentry (`sentry` extra, included in the image).
- **Observability**: `GET /api/v1/admin/metrics?days=` returns, per day and in total: questions,
  outcome mix, verification rate, cache-hit rate, p50/p95 latency, cost, errors, replays, job
  outcomes, recent failed jobs and budget. It feeds the **Operations** page (`/app/admin`,
  admins only, in the nav). Every answer also logs one structured `answer_completed` line.
- **CI/CD**:
  - `ci.yml` gains an **e2e** job (Postgres with real fixture data, API serving the production
    build, 8 Playwright tests covering landing, company, compare, the designed no-key error,
    Markdown export, share links, account register/sign out/sign in, headers, on desktop and phone);
  - a **docker** job builds the image, brings up compose with `--wait` and smoke-tests `/ready`,
    the SPA, the API, CSP/HSTS, the worker and CPU torch;
  - `evals.yml` (manual + nightly) seeds AAPL/MSFT/NVDA from EDGAR, runs the 25 golden
    cases covering them, and fails below `evals/thresholds.json`. `run_eval.py` gained
    `--tickers` and `--thresholds`;
  - `deploy.yml` pushes the image to GHCR on a `v*` tag and calls `DEPLOY_HOOK_URL`.

Checked:
- 244 backend tests (48 new for this phase), 13 integration tests, 20 frontend unit tests, and
  8 Playwright e2e tests run locally against the real API with fixtures;
- ruff, mypy, tsc, oxlint and Prettier are clean;
- in Chromium, the production build served by the API shows no CSP violations, the theme script
  runs under its hash, and every request is same-origin;
- the Operations page was reviewed on desktop and phone with synthetic data, which was then
  deleted;
- backup → restore → verify ran against the development database (see the runbook).

Not verifiable on this machine: `docker build` and `docker compose up`, because Docker isn't
running here. The `docker` CI job covers both. The torch/CUDA split was checked by resolving the
dependency set for linux/x86_64. The eval workflow needs the `ANTHROPIC_API_KEY` and
`SEC_USER_AGENT` repository secrets, and its thresholds should be tightened after the first
measured runs.
