# Phase 6 — Portfolio and launch (detailed plan)

**Goal:** make the work visible and credible to agency clients. A visitor should see real
answers before typing anything. A prospective client reading the case study should find
measured numbers and the reasoning behind each decision. The operator should have everything
needed to put it live (legal pages, data deletion, seed data, demo recording).

## 6.0 Findings that shape this phase
- **No real answers exist yet**: the Anthropic key is added at handoff. Anything that shows an
  answer must come from a real, stored answer, never a mock-up presented as one. So the landing
  page gets a **showcase** of answers an admin picks from real threads. It stays hidden until one
  exists, and filling it takes the user two clicks after the first questions.
- Numbers already measurable without the key: retrieval recall (offline eval), test counts,
  bundle size, Lighthouse scores, corpus size, per-answer cost from token prices. Answer accuracy
  and latency need `make eval` with the key; the case study marks those slots instead of
  guessing.
- The landing page, the scorecard and the "How it works" section exist from Phase 4. This phase
  adds the showcase, the tech stack, legal links and social metadata, and refreshes the
  scorecard from a new eval run.
- A privacy policy promises deletion, so users need a way to delete their data: **delete
  account / my data** (also for anonymous visitors).
- The agency's name, URL and contact aren't known yet. They are configured in one place
  (`VITE_OPERATOR_*` build variables) so legal pages and the footer pick them up.

## 6.1 Showcase: real answers on the landing page
- Migration `0005`: `sessions.featured_at` (nullable timestamp).
- `POST /api/v1/sessions/{id}/feature` / `DELETE …/feature` (admins; featuring also shares the
  thread).
- Public `GET /api/v1/showcase` returns up to 3 featured threads. For each: the first generated
  answer whose figures verified (question, answer, citations with quotes, verification, chart,
  usage) plus the share token. The response is cached for 60 s and never includes owner data.
- Landing **"Real answers"** section shows the answer card (citations open the evidence panel,
  the verification badge, the chart) with "Open the full thread". It is hidden while empty.
- Thread menu (admins): "Feature on landing page" / "Remove from landing page".

## 6.2 Landing page polish
- **Built with** section: the stack grouped as AI, retrieval, data, app and ops, one line on why
  each was chosen.
- Scorecard refreshed from `make eval-retrieval` (re-run now) and the current test counts. An
  answer-accuracy slot appears once `make eval` results exist (`evals/results/eval_latest.json`
  is read at build time, so the numbers can't be hand-tuned).
- Footer: privacy, terms, SEC data attribution, API docs, "built by" (operator config).
- SEO and sharing: Open Graph and Twitter meta, a 1200×630 social card (`og.png`, rendered from
  the real UI), `robots.txt`, canonical URL from `VITE_SITE_URL`.

## 6.3 Legal and data control
- `/privacy`: what is stored (visitor cookie, questions/answers, uploads, account email,
  scrypt-hashed password), who processes it (Anthropic for answers, the host), retention, deletion,
  contact. `/terms`: not financial advice, accuracy limits, acceptable use, SEC data attribution.
  Both read operator name/contact/jurisdiction from configuration.
- `DELETE /api/v1/me`: removes the identity and everything attached to it (threads, turns,
  uploads and their passages, API keys) and clears the cookie. Settings gets a danger zone with
  a confirmation dialog.

## 6.4 Seed data
- Default seed list: **30 well-known companies** across sectors (tech, finance, healthcare,
  consumer, energy, industrials), 5 fiscal years. `make seed` resumes; already-indexed filings
  are skipped.
- `docs/DEPLOY.md`: seeding a deployment (~1 min per filing, ~2.5 h for 30 × 5 once; can run
  in the background through the worker queue via `--queue`).

## 6.5 README rewrite
- Hero screenshot plus a gallery of the real UI (landing, company, compare, evidence,
  operations). Answer screenshots are added at handoff with the key.
- Mermaid architecture diagram (renders on GitHub).
- **One-command local start**: `make dev` runs the API, the worker and the web app together.
- Links to the case study, the scorecard, deploy docs and the runbook.

## 6.6 Case study (`docs/CASE_STUDY.md`)
Problem → constraints → architecture → key decisions (with the alternatives rejected) → results
with numbers (measured now: retrieval recall, test suite, bundle, Lighthouse, cost model; to be
filled from `make eval`: answer accuracy, verification rate, latency) → what's next. Written to
be pasted into the agency site.

## 6.7 Demo video
- `docs/DEMO_SCRIPT.md`: a 90-second shot list and voice-over.
- `npm run demo:record`: a Playwright script that drives the exact flow (add a ticker → watch
  ingestion → ask a comparison → chart → click a citation → highlighted passage) and records a
  1440×900 video. It needs the key and a running server. The flow runs at human pace with
  on-screen captions, so the result can be edited into the final video.

## 6.8 Tests
Showcase privacy and selection rules, feature/unfeature authorization, account deletion
(cascade, other users untouched, cookie cleared), legal routes render, e2e: landing showcase
hidden when empty, delete-my-data flow.

## Done when
Landing, legal pages, showcase, case study, README, demo script and seed list are in the repo.
The remaining steps need the user's key and accounts: run eval, feature answers, record video,
deploy, link from the agency site. They are listed in the handoff.

## Status: ✅ complete (5 December 2026)

What was built:
- **Showcase** (6.1): migration `0005` (`sessions.featured_at`), admin feature/unfeature routes,
  public `GET /showcase` (60 s cache, only generated answers that are verified or have no figures
  and use public sources only, no owner data). A lazy **Example** section on the landing page
  appears once something is featured; admins get "Feature on landing page" in the thread menu.
- **Landing** (6.2): a **Built with** section, footer (privacy, terms, SEC attribution, API docs,
  built-by), Open Graph/Twitter metadata, a 1200×630 `og.png` rendered from the real UI and
  `robots.txt`. With `VITE_SITE_URL` set, a Vite plugin adds the canonical link, `og:url` and
  absolute image URLs. The **scorecard is generated**: `make scorecard` (`backend/scripts/scorecard.py`)
  writes `frontend/src/content/scorecard.json` from `evals/results/retrieval_latest.json`, from
  `eval_latest.json` once a full `make eval` exists (smoke runs under 20 cases are ignored), and
  from the test counts. The landing page shows the generation date.
- **Legal and data control** (6.3): `/privacy` and `/terms` read the operator from `VITE_OPERATOR_*`
  build variables. They are passed through as Docker build args, compose args from `.env`, and
  GitHub repository variables in the release workflow. `DELETE /me` and a Settings danger zone
  with a typed confirmation remove the identity and everything attached.
- **Seed data** (6.4): 30 companies × 5 years by default, all verified to resolve on EDGAR.
  `python -m app.ingestion --queue` hands the work to the worker. Covered in DEPLOY.md
  ("Seeding the companies", "Branding the deployment").
- **README** (6.5): hero, results table, screenshot gallery, Mermaid architecture, and the new
  endpoints. **`make dev`** (`scripts/dev.sh`) starts the database, migrations, API, worker and
  web app in one terminal with prefixed logs. Ports are configurable and Ctrl-C stops the whole
  process tree (tested on 8020/3020). `make db-up` no longer hangs when Docker Desktop is wedged:
  it checks for a running database first and gives `docker info` 5 seconds.
- **Case study** (6.6): `docs/CASE_STUDY.md` with measured retrieval results, test counts, bundle
  size and a cost model. Answer accuracy, latency and Lighthouse are marked ⟨eval⟩ slots.
- **Demo** (6.7): `docs/DEMO_SCRIPT.md` (90-second shot list, voice-over, cut-downs) and
  `npm run demo:record` (`frontend/demo/`): a 1440×900 Playwright recording at human pace with
  captions. It type-checks and lists, but hasn't been run yet because it needs the model key.
- **Tests** (6.8): `tests/unit/test_launch.py` (11 tests: showcase rules, feature authorization,
  unshare/unfeature, delete-me cascade with other users untouched, request ID on unhandled
  errors). Two new Playwright tests: legal pages from the footer with the showcase hidden when
  empty (desktop and phone), and the delete-my-data flow. All 11 Playwright runs pass against
  the fixture database.

Final checks: ruff and ruff format (app, tests, evals, alembic, scripts), mypy, 255 backend tests
(plus 13 integration tests deselected by default), API types regenerated, tsc, oxlint, prettier,
20 vitest tests, production build (main chunk 442.8 KB / 141 KB gzip; it grew from 407 KB in
Phase 4 through dependencies, not new app code in the main chunk).

Needs the operator (listed in the handoff): run `make eval` and `make scorecard`, feature real
answers, record the demo, set the `VITE_OPERATOR_*` values, have the legal pages reviewed, deploy.
