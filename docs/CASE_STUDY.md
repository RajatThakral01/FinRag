# Case study: FinRAG, answers from SEC filings you can check

*A research tool that answers questions about US public companies from their annual reports. It
shows where each sentence comes from and checks every number before the reader sees it.*

> Every number below was measured on 5 December 2026 (answer figures: the golden evaluation and
> the QA re-test, see [QA_REPORT.md](QA_REPORT.md)).

---

## The problem

Analysts, founders and students read 10-K annual reports to answer questions like *"How did
NVIDIA's gross margin change over the last three years?"* or *"Compare Apple and Microsoft's R&D
spending."* The reports are long (often 100+ pages), fiscal years don't match calendar years, and
the numbers that matter are spread across tables, notes and narrative.

General-purpose chatbots answer these questions fluently and are often wrong. They mix up fiscal
years, round inconsistently or invent figures, and they give no way to check. In finance a
confident wrong number is worse than no answer.

## Constraints

- **Trust over fluency.** Every figure must be traceable to a source the reader can open. If it
  can't be, the tool says so instead of answering.
- **Any listed company, not a fixed demo set.** Adding a company has to be a button, not a
  data-engineering project.
- **Low running cost.** One small model (Claude Haiku 5.5) behind a single API key, with a daily
  spend cap.
- **One deployable unit.** A small team must be able to run, back up and debug it: one container
  image and one database.

## Architecture

```mermaid
flowchart LR
  UI[React app] -- "REST + SSE" --> API[FastAPI]
  API --> P{Plan}
  P -- retrieve --> S["Hybrid search<br/>+ XBRL facts"]
  S --> A["Answer<br/>(citations + compute tool)"]
  A --> V{"Verify<br/>every figure"}
  V -- "repair once" --> A
  V --> F[Finalize]
  S <--> DB[("Postgres + pgvector")]
  W[Worker] --> DB
  EDGAR[(SEC EDGAR)] --> W
```

1. **Ingestion.** A background worker downloads a company's 10-K filings (HTML) and its XBRL
   financial data straight from SEC EDGAR. It parses the filing structure (Items, tables, units),
   chunks and embeds the text locally, and stores passages and facts in Postgres. That takes about
   a minute per filing.
2. **Planning.** One structured-output call decides the route (answer, refuse, or retrieve), the
   companies, the fiscal years, the metric and the search queries.
3. **Retrieval.** For each company, search is scoped to the right filings: pgvector similarity
   plus Postgres full-text, fused with reciprocal-rank fusion and reranked by a local
   cross-encoder. Questions about figures also get a table of the company's XBRL facts.
4. **Answer.** Passages go to Claude as citable documents, so every sentence links to its source.
   All arithmetic goes through a strict `compute` tool; the model never does math in its head.
5. **Verification.** Code, not a second model, matches every number in the answer to a cited
   passage, an XBRL fact or a computation, allowing for units, scale and rounding. A failing answer
   is repaired once. Figures that still fail are flagged in the answer, and an answer with no
   traceable figure is withheld with an explanation.

## Key decisions

| Decision | Alternatives rejected | Why |
|---|---|---|
| **Postgres is the only datastore** (vectors, full-text, facts, threads, cache, job queue, uploads) | Pinecone/Qdrant + Redis + S3 | One thing to host, back up, migrate and restore. The restore was tested end to end. pgvector's HNSW index is fast enough at this scale. |
| **Parse EDGAR HTML, not PDFs** | PDF conversion, third-party data APIs | Filings are published as HTML. Parsing the structure directly keeps tables, units and Item boundaries that PDF conversion loses. |
| **XBRL facts next to the text** | Text-only retrieval | Headline figures come from what the company itself tagged, exactly. On retrieval alone this lifted evidence coverage from 45/50 to **50/50**. |
| **Verification in code** | A second "judge" model | It can name the exact figure that failed, costs nothing, and is deterministic, so it can be tested. |
| **Calculator tool for all math** | Letting the model compute | Growth rates and margins are where models make silent errors. |
| **Stream pipeline stages, not tokens** | Token streaming | Unverified text never reaches the reader. The UI shows each stage live instead, so the wait stays legible. |
| **One small model** (Haiku 5.5) | A larger model for answers | Retrieval and verification do the heavy lifting, so the model only has to write from given evidence. Cost per answer stays around a fifth of a cent. |
| **Cache retrieval, not answers** | Answer caching | Answers and verification always run fresh. Cached retrieval is invalidated when a company is re-ingested. |

## Results

### Retrieval: does the evidence reach the model?

50 golden questions with known answers over 9 companies × 3 years of filings (27 10-Ks, 11,232
passages), no API calls
(`make eval-retrieval`):

| Configuration | recall@5 | recall@8 | time per question |
|---|---:|---:|---:|
| Vector + full-text, RRF | 80 % | 86 % | 0.03–0.09 s |
| + cross-encoder rerank | 88 % | 90 % | ~1.1 s |
| **Full pipeline view** (+ XBRL facts) | **100 %** (50/50) | **100 %** (50/50) | ~1.1 s |

Reranking adds about a second per question and closes most of the gap. The XBRL facts document
covers the rest: every question text search missed asks for an exact figure or a growth rate.

### Answers

63 questions across metrics, comparisons, growth calculations, narrative, follow-ups and
deliberate refusals (`make eval`; thresholds in `backend/evals/thresholds.json` gate CI nightly):

| Metric | Result | Gate |
|---|---:|---:|
| Correct answers | **63/63 (100 %)** | ≥ 80 % |
| Answers with every figure verified | **51/58 (88 %)** | ≥ 85 % |
| Answers with citations | **58/58 (100 %)** | ≥ 90 % |
| False refusals | **0** | ≤ 1 |
| Latency p50 / p95 | **5.8 s / 13.6 s** | p95 ≤ 45 s |
| Cost per answer | **$0.0019** | ≤ $0.02 |

Each figure in those answers was also checked against the SEC's own data by a separate audit
script. Of 545 figures in the QA re-test, none that was marked verified or computed was wrong. The
7 answers that aren't fully verified contain arithmetic the model did itself instead of using the
calculator, or table cells quoted without their unit; the answer flags those figures.

**Cost:** about 3 Haiku 5.5 calls per answer, measured at **$0.0019 per answer** on the golden set
(and $0.0030 mean under the Phase F load test). At the default $10 daily cap that allows several
thousand answers a day. Once the cap is
spent, verified answers to repeated questions are replayed from history at no cost.

### Engineering

| | |
|---|---|
| Automated tests | **507**: 455 backend unit and database tests (including 120+ adversarial verifier cases), 13 integration tests, 28 frontend unit tests, 11 Playwright end-to-end tests (desktop, key flows also on a phone viewport) |
| Web app | main bundle **142 KB gzipped**; charts and markdown load on demand |
| Lighthouse (landing, mobile) | ⟨run against the deployment⟩ |
| Security | CSP with hashed inline script, HSTS, body limits, upload content sniffing, prompt-injection rule for uploaded documents, per-IP and per-user quotas |
| Operations | one Docker image, health/readiness probes, admin dashboard, webhook alerts, tested backup/restore, nightly answer-quality gate, tagged releases to GHCR |

## What the user gets

- **Ask** in plain English. Follow-ups ("and Microsoft?") are resolved against the thread.
- **Check**: every sentence has a citation chip that opens the exact passage, highlighted in its
  filing, with a link to the SEC original. A badge lists every figure and where it was verified.
- **Explore**: company pages and side-by-side comparisons built from XBRL data, with no model
  call involved.
- **Bring documents**: upload PDFs or text and ask across them and the filings.
- **Keep and share**: threads, read-only share links, Markdown export, accounts, and API keys for
  scripts.

## What's next

- Quarterly reports (10-Q) and earnings-call transcripts.
- Alerts when a tracked company files a new report.
- Team workspaces with shared document libraries.
- An evaluation harness that clients can point at their own document sets, the same approach
  applied to contracts, policies or internal reports.

---

*Stack: Python 3.12, FastAPI, LangGraph, Anthropic API (Claude Haiku 5.5), Postgres + pgvector,
sentence-transformers, React 19, TypeScript, Tailwind CSS, TanStack Query, Recharts, Docker,
GitHub Actions.*
