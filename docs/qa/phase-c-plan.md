# Phase C test plan: code quality (automated suites)

Owner: QA, Phase C. Source: `docs/QA_PLAN.md` §2 Phase C.
Exit gate (from QA_PLAN): all suites green, coverage targets met, no verifier miss in C3.

## Scope

| Area | Code under test |
|---|---|
| Existing suites | backend ruff + mypy, pytest (unit + DB), frontend tsc, oxlint, prettier, vitest, Playwright |
| Coverage | all of `backend/app`, with targets on `app/pipeline/verify.py`, `app/retrieval/calculator.py`, `app/edgar/` (parser, chunker, facts) |
| Verifier | `app/pipeline/verify.py`: `extract_figures`, `verify_answer`, `verify_computations` |
| Calculator | `app/retrieval/calculator.py`: `compute`, `run_compute_tool` |
| Parser | `app/edgar/parser.py`: `table_rows`, `parse_filing` (tables, units) |

## Environment

- Backend: Python 3.12 via `uv`; DB tests use `finrag_test` on localhost:5433 (Phase C only).
- E2E: a throwaway database `finrag_qa_e2e` on localhost:5433 (pgvector), fixtures from
  `scripts/e2e_fixtures.py`, production build served by uvicorn on **port 8030** with
  `ANTHROPIC_API_KEY` empty. Ports 3000/8000/8020 are not touched. The DB is dropped afterwards.
- No Anthropic API calls; no writes to the dev database `finrag`.

## Test cases

### C1: existing suites

| ID | Test | Method | Pass |
|---|---|---|---|
| C1-01 | Backend lint + types | `make lint` (ruff check, ruff format --check, mypy, oxlint, prettier) | exit 0 |
| C1-02 | Backend unit + DB tests | `cd backend && uv run pytest -q` | all pass, 0 errors; DB tests not skipped |
| C1-03 | Frontend type check | `cd frontend && npx tsc -b` | exit 0 |
| C1-04 | Frontend lint | `npm run lint` | exit 0 |
| C1-05 | Frontend unit/component | `npx vitest run` | all pass |
| C1-06 | Production build | `npm run build` | exit 0 |
| C1-07 | Playwright e2e | fixtures DB + server on :8030, `E2E_BASE_URL=http://localhost:8030 npx playwright test` | all pass |
| C1-08 | Test counts vs QA_PLAN (255 / 20 / 11) | compare counts | recorded; differences explained |

### C2: coverage

| ID | Test | Method | Pass |
|---|---|---|---|
| C2-01 | Add `pytest-cov` | `uv add --dev pytest-cov` | installs |
| C2-02 | Per-module coverage | `uv run pytest --cov=app --cov-report=term-missing` (after C3–C5 tests are added; also measured before) | report produced |
| C2-03 | verify.py | from C2-02 | ≥ 90 % |
| C2-04 | calculator.py | from C2-02 | ≥ 90 % |
| C2-05 | edgar parsing (parser.py, chunker.py, facts.py) | from C2-02 | ≥ 90 % each |
| C2-06 | Overall | from C2-02 | ≥ 80 % |
| C2-07 | Uncovered lines that matter | review term-missing output | listed in the report |

### C3: verifier stress tests (`tests/unit/test_verify_adversarial.py`)

Source fixtures: an Apple income statement table "in millions" (FY2024/2023/2022), a Microsoft
table, a Netflix table "in thousands", prose passages. Each wrong-figure answer also contains
a correct figure, which must still be `verified`.

| ID | Failure type | Example wrong figure | Pass |
|---|---|---|---|
| C3-01 | Off by 1 % | "$387.1 billion" for 391,035 M | wrong flagged, correct passes |
| C3-02 | Off by 0.1 % on a precise source | "$391,426 million", "$391.4 billion" | flagged |
| C3-03 | ×1,000 scale | "$391.0 million", "$391,035 billion" | flagged |
| C3-04 | ×1,000,000 scale | "$391.0 thousand", "$391.0 trillion" | flagged |
| C3-05 | Different fiscal year's value | FY2023 383,285 given as FY2024 | flagged |
| C3-06 | Other company's value in a comparison | Microsoft's revenue attributed to Apple | flagged |
| C3-07 | Wrong sign | loss reported as income; "-5.3%" vs source +5.3 | flagged |
| C3-08 | % vs percentage points | 2.1 pp written as "4.8 percentage points" (relative change) | flagged |
| C3-09 | Over-rounding | "$400 billion" for 391,035 M | flagged |
| C3-10 | Coincidental match in unrelated context | "12% operating margin" matched to "Note 12" | flagged |
| C3-11 | Units mixup, Netflix thousands | "$39.0 trillion" / "$39,000,966 million" | flagged |
| C3-12 | Number split across text | "$391.0B" vs "391,035"; "$391 .0 billion" | legit forms pass, split forms not mis-verified |
| C3-13 | Unextracted negative figure | "-12.4%" invented | counted and flagged, not silently dropped |
| C3-14 | Legitimate formats | "$391.0 billion", "391,035 million", "≈$391B", "$391.0B", "21.5%", "$391 billion", "(2,722)" | verified |
| C3-15 | Computations | invented compute operand; result not reused as a different unit | flagged |

Method: call `verify_answer` / `verify_computations` directly (pure functions, offline). A miss
(wrong figure reported as verified/computed) is kept as an `xfail(strict=True, reason="QA-C-NN")`
test and raised as a defect, S1 if it lets a wrong number pass as verified.

### C4: calculator property tests (`tests/unit/test_calculator_properties.py`, hypothesis)

| ID | Test | Pass |
|---|---|---|
| C4-01 | percent_change vs exact `Fraction` reference, random finite inputs incl. negative and tiny bases | within half a unit of the 2nd decimal |
| C4-02 | margin vs reference | same |
| C4-03 | percentage vs reference | same |
| C4-04 | ratio vs reference (4 dp) | same |
| C4-05 | difference / sum / average vs reference | same |
| C4-06 | zero base / denominator | `ValueError`, never a number |
| C4-07 | negative base for percent_change | documented: sign follows direction of change (uses |old|) |
| C4-08 | huge values / tiny bases overflowing float | error or finite result; never `inf`/`nan` returned as an answer |
| C4-09 | CAGR | supported with a reference check, or a documented gap |
| C4-10 | `run_compute_tool` never raises on malformed input | returns `is_error=True` |

### C5: parser regression (`tests/unit/test_edgar_parsing.py` additions)

| ID | Test | Pass |
|---|---|---|
| C5-01 | Netflix-style table "(in thousands)" | `unit == "in thousands"`, values intact |
| C5-02 | Parenthesised negatives split over cells `(2,722` + `)` and `$(` prefix | `(2,722)` cell |
| C5-03 | Em-dash / en-dash zero cells | kept as `—`, column alignment kept |
| C5-04 | Unit hint variants: "(Dollars in millions)", "(in billions)" | unit detected |
| C5-05 | Percent cells with `%)` | merged |

## Out of scope

- Data correctness against SEC (Phases A, B), answer quality with the live model (Phase D),
  manual UI testing (Phase E), load/security (Phase F).
- Integration tests (`-m integration`), live API tests (`-m live`).
- Fixing app code: defects are reported with repro and proposed fix only.
