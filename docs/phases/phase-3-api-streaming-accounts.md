# Phase 3 — API, streaming and accounts (detailed plan)

**Goal:** a production-grade backend contract for the new UI: versioned API, live progress
while an answer is built, per-user data, abuse and cost protection, and private documents.

## 3.0 Findings that shape this phase
- An answer takes 3–10 s (plan → retrieve → answer → verify). Without progress the UI looks
  frozen; LangGraph can emit an update after every node, which maps directly to UI stages.
- Every endpoint is a sync `def`, which FastAPI runs in a thread pool — nothing blocks the
  event loop today. A full async rewrite (async SQLAlchemy, async Anthropic client) would
  touch every module for no measurable gain at this scale. **Decision:** keep sync handlers +
  thread pool; the streaming endpoint runs the graph in a worker thread and relays events
  through an async queue. Revisit if profiling ever shows thread-pool saturation.
- Anyone can currently read every session and trigger EDGAR ingestion. Ingestion costs CPU
  time; answers cost API money. Both need identities and limits before the app is public.
- Third-party auth (Clerk/Auth.js) adds an external account and per-user pricing to a tool
  agencies will self-host. **Decision:** built-in auth — anonymous visitor identity by default
  (signed cookie), optional email + password accounts, an admin role, and API keys for scripts.

## 3.1 API v1
- All routes under `/api/v1`; `/health` stays at the root for load balancers.
- One error shape everywhere: `{"error": {"code", "message", "request_id"}}` (validation
  errors list their fields). Codes: `not_found`, `validation_error`, `unauthorized`,
  `forbidden`, `rate_limited`, `quota_exceeded`, `llm_unavailable`, `llm_not_configured`,
  `edgar_not_configured`, `upstream_error`, `internal_error`.
- Response models (Pydantic) on every route so OpenAPI is complete; `openapi.json` exported to
  `frontend/src/api/schema.d.ts` with `openapi-typescript` (`make api-types`).
- Input caps: question ≤ 1,000 chars, titles ≤ 120, uploads ≤ 20 MB.

## 3.2 Streaming answers (SSE)
`POST /api/v1/sessions/{id}/query/stream` → `text/event-stream`:

| event | data |
|---|---|
| `stage` | `{stage, label, detail}` — resolving → planning → retrieving (n passages from k filings) → answering → computing → verifying (k/n figures) → done |
| `answer` | the full response object (same as the blocking endpoint) — sent once, **after verification**, so unverified text never reaches the client |
| `chart` | `{title, unit, series:[{name, points:[{x, y}]}]}` when the answer covers several years or companies (built from XBRL facts) |
| `error` | the standard error object |

The blocking `POST …/query` stays (scripts, evals). Both paths share one function.

## 3.3 Identity, accounts, roles
- **Visitor:** first request gets a signed, httpOnly `finrag_sid` cookie → a `users` row with
  `kind=anonymous`. Sessions belong to a user; other users get 404.
- **Accounts:** `POST /auth/register|login|logout`, `GET /auth/me`. Passwords hashed with
  scrypt (stdlib). Logging in adopts the visitor's sessions.
- **Roles:** `admin` (first account created, or `ADMIN_EMAILS`) can add/delete companies;
  `user` can ask questions and upload documents. `ALLOW_PUBLIC_INGEST=true` lets anyone add companies.
- **API keys:** `POST /auth/api-keys` → `Authorization: Bearer frk_…` for scripts and evals.

## 3.4 Limits and budgets
- Per-user daily question quota (`QUOTA_ANONYMOUS=20`, `QUOTA_USER=200`, admin unlimited), counted from stored turns.
- Per-IP burst limit (sliding window, in-process; 10 questions/min) — single-instance safe; Redis-backed when scaled out (Phase 5).
- Global daily spend cap (`DAILY_BUDGET_USD`) from recorded usage; over budget → `quota_exceeded`.
- `GET /api/v1/usage` → the caller's questions today, quota, and cost.

## 3.5 Private documents (moved from Phase 2)
- `POST /api/v1/documents` (PDF, HTML, TXT/MD) → parsed (pypdf for PDF, the 10-K parser for
  HTML), chunked, embedded **in the request's background job**, stored with
  `workspace_id = user id`. `GET/DELETE /api/v1/documents`.
- A session can attach documents (`PUT /sessions/{id}/documents`); retrieval then searches
  them alongside the planned companies, and citations point to the document and page.

## 3.6 Tests
- Error envelope + codes; auth flows (register, login adopts visitor sessions, isolation
  between users, admin-only ingestion, API keys); quotas/rate limits/budget; SSE event
  sequence (fake LLM) incl. error mid-stream; chart events; uploads (PDF/TXT) end to end with
  fake embeddings; OpenAPI export is stable.

## Done when
The API is versioned with one error format and complete OpenAPI types; answers stream stage
by stage; anonymous visitors are isolated and quota-limited; admins control ingestion; users
can ask about their own documents.

---
**Status: ✅ complete.**

What shipped
- **`/api/v1`** for every endpoint (plus an unversioned `/health` probe), typed response models
  for all routes, and one error envelope `{"error": {code, message, request_id, fields?}}` —
  including validation errors, unknown routes and unhandled exceptions (no internals leak).
  Model failures map to `llm_not_configured` (503), `rate_limited` (429 + `Retry-After`),
  `llm_unavailable` / `upstream_error` (502).
- **Streaming**: `POST /sessions/{id}/query/stream` (Server-Sent Events) relays pipeline stages
  live, then `chart`, `answer` (same body as the blocking endpoint), `error`, and always `done`;
  15 s keep-alives; limits are checked before the stream opens.
- **Identity without a vendor**: signed httpOnly visitor cookie → `users` row; register upgrades
  it in place (work kept), login merges visitor work into the account; scrypt passwords; first
  account (or `ADMIN_EMAILS`) is admin; API keys (`frk_…`, hashed, shown once). Every session,
  document, upload job and private chunk is owner-scoped (404 for everyone else).
- **Limits**: per-user daily quotas (20 visitor / 200 account / admin unlimited), per-IP
  10 questions/min, global daily spend cap from recorded usage, question length cap; `GET /usage`.
- **Private documents**: upload PDF / HTML / TXT / Markdown (≤ 20 MB, ≤ 50 per user) → indexed by
  the worker → attach to a conversation with `PUT /sessions/{id}/documents`; questions then
  search those documents alongside (or instead of) filings. Scanned PDFs fail with a clear reason.
- **Admin-gated ingestion** in production (`ALLOW_PUBLIC_INGEST` to open it).
- **Contract**: `make api-types` exports OpenAPI and generates `frontend/src/api/schema.d.ts`;
  CI fails if the committed schema is stale. The current frontend now talks to `/api/v1` with
  cookies (the full UI rewrite is Phase 4).

Tests: 191 unit + DB tests (26 new: identity, forged cookies, register/login merge, isolation,
API keys, quotas, IP burst, budget, SSE event order + error event + visitor cookie on stream,
upload → index → attach → isolate → delete, type/size limits, scanned PDF, ingest permission)
+ 13 integration. ruff + mypy clean. Smoke-tested live against the seeded database.

Decision kept from the plan: handlers stay synchronous (FastAPI runs them in its thread pool);
the SSE endpoint runs the pipeline in a worker thread and relays events through a queue.
