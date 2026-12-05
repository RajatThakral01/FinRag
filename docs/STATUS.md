# FinRAG status

**As of 5 December 2026 · version 0.5.0 · branch `main` (commit `fa0d2fc` and later)**

## Where it stands

| Area | State | Detail |
|---|---|---|
| Build (roadmap phases 0–6) | ✅ complete | [ROADMAP.md](ROADMAP.md), [phases/](phases/) |
| QA (phases A–F) | ✅ complete, no S1/S2 open | [QA_REPORT.md](QA_REPORT.md), [qa/FIXES.md](qa/FIXES.md) |
| Data | 29 of 30 seed companies × 5 10-Ks indexed, re-indexed 5 Dec 2026 with the final chunker | see XOM below |
| Tests | 507 pass: 455 backend unit/DB, 13 integration, 28 frontend unit, 11 Playwright e2e; ruff, mypy, oxlint, prettier clean | `make lint test test-web test-integration e2e` |
| Deployment | ready, **not deployed yet** | [DEPLOY.md](DEPLOY.md), `render.yaml`, `Dockerfile` |

## Measured quality (QA re-test)

| Measure | Result |
|---|---|
| Correct answers, 63 golden questions | 100 % |
| Answers with every figure verified | 88 % |
| Wrong figure shown as verified or computed | 0 |
| Same badge in 3 runs of the same question | 9 of 10 questions |
| Latency p50 / p95 | 5.8 s / 13.6 s |
| Cost per answer | $0.0019 (Claude Haiku 5.5) |

## Defects

| Severity | Found | Fixed | Open |
|---|---|---|---|
| S1 (wrong number shown as right) | 12 | 12 | 0 |
| S2 (misleading or blocking) | 15 | 15 | 0 |
| S3/S4 | 46 | 45 | 1 |

## Open items

| Item | Impact | Possible next step |
|---|---|---|
| The model sometimes pastes a table row or does a small sum itself, despite the prompt (S4) | Those figures are left unverified, so the answer loses the "fully verified" badge (4 of 30 answers in the re-test, all figures correct). Never marks a wrong figure verified | Strip pasted table rows in finalize, or verify a pasted row against its source row as a whole |
| XOM has no data | The SEC ticker map now points XOM to a new ExxonMobil holding company (CIK 2115436) with no 10-K yet | Map XOM to the old filer (CIK 34088) or swap in another energy company in `SEED_TICKERS` |

## To do before or at launch (needs a person)

1. **Set `ADMIN_EMAILS`** in production. If it's empty, the first account registered becomes admin.
2. **Set `SECRET_KEY`, `ANTHROPIC_API_KEY`, `SEC_USER_AGENT` and `DATABASE_URL`**. Startup checks
   refuse a weak or missing secret in production.
3. **Tick the human checklists:** the 15 figures in
   [qa/phase-a-human-checklist.md](qa/phase-a-human-checklist.md) and the 15 citations in
   [qa/phase-d-human-citation-checklist.md](qa/phase-d-human-citation-checklist.md) (about 15
   minutes each).
4. **Deploy** following [DEPLOY.md](DEPLOY.md), then run `make seed` (or let the worker ingest)
   and check `/ready`.
5. **Optional:** record the demo following [DEMO_SCRIPT.md](DEMO_SCRIPT.md) and publish the
   [case study](CASE_STUDY.md).

## Local development notes

- `make dev` starts the database, migrations, API on :8000, worker and web on :3000. After
  pulling, restart it so the API and worker load the latest code; migrations are at head `0006`.
- QA eval runs wrote test conversations into the local dev database. Delete them from the app or
  reset the database if you want a clean history.
- Running `make eval` or `evals/phase_d_run.py` uses the Anthropic API (about $0.002 per answer).

## Document map

| Doc | Use it for |
|---|---|
| [README.md](../README.md) | what it is, quick start, commands |
| [CASE_STUDY.md](CASE_STUDY.md) | the portfolio write-up: problem, decisions, results |
| [ROADMAP.md](ROADMAP.md), [phases/](phases/) | the original plan and what each phase built |
| [QA_PLAN.md](QA_PLAN.md), [QA_REPORT.md](QA_REPORT.md), [qa/](qa/) | how it was tested and what was found |
| [DEPLOY.md](DEPLOY.md), [RUNBOOK.md](RUNBOOK.md) | running it in production |
| [DEMO_SCRIPT.md](DEMO_SCRIPT.md) | a 2-minute demo walk-through |
