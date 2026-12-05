# Phase 1 — A Claude-Native Answer Engine (detailed plan)

**Goal:** fewer LLM calls, provably grounded answers (sentence-level citations + deterministic figure verification), measurable quality.

## 1.0 Findings that shape this phase
- **Fiscal-year mislabeling in the corpus.** Every chunk is tagged `year=2024`, but `amazon_2024.md` is the **FY2023** 10-K, `alphabet_2024.md` is the **FY2025** 10-K, and NVIDIA's FY2024 ended Jan 2024. Phase 1 adds an explicit filing registry (company → fiscal year covered) used by the planner, citations and out-of-scope detection. Phase 2 removes the problem at the source (EDGAR metadata).
- The old pipeline makes **5–9 LLM calls** per answer (2 router, grade, up to 3 rewrites, generate/calc extract, up to 3 hallucination checks). Target: **2 calls** typical (plan + answer), 3 with a tool round, 4 with a repair.
- The old "hallucination check" asks a small model to judge a big one; it can't show *which* figure failed. Replace with code.

## 1.1 New pipeline

```
resolve (pre-graph) → plan ─┬─ direct ──────────► direct_answer ─► END
                            ├─ out_of_scope ────► refuse ────────► END
                            └─ retrieve/calculate
                                   │
                                retrieve (cache → hybrid multi-query → RRF → rerank)
                                   │
                                answer (documents w/ citations + compute tool loop)
                                   │
                                verify (deterministic) ─ repair needed? ─► answer (1×)
                                   │
                                finalize ─► END
```

| Node | LLM? | What it does |
|---|---|---|
| `plan` | 1 call, **structured output** (Pydantic) | route, tickers, fiscal years, metric category, 1–3 search queries, out-of-scope reason |
| `retrieve` | no | semantic cache → per company: vector + BM25 for every planned query → RRF → noise filter → **cross-encoder rerank** → top-k; retrieval confidence from rerank score |
| `answer` | 1 call (+1 per tool round) | chunks as `document` blocks with **citations enabled**; strict `compute` tool for all arithmetic; returns text with `[n]` markers, citation list, computations |
| `verify` | no | extracts every figure from the answer; matches against cited spans → retrieved chunks → compute results, with unit/scale/rounding normalisation |
| `repair` | (re-runs `answer`) | at most once, with the list of unverified figures as feedback |
| `finalize` | no | assemble response; withhold answer only if nothing verifies; otherwise flag unverified figures |
| `direct_answer` | 1 call | concept questions (no retrieval) |
| `refuse` | no | honest "not in available filings" with the coverage list |

**Removed:** `grade`, `rewrite` loop, `hallucination_check` LLM node, `calculator` extraction prompt, regex output parsers, LangChain `ChatPromptTemplate` (prompts become plain strings).

## 1.2 Modules
- `app/core/llm.py` — client; `create_message()` (logs + usage tracking), `parse()` (structured output), per-request `UsageTracker` (contextvar) with token + USD cost.
- `app/retrieval/companies.py` — registry: ticker, name, aliases, filing fiscal year, period end, figures-in-filing years.
- `app/retrieval/reranker.py` — lazy `CrossEncoder` (default `cross-encoder/ms-marco-MiniLM-L-6-v2`, configurable).
- `app/retrieval/hybrid.py` — `search(queries, company, k)` → `list[Chunk]`.
- `app/pipeline/{state,schemas,prompts,nodes,verify,graph}.py`.
- `app/retrieval/calculator.py` — operations with explicit semantics (`ratio`=numerator/denominator, new `percentage`=part/whole×100).

## 1.3 API contract (backwards compatible + new fields)
`POST /sessions/{id}/query` keeps `final_answer, chunk_sources, cache_hit, error_message, resolved_question…` and adds:
`citations[]` (index, chunk_id, cited_text, company, section, fiscal_year), `verification` (status, figures[], verified/total), `computations[]`, `confidence`, `usage` (llm_calls, tokens, cost_usd, latency_ms). Turn details persist in a new `details_json` column so reloaded threads keep citations.

## 1.4 Evaluation
- `backend/evals/golden.jsonl` — every expected value read from the filings in `data/extracted_text` (not from memory): single metrics for all 9 companies, growth/margin/ratio calculations, cross-company comparisons, narrative questions (keyword rubric), follow-up conversations, refusals (company not covered, years not covered, forecasts), concept questions.
- `evals/run_eval.py` — runs the full pipeline (needs the API key); scores numeric accuracy (unit-normalised, tolerance-based), keyword coverage, refusal correctness, verification rate, citation presence, latency, cost; writes `evals/results/<timestamp>.json` + a Markdown scorecard.
- `evals/retrieval_eval.py` — **runs offline (no API key)**: recall@k of the chunk that contains the expected figure. Used to tune RRF + reranker now, and as a CI gate later.

## 1.5 Tests
Unit (no network): figure extraction/normalisation/matching, calculator, plan validation, answer node with a fake Anthropic client (citations + tool_use round trip), full graph with fakes, API contract. Integration: hybrid search + reranker against `data/`.

## Done when
- Unit + integration green, lint/type clean.
- Retrieval eval shows the new retrieval ≥ old on recall@k.
- Full eval ready to run with one command once the key is set (results recorded in the final handoff).

---
**Status: ✅ complete.**

What shipped
- Pipeline: `resolve → plan → retrieve → answer ⇄ verify → finalize` (+ `direct`, `refuse`). Typical answer = **2 Haiku 5.5 calls** (plan + answer), down from 5–9. Planner/resolver use structured outputs (`messages.parse`); the answer node sends chunks as `document` blocks with citations enabled and runs a strict `compute` tool loop.
- Grounding: sentence-level citations (`[n]` markers + exact quoted spans); deterministic figure verification (unit/scale/rounding aware) with one repair round; answers with no traceable figure are withheld, partial ones carry a warning naming the untraced figures.
- Correct fiscal periods via the filing registry (`app/retrieval/companies.py`); deterministic out-of-range refusal (e.g. "Apple FY2015").
- Retrieval: multi-query hybrid (vector + BM25) → RRF → cross-encoder rerank, per-company in parallel.
- Per-request usage accounting (calls, tokens, cost, latency by node) returned in every response and stored with the turn.

Measured (offline, no API calls — `make eval-retrieval`, 50 golden cases with known evidence)

| Config | recall@5 | recall@8 |
|---|---|---|
| Old pipeline (vector+BM25 RRF, k=20) | 45/50 (90%) | 46/50 (92%) |
| RRF, wider candidate pool | 49/50 | 50/50 |
| **RRF + cross-encoder rerank (shipped)** | **49/50 (98%)** | **50/50 (100%)** |

Tests: 123 unit (incl. 16 full-graph tests with a scripted fake Anthropic client covering routing, citations, the compute round trip, repair, withholding, cache, follow-up resolution, missing key) + 32 integration against the real indexes. ruff + mypy clean.

Needs the API key (deferred to the final handoff): `make eval` runs all 63 golden cases end to end and writes `backend/evals/results/scorecard.md` (accuracy by type, verification + citation rate, false refusals, p50/p95 latency, cost/query).
