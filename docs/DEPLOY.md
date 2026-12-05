# Deploying FinRAG

One Docker image runs everything: the API, the web app (served by the API from the same
origin) and the ingestion worker. It needs **Postgres 16+ with pgvector** and about
**2 GB of RAM** (the embedding model and the reranker are baked into the image and use ~1.2 GB).

| You need | Where it goes |
|---|---|
| `ANTHROPIC_API_KEY` | every answer uses Claude Haiku 5.5 with this key |
| `SEC_USER_AGENT` | `"Your Company you@company.com"` — SEC requires it to download filings |
| `SECRET_KEY` | 32+ random characters; signs visitor cookies (`python -c "import secrets; print(secrets.token_hex(32))"`) |
| `ADMIN_EMAILS` | e.g. `["you@company.com"]` — only these accounts can add companies and see Operations. If it's empty, the first account to register becomes admin, so set it before a public deploy |
| `DATABASE_URL` | Postgres with pgvector (`postgres://…` URLs from hosting providers are accepted) |
| Optional | `ALERT_WEBHOOK_URL` (Slack/Discord), `SENTRY_DSN`, `DAILY_BUDGET_USD` (default 10) |

Signing out signs an account out of every browser (cookies issued before stop working).

The API refuses to start in production with a missing or weak `SECRET_KEY` or `CORS_ORIGINS=*`,
and logs a warning for each other gap (no model key, no SEC contact, no alerting, no budget, no
`ADMIN_EMAILS`).

## Any Docker host (VPS, on-prem): docker compose

```bash
git clone <repo> finrag && cd finrag
cp .env.example .env          # set ANTHROPIC_API_KEY, SEC_USER_AGENT, SECRET_KEY, ADMIN_EMAILS
docker compose up -d --build --wait     # db + api (+ web) + worker; migrations run on start
docker compose exec api python -m app.ingestion --queue   # seed 30 companies (see below)
```

Open `http://<host>:8000`, create your account with an `ADMIN_EMAILS` address (or be the first
account), then add companies from **Library**.

Put a TLS-terminating proxy in front (Caddy is the shortest path):

```
finrag.example.com {
    reverse_proxy localhost:8000 {
        flush_interval -1    # stream answers (Server-Sent Events) without buffering
    }
}
```

Postgres is bound to `127.0.0.1:5433` only. Data lives in the `pgdata` and `appdata` volumes;
schedule `scripts/backup.sh` (see the [runbook](RUNBOOK.md#backups)).

## Render (blueprint)

`render.yaml` defines a web service (API + web app + in-process worker) and a Postgres database.

1. Render dashboard → **New → Blueprint** → select the repository.
2. Fill in the `sync: false` variables: `ANTHROPIC_API_KEY`, `SEC_USER_AGENT`, `ADMIN_EMAILS`,
   optionally `ALERT_WEBHOOK_URL`. `SECRET_KEY` is generated.
3. After the first deploy, open the shell and seed: `python -m app.ingestion --queue` (see
   [Seeding](#seeding-the-companies)).
4. Optional: copy the service's **Deploy Hook** URL into the GitHub secret `DEPLOY_HOOK_URL`, so
   tagging a release deploys it.

The plan needs ≥2 GB RAM (`standard`). Render Postgres supports `CREATE EXTENSION vector`, which
the first migration runs.

## Fly.io

```bash
fly launch --no-deploy --dockerfile Dockerfile          # creates fly.toml; internal port 8000
fly postgres create                                      # then: fly postgres attach <db-app>
fly secrets set ANTHROPIC_API_KEY=… SEC_USER_AGENT="…" SECRET_KEY=$(openssl rand -hex 32) \
  ADMIN_EMAILS='["you@company.com"]' WORKER_IN_PROCESS=true FORWARDED_ALLOW_IPS='*'
fly scale memory 2048
fly deploy
```

Connect to the Postgres app and run `CREATE EXTENSION IF NOT EXISTS vector;` once if the
migration can't (Fly Postgres images include pgvector). Health check path: `/ready`.

## Seeding the companies

The default seed list is **30 well-known companies** across sectors, 5 fiscal years each:
AAPL MSFT NVDA GOOGL AMZN META NFLX ADBE CRM INTC AMD ORCL (tech) · JPM BAC V MA BRK-B
(finance) · JNJ UNH PFE LLY (healthcare) · TSLA WMT KO PEP NKE MCD DIS (consumer) · XOM (energy)
· CAT (industrials). Override it with `SEED_TICKERS` / `SEED_YEARS`.

| Command | What it does |
|---|---|
| `python -m app.ingestion` | ingest the seed list now, in this shell (~1 min per filing, ~2.5 h for 30 × 5) |
| `python -m app.ingestion --queue` | queue one job per company and return; the worker(s) do the work in the background and the app is usable meanwhile (progress on **Library** and **Operations**) |
| `python -m app.ingestion NVDA INTC --years 3` | specific companies |
| `python -m app.ingestion AAPL --force` | re-index a company |

Seeding is resumable: filings already indexed are skipped, so an interrupted run just continues.
Re-running it once a year picks up new 10-Ks. It needs `SEC_USER_AGENT` (SEC rate limit:
10 requests/second; the client stays below it). Storage: roughly 400 passages and 5 MB of
Postgres per filing, ~1 GB for 30 × 5.

## Branding the deployment

The footer, `/privacy` and `/terms` name the operator. These are **build-time** values for the
web app (`VITE_OPERATOR_NAME`, `VITE_OPERATOR_URL`, `VITE_CONTACT_EMAIL`, `VITE_JURISDICTION`,
`VITE_SITE_URL`, `VITE_BUILT_BY_NAME`, `VITE_BUILT_BY_URL`, `VITE_SOURCE_URL`; see
`frontend/.env.example`):
- docker compose: put them in the root `.env`; `docker compose up -d --build` bakes them in.
- Release images: GitHub → Settings → Variables (repository variables with the same names).
- `docker build`: `--build-arg VITE_OPERATOR_NAME="…"`.

`VITE_SITE_URL` also adds the canonical link and absolute social-card URLs. Have the privacy and
terms pages reviewed for your jurisdiction before launch.

## Images from CI

Tagging `v*` publishes `ghcr.io/<owner>/<repo>:<version>` (and `:latest`) through
`.github/workflows/deploy.yml`, then calls `DEPLOY_HOOK_URL` when that secret is set. Any host
that pulls images can run it:

```bash
docker run -d -p 8000:8000 --env-file .env -v finrag-data:/data ghcr.io/<owner>/<repo>:latest api
docker run -d --env-file .env -v finrag-data:/data ghcr.io/<owner>/<repo>:latest worker
```

Container commands: `api` (migrate + serve), `worker`, `migrate`, `seed TICKER…`, or any command.

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | 8000 | listen port |
| `WEB_CONCURRENCY` | 1 | uvicorn processes (each loads the models: ~1.2 GB) |
| `RUN_MIGRATIONS` | 1 | apply migrations before serving |
| `FORWARDED_ALLOW_IPS` | `127.0.0.1` | proxies trusted for `X-Forwarded-For` (client IPs for rate limits). Set it to your reverse proxy's address. Use `*` only when the API can't be reached except through the proxy (Render and Fly do this), because any client can forge the header |
| `WORKER_IN_PROCESS` | false | run the ingestion worker inside the API process |

## Scaling notes

- **API instances**: stateless except the per-IP burst limiter and alert de-duplication, which are
  per process. Quotas and the daily budget are counted in Postgres and hold across instances.
- **Workers**: any number; jobs are claimed with `FOR UPDATE SKIP LOCKED`. Uploaded files are
  stored in Postgres until indexed, so workers don't need the API's disk.
- **Database**: the HNSW vector index handles hundreds of thousands of passages on a small
  instance; give Postgres ~1 GB RAM per 500k passages.

## Run the end-to-end tests against a deployment

```bash
cd frontend && npx playwright install chromium
E2E_BASE_URL=https://finrag.example.com npx playwright test   # expects the fixture companies
```

For a local run: create a database, `make migrate e2e-fixtures` with `DATABASE_URL` pointing at
it, `make serve`, then `make e2e`.
