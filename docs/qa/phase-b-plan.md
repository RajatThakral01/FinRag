# Phase B test plan: is the stored data right? (ingestion audit)

Owner: QA, Phase B. Reference: `docs/QA_PLAN.md` §2 Phase B. Results: `docs/qa/phase-b-report.md`.

## 1. Scope

**System under test:** the dev Postgres database (`DATABASE_URL`, localhost:5433, db `finrag`),
read-only (every session runs `SET default_transaction_read_only = on`; SELECT only).

| Table | Rows (expected) | What we check |
|---|---|---|
| `companies` | 9 (AAPL ADBE AMZN GOOGL META MSFT NFLX NVDA TSLA) | fiscal calendar |
| `financial_facts` | 2,237 | B1 values, B2 fiscal-year labels |
| `documents` (kind 10-K) | 27 | B2 labels, B3/B4 source |
| `chunks` | 11,232 | B3 items + sentences, B4 income statements |

**Independent references (never FinRAG's own code):**

- SEC XBRL Company Facts API, fetched directly by `backend/evals/data_audit.py` with its own
  HTTP client (`urllib`), its own fact-selection logic and its own fiscal-calendar rules.
- The original 10-K primary HTML from EDGAR Archives (the `source_url` of each document), parsed
  with the Python standard-library `html.parser` (not FinRAG's lxml parser).
- Raw downloads cached under `backend/evals/results/sec_cache/` (git-ignored by its own
  `.gitignore`). SEC requests throttled to ≤ 4 requests/second; `SEC_USER_AGENT` read from the
  repo-root `.env` and never printed or written.

**What the audit treats as "FinRAG's choice" and documents rather than re-derives:** the metric →
us-gaap tag alias list (`backend/app/edgar/facts.py:30-68`). The reference side uses the same
alias list *as a specification* (it is a product decision which tag means "revenue"), but its
own selection code. Every case where a different alias or a later restatement would give a
different value is reported as "explained", with the alternative value.

## 2. Test cases

### B1 — Facts reconciliation (SEC XBRL API)

Reference value for (company, metric, FY): among us-gaap entries for the metric's tags in the
metric's unit, keep `form` 10-K/10-K/A, duration 350–380 days (flows) or no start (instants),
period end equal to the fiscal year's end as determined by B2's independent calendar. The
**reference** is the value of the highest-priority tag that has one, *as originally reported*
(earliest-filed 10-K for that period).

| ID | Test | Method | Pass |
|---|---|---|---|
| B1-01 | Every stored fact (16 tagged metrics, all FYs) equals the SEC value | stored value vs reference, tolerance 1e-9 relative (EPS exact to the cent) | classified `exact` |
| B1-02 | Differences are explained | if not exact: does the stored value equal (a) a later restated value of the same tag/period, or (b) another alias's value for the period? → `explained: restatement` / `explained: alias` ; otherwise `mismatch` | every non-exact fact explained |
| B1-03 | Provenance | stored `concept`, `accession`, `form`, `unit` exist in the SEC data for that value | 100 % |
| B1-04 | Derived free cash flow | stored FCF = reference OCF − reference capex for the FY | 100 % exact |
| B1-05 | Completeness | every (metric, FY) the SEC reference can produce, for FYs inside the company's stored FY range, exists in the DB | no missing facts (missing → defect, severity by metric) |
| B1-06 | Units/scale | stored `unit` is USD, USD/shares or shares as appropriate; no value differs from SEC by a factor of 10³/10⁶ | 0 scale errors |
| B1-07 | Gate | share of facts `exact` | ≥ 99.5 % and 0 unexplained mismatches |

### B2 — Fiscal-year mapping

Independent fiscal calendar (hard-coded from the companies' 10-K cover pages, cross-checked
against the SEC submissions `fiscalYearEnd`):

| Ticker | Fiscal year ends | FY label rule |
|---|---|---|
| AAPL | last Saturday of September | FY = calendar year of end date |
| ADBE | Friday closest to 30 November | FY = calendar year of end date (FY2023 ended 1 Dec 2023) |
| MSFT | 30 June | FY = calendar year of end date |
| NVDA | last Sunday of January | FY = calendar year of end date (FY2025 ended 26 Jan 2025) |
| AMZN GOOGL META NFLX TSLA | 31 December | FY = calendar year |

| ID | Test | Method | Pass |
|---|---|---|---|
| B2-01 | FY label matches period end | for all 2,237 facts: `fiscal_year` == rule(period_end) | 100 % |
| B2-02 | Period end on the company's calendar | period_end within the expected FYE window (exact date rule for 52/53-week filers ±0 days; Dec 31 / Jun 30 exact) | 100 % |
| B2-03 | Duration is one fiscal year | flows: 350–380 days, start = previous FY end + 1 day where the previous FY is stored; instants: no start | 100 % |
| B2-04 | Company FYE metadata | `companies.fiscal_year_end` equals SEC submissions `fiscalYearEnd` | 9/9 |
| B2-05 | Documents and chunks | each 10-K document's `fiscal_year` == rule(`period_end`), the period end matches the accession's SEC `reportDate`, and every chunk's `fiscal_year`/`ticker` equals its document's | 27/27, all chunks |

### B3 — Text completeness (all 27 filings, which covers ≥ 10 and every company)

| ID | Test | Method | Pass |
|---|---|---|---|
| B3-01 | Items present | `SELECT DISTINCT item` per document; Items 1, 1A, 7, 7A, 8 each have ≥ 1 chunk | 27/27 filings × 5 items |
| B3-02 | Item content plausible | chunk count and characters per item; Item 8 has table chunks; flag items with < 200 chars | informational, anomalies investigated |
| B3-03 | 5 sampled sentences per filing found | from the original HTML (stdlib parser, hidden XBRL header and `display:none` dropped), split into sentences; sample 5 per filing deterministically (seed = accession) from five evenly spaced document regions, sentence 80–400 chars, ≥ 12 words, unique in the document, not a table cell; normalise (NFKC, NBSP/zero-width removed, curly quotes → straight, whitespace collapsed) and search the concatenated stored chunk text of that document | 135/135 found |
| B3-04 | Full-document sentence recall | same as B3-03 for *every* qualifying sentence in the filing | informational; per-filing recall reported, misses sampled and root-caused |

### B4 — Income statement tables (9 filings: latest 10-K of each company; plan minimum 5)

| ID | Test | Method | Pass |
|---|---|---|---|
| B4-01 | Locate the statement | original HTML: first table after the statement heading ("Consolidated Statements of Operations/Income", "Income Statements") that has a "Net income" row and a "Diluted" row | found for each filing |
| B4-02 | Rows survive | each original row with a label and ≥ 1 number: (normalised label, ordered numbers) present in the document's stored table chunks | 100 % rows |
| B4-03 | Column headers | the fiscal-year column headers of the original table appear in the stored table header row, same order | 100 % |
| B4-04 | Units | the scale in the original ("In millions/thousands …") equals the unit in the stored chunk's context header | 100 % |
| B4-05 | Item and alignment | stored table chunk is labelled Item 8; numbers sit in the same column positions (no row shifted left/right) | 100 % |
| B4-06 | Split-table headers (added during execution) | all 27 filings: every continuation piece of a table split across chunks repeats the year column header row of its first piece | 100 % |

### B5 — Integration suite

| ID | Test | Method | Pass |
|---|---|---|---|
| B5-01 | `cd backend && uv run pytest -m integration -q` | tests read the dev DB (SELECT only, verified by reading `tests/integration/*.py` and `app/retrieval/hybrid.py`) and EDGAR via the app's cached client | all pass; any test that needs a writable DB is skipped and noted |

## 3. Classification and severity

- B1 classes: `exact`, `explained:restatement`, `explained:alias`, `mismatch`, `missing`.
- Defect severity follows QA_PLAN §3: wrong value or wrong FY on a stored fact that answers can
  cite as verified → S1; a lost table row, missing Item, or missing metric/year → S2; metadata or
  plausibility issues that don't change an answer → S3; cosmetic → S4.

## 4. Out of scope

- Writing to any database, re-ingesting, or fixing app code (defects are reported only).
- Uploaded (non-10-K) documents, 10-Q data, embeddings and retrieval ranking quality (Phase C/D).
- Answer correctness, the verifier, the golden set (Phases A, C, D); UI (Phase E).
- Non-us-gaap taxonomies (all 9 companies file us-gaap) and the `dei` namespace beyond calendar checks.
- A human reading of the PDFs: B3/B4 compare against the SEC HTML programmatically.

## 5. Re-running

```
cd backend
uv run python evals/data_audit.py            # B1 + B2 + B3 + B4 → evals/results/data_audit.json
uv run python evals/data_audit.py --only b1,b2
uv run pytest -m integration -q              # B5
```
