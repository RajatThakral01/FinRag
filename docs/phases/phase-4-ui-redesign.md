# Phase 4 — UI/UX redesign (detailed plan)

**Goal:** a product that looks and feels like a funded fintech tool and shows off what the
system does: research answers you can **trust and check**, with company data that's useful
even before you ask anything.

## 4.0 Findings that shape this phase
- The current UI is a chat clone: ~1,700 lines of CSS modules and inline styles, grey on grey,
  and its types predate Phases 1–3. It can't show citations with quotes, verification, charts,
  stages, companies, documents or accounts. **Rewrite rather than restyle.**
- The API now gives the UI much more to work with: stage events over SSE, per-citation quotes,
  figure-level verification, XBRL time series, filings with SEC links, jobs with progress,
  uploads, identity and usage. The generated OpenAPI types (`src/api/schema.d.ts`) give
  end-to-end type safety.
- Things the roadmap's UX needs that the API doesn't have yet (added here, small):
  1. **Filing context** for the evidence panel: a passage's neighbours in the same filing, so
     the reader can scroll around the cited span → `GET /chunks/{id}/context`.
  2. **Read-only share links** for a thread → share token on sessions (migration `0003`),
     `POST/DELETE /sessions/{id}/share`, public `GET /shared/{token}`.
  3. **Corpus stats** for the landing page (companies, filings, passages, facts) → `GET /stats`.
- The agency's brand assets aren't available yet → a token-based theme (one accent + semantic
  colours in CSS variables) that can be re-branded by editing one file.

## 4.1 Stack decisions
| Concern | Choice | Why |
|---|---|---|
| Styling | **Tailwind CSS v4** (`@tailwindcss/vite`), tokens as CSS variables | replaces all CSS modules; light/dark from the same tokens |
| Primitives | **Radix UI** (dialog, popover, tooltip, tabs, dropdown, toast) + own styled components in `components/ui` (shadcn-style, hand-written: the shadcn CLI expects network/templates) | accessible by default (focus traps, ARIA, keyboard) |
| Command palette | `cmdk` | ⌘K: companies, threads, actions, theme |
| Data | **TanStack Query** over a typed fetch client (`openapi-fetch` + generated types) | caching, polling for jobs, invalidation after mutations |
| Charts | **Recharts** | multi-series line/bar, tooltips; PNG/CSV export |
| Markdown | keep `react-markdown` + `remark-gfm`; citation markers `[n]` turned into chips | |
| Routing | react-router 7, route-level `lazy()` code splitting | |
| Fonts | Inter (UI) + JetBrains Mono (figures) via `@fontsource` (self-hosted, no Google request) | privacy + performance |
| Removed | react-syntax-highlighter (unused weight), all CSS modules, old components/contexts | |

## 4.2 Information architecture
```
/                    Landing: what it is, live stats, how it works (pipeline), scorecard, CTA
/app                 Research workspace (new thread; example questions; recent threads)
/app/s/:sessionId    A thread: answers + evidence panel
/app/c/:ticker       Company: key metrics, multi-year charts, filings (SEC links), "Ask about…"
/app/compare         Compare up to 4 companies on any XBRL metric (chart + table, CSV)
/app/library         Companies (add from EDGAR with live job progress, remove) + your documents (upload, status, delete)
/app/settings        Account (register / sign in / out), usage & quota, API keys, theme
/shared/:token       Read-only shared thread (no sidebar, "Open FinRAG" CTA)
```

## 4.3 The workspace (main screen)
- **Layout:** left nav rail (threads, companies, library, compare, settings) · centre thread ·
  right **evidence panel** (resizable; a bottom sheet under 1024 px).
- **Answer card** (not a bubble): question (with "interpreted as …" when the follow-up was
  resolved), answer markdown with **citation chips** `[n]`, then a footer row:
  - **Verification badge** — `4/4 figures verified` (green) / `partial` (amber) / `unverified`
    (red) / `no figures`; expands into a table: figure → status → source chip.
  - **Computations** — each calculation with its inputs and formula ("(391.0 − 383.3) / 383.3 = 2.0%").
  - Confidence, cache hit, sources count, latency, cost.
- **Citation chip**: hover → tooltip with the quoted span and source (company · FY · section);
  click → evidence panel opens that passage with the **quote highlighted**, plus neighbouring
  passages from the same filing (scrollable), table rendering for table chunks, "Open on
  SEC.gov" link, and filing metadata (form, FY, period end, accession).
- **Live pipeline timeline** from SSE `stage` events: Reading conversation → Planning →
  Searching filings (detail: AAPL FY2023–2024) → Writing → Verifying figures → Done, with
  per-stage timing; collapses into a one-line summary once the answer arrives.
- **Chart card** when the answer has a series (multi-year / multi-company): line chart,
  values formatted by unit ($B / %), PNG and CSV download.
- **Refusals & failures** are designed states, not errors: out-of-scope (with "Add INTC" action
  when the backend suggests a company), withheld (verification failed), no evidence, quota
  exceeded (with "create an account" CTA), model not configured.
- **Composer:** autosizing textarea; `@` opens company autocomplete (indexed companies) and
  inserts the name; document attach button (choose from your uploads → `PUT …/documents`,
  attached docs shown as chips); Enter to send, Shift+Enter newline; disabled with a reason
  while streaming or when over quota; remaining-questions hint.
- **Suggested follow-ups** under the latest answer (deterministic, no extra LLM call): from its
  companies, years and metric — "Show the 5-year trend", "Compare with MSFT", "What drove
  the change?", "What are the main risk factors?".
- **Thread actions:** rename, delete, export Markdown, print/PDF (print stylesheet), share link
  (copy; revoke).
- **Trace drawer** (per answer): node-by-node latency, tokens, effort and cost from `usage.by_node`.
- **Command palette (⌘K):** go to company, new thread, recent threads, compare, library,
  toggle theme.

## 4.4 Company page
Header (name, ticker, sector, fiscal year end, filings indexed, "Ask about {name}"); KPI tiles
for the latest year (revenue, net income, operating margin, free cash flow, diluted EPS) with
YoY change; metric picker + multi-year chart; filings table with SEC links and passage
counts; section coverage; empty/ingesting state with job progress.

## 4.5 Landing page
Hero ("Answers from SEC filings you can verify") with a primary CTA into a pre-filled demo
question; live stats from `/stats`; "How it works" (plan → hybrid retrieval → XBRL facts →
cited answer → figure verification) as an animated pipeline; feature grid (verification,
citations to the exact line, any SEC company, your own documents, API); scorecard from the
golden-set evals; footer. Fast: static, lazy-loads the app bundle.

## 4.6 Quality bar
- Responsive to 375 px (nav becomes a drawer, evidence a bottom sheet).
- WCAG AA contrast in both themes, visible focus rings, full keyboard use (⌘K, Esc closes
  panels, arrow keys in menus), labelled controls, `aria-live` for streaming stages.
- Every view has empty, loading (skeleton), error (with retry) and offline states.
- Route-level code splitting; charts and markdown loaded lazily; no Google Fonts request.
- Numbers use tabular figures and consistent formatting (`$391.0B`, `24.3%`, `FY2024`).

## 4.7 Backend additions
- `GET /chunks/{id}/context?before=&after=` → `{chunk, before[], after[], document}` (owner rules as `/chunks/{id}`).
- Migration `0003`: `sessions.share_token` (unique, nullable). `POST /sessions/{id}/share` →
  `{token}`; `DELETE` revokes; `GET /shared/{token}` → `{title, created_at, turns}` (no auth;
  only answers, never user info).
- `GET /stats` → `{companies, filings, passages, facts, documents}` (public, cached 60 s).
- Tests for each; regenerate API types.

## 4.8 Tests
- Backend: pytest for the three additions (incl. privacy of shared threads and context of private chunks).
- Frontend: **Vitest + Testing Library** for the logic that can break silently: citation-chip
  parsing, number formatting, SSE parser, follow-up suggestions, Markdown export; a smoke render
  of the main routes with a mocked API. `npm run build` + `oxlint` in CI.

## Done when
A first-time visitor can land, run the demo, watch the pipeline stages, get a cited and
verified answer with a chart, and click through to the highlighted passage and its filing
on SEC.gov in under 60 seconds; companies, comparison, library and settings all work on
desktop and on a phone.

---
**Status: ✅ complete.**

What shipped
- **New frontend from scratch** (old CSS modules, contexts and components removed): Tailwind v4
  design tokens with light/dark themes (re-brand by editing the variables in `src/index.css`),
  self-hosted Inter + JetBrains Mono, Radix primitives, TanStack Query over a client typed from
  the OpenAPI schema, route-level code splitting (main bundle 130 kB gzip; charts and markdown
  load on demand).
- **Workspace**: thread list with rename/delete, ⌘K palette (companies, threads, actions, theme),
  answer cards with citation chips (hover = quoted span, click = evidence), verification badge
  that expands to every figure → status → source, calculations shown with their formula, live
  pipeline timeline from SSE stages, chart card (line/bar, CSV, PNG), sources list, trace
  (per-node latency, tokens, effort, cost), deterministic follow-up suggestions, designed refusal /
  withheld / no-evidence / quota / not-configured / offline states, "Add INTC" action on refusals,
  composer with `@company` autocomplete and per-thread document attachments, share link, Markdown
  export, print-to-PDF stylesheet.
- **Evidence panel**: the cited passage with the quote highlighted (cell by cell inside tables),
  two passages either side from the same filing, filing metadata and a link to the 10-K on SEC.gov;
  previous/next source; side panel on desktop, bottom sheet on phones.
- **Company pages** (KPI tiles with YoY change, operating margin, 5Y/10Y/All history for any
  metric, filings with SEC links, section coverage), **Compare** (up to 4 companies, any metric or
  margin, chart + table + CSV, URL-shareable), **Library** (EDGAR search → add with live job
  progress; drag-and-drop uploads with indexing status), **Settings** (guest → account, sign in/out,
  usage and quota, API keys shown once with a curl example, theme), **Landing** (live corpus stats,
  how-it-works, features, measured scorecard), **Shared thread** page (read-only, evidence works).
- **Backend additions**: `GET /chunks/{id}/context`, share links (migration `0003`,
  `POST/DELETE /sessions/{id}/share`, public `GET /shared/{token}` without owner data),
  `GET /stats`, `suggested_tickers` on refusals.

Checked: TypeScript strict build, oxlint, Prettier, 20 Vitest tests (citation linking and
highlighting incl. HTML escaping, number formatting, SSE parsing, chart pivot/CSV/ranges,
follow-ups, Markdown export, AnswerCard behaviour); backend 196 tests. Visually reviewed
against the real database in dark, light and a 390 px phone viewport (landing, new thread,
thread, verification, trace, evidence, company, compare, library, settings, palette, error states).

Not done here (needs the user's assets / key): agency brand colours and fonts, real-answer
screenshots for the case study, Lighthouse run on the deployed site (Phase 5/6).
