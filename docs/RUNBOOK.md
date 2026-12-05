# FinRAG runbook

Day-2 operations. Commands assume docker compose. On other hosts, run the same commands in the
service's shell: `python -m …` from `/app/backend`.

**Where to look first:** the **Operations** page (`/app/admin`, admins) shows questions,
verification rate, latency, spend against the budget, and failed jobs with a Retry button.
Every log line carries a request ID (also returned as the `X-Request-ID` header and inside every
error body). Every answer logs one `answer_completed` line with route, tickers, verification,
latency, tokens and cost.

| Probe | Meaning |
|---|---|
| `GET /health` | process is up (liveness; never touches the database) |
| `GET /ready` | database reachable and migrated (readiness; send traffic only when 200) |

## Deploy and roll back

```bash
git pull && docker compose up -d --build --wait   # migrations run before the API serves
```

With CI images: `git tag v0.5.1 && git push --tags` publishes `ghcr.io/…:0.5.1` and triggers
`DEPLOY_HOOK_URL`.

**Roll back:** run the previous image tag (`image: ghcr.io/…:0.5.0` in compose, or redeploy
the previous deploy on Render). Migrations are additive. If a release added a migration, the
old code runs fine against the newer schema. Downgrade only if the release notes say so:
`docker compose run --rm api alembic downgrade -1`.

## Rotate secrets

- **`SECRET_KEY`**: rotating it signs everyone out. Visitors get a new anonymous identity, and
  account holders sign in again. Their threads are kept. Change the variable, then restart api
  and worker.
- **`ANTHROPIC_API_KEY`**: create the new key in the Anthropic Console, update the variable,
  restart, then revoke the old key. A rejected key shows as `llm_not_configured` on questions
  and triggers an alert.
- **API keys (`frk_…`)**: users revoke their own under Settings → API keys.
- **Database password**: change it in Postgres (`ALTER USER finrag PASSWORD '…'`), then update
  `POSTGRES_PASSWORD` / `DATABASE_URL` and restart.

## Backups

```bash
scripts/backup.sh                                  # pg_dump -Fc → backups/finrag-<UTC time>.dump
BACKUP_DIR=/srv/backups KEEP_DAYS=14 scripts/backup.sh
docker compose exec -T db pg_dump -U finrag -Fc finrag > finrag.dump   # without local pg tools
```

Schedule it daily (cron: `15 3 * * * cd /srv/finrag && scripts/backup.sh`) and copy the folder
off the host. The dump holds everything that matters, including uploaded files until they are
indexed. `data/edgar` is a download cache.

### Restore

```bash
scripts/restore.sh backups/finrag-20261204T031500Z.dump finrag_restore   # into a new database
# check the printed counts, then point DATABASE_URL at finrag_restore and restart, or:
docker compose stop api worker
scripts/restore.sh backups/finrag-….dump finrag --replace
docker compose start api worker
```

**Restore test (2026-12-04):** a backup of the development database (9 companies, 27 filings,
11,232 passages, 2,237 XBRL facts; 45 MB) was restored into a new database. Row counts matched the
source exactly and migration `0004` was present. Vector search (HNSW), full-text search,
`/ready` and corpus stats all worked against the restored copy. It was then dropped.

## Companies and filings

```bash
docker compose exec api python -m app.ingestion NVDA INTC --years 5   # add/refresh now
docker compose exec api python -m app.ingestion AAPL --force          # re-index
```

Or from the app: **Library → Add company** (admins; `ALLOW_PUBLIC_INGEST=true` opens it to all).
Remove a company from its page (admins). New fiscal years appear when a company is re-ingested
after it files its 10-K.

## Stuck or failed jobs

- **Running for a long time:** a job whose worker died stays `running` until the stale-job rule
  lets another worker claim it (30 minutes after it started). Check the worker with `docker compose logs worker`.
- **Failed:** transient errors retry up to 3 times. Permanent failures (unknown ticker, no 10-K,
  unreadable upload) stop at once and send an alert. Fix the cause, then click **Retry** on the
  Operations page or call `POST /api/v1/jobs/{id}/retry`.
- **Worker restarts:** SIGTERM lets the current job finish (compose allows 2 minutes). A second
  signal exits at once, and the interrupted job is re-claimed later.

## Budget exceeded

When `DAILY_BUDGET_USD` is spent (summed from recorded usage, per UTC day):
- New questions get `budget_exceeded` (HTTP 503). A question that was answered and verified
  before is **replayed from history** at no cost, so the demo keeps working.
- Alerts fire at 80 % and 100 % (once per day each).
- To lift it: raise `DAILY_BUDGET_USD` and restart, or wait for 00:00 UTC. Look at Operations →
  spend per day, and at `answer_completed` logs sorted by `cost_usd`, to find what drove it.

## Model outage or rate limits

| Symptom (error code) | Meaning | Action |
|---|---|---|
| `llm_unavailable` (502) | Anthropic API unreachable / 5xx | Usually passes. Check status.anthropic.com. The SDK already retries 3 times |
| `rate_limited` (429) | Anthropic rate limit or our per-IP limit | Lower `IP_QUESTIONS_PER_MINUTE`, or raise the Anthropic tier |
| `llm_not_configured` (503) | key missing or rejected | Set or rotate `ANTHROPIC_API_KEY` |
| `upstream_error` (502) | other API error | Look up the request ID in the logs |

## Common errors

| Symptom | Fix |
|---|---|
| API exits: "Refusing to start: SECRET_KEY…" | set a 32+ character `SECRET_KEY` |
| `/ready` 503 "Database not ready" | Postgres down or not migrated: `docker compose run --rm api migrate` |
| `type "vector" does not exist` | run `CREATE EXTENSION vector;` as a superuser on the database |
| Adding a company fails with `sec_not_configured` | set `SEC_USER_AGENT` with a contact email |
| Answers arrive all at once instead of streaming | proxy is buffering: disable buffering for `/api/v1/sessions/*/query/stream` (nginx: `proxy_buffering off`; Caddy: `flush_interval -1`) |
| 413 `payload_too_large` | uploads over `MAX_UPLOAD_MB` / JSON bodies over `MAX_JSON_KB` |
| Everyone shares one rate limit | run uvicorn with `--proxy-headers` behind a trusted proxy (the image does) |
| Out of memory on start | give the container ≥2 GB; keep `WEB_CONCURRENCY=1` |
