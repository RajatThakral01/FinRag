# Phase C report: code quality (automated suites)

Date: 2026-12-05. Plan: `docs/qa/phase-c-plan.md`. All results below were run and observed in
this session. No app code was changed; no Anthropic API calls were made; the dev database
`finrag` was not touched.

## Gate verdict: **FAIL**

QA_PLAN exit gate: *all suites green, coverage targets met, no verifier miss in C3.*

| Gate item | Result |
|---|---|
| All suites green | **Pass**: lint, 369 backend tests (plus 32 strict xfails, which are the known defects below), 20 vitest, 11 Playwright |
| Coverage targets | **Pass**: verify.py 98 %, calculator.py 100 %, parser 93 % / chunker 100 % / facts 94 %, overall 88 % |
| No verifier miss in C3 | **Fail**: 8 distinct S1 verifier misses (QA-C-01 to QA-C-08), 22 adversarial cases where a wrong figure is reported `verified` or `computed`, or is never checked at all |

The verifier does catch the precision class well: off by 1 %, off by 0.1 % on a precise source,
and over-rounding ("$400 billion", "$390 billion") are all flagged, and every correct figure
in the same answers still passes. It fails on scale, context, sign and unit, because of how it
is built: it checks whether a number of about the right size appears **anywhere** in any
retrieved passage, at **any** of four scales, and ignores sign. Launch rule: zero open S1, so
Phase C blocks launch until QA-C-01 to QA-C-08 are fixed and re-tested.

## Suite results (C1)

| ID | Suite | Command | Result |
|---|---|---|---|
| C1-01 | Lint + types | `make lint` (ruff check, ruff format --check, mypy app, oxlint, prettier) | exit 0, before and after the new tests |
| C1-02 | Backend unit + DB (baseline) | `cd backend && uv run pytest -q` | **255 passed**, 13 deselected (integration/live), 0 skipped |
| C1-02b | Backend after Phase C tests | same | **369 passed, 32 xfailed** (strict), 13 deselected |
| C1-03 | Frontend types | `npx tsc -b` | exit 0 |
| C1-04 | Frontend lint | `npm run lint` | exit 0 |
| C1-05 | Frontend unit | `npx vitest run` | **20 passed** (2 files) |
| C1-06 | Production build | `npm run build` | built |
| C1-07 | Playwright | DB `finrag_qa_e2e` (alembic head, fixtures: 2 companies, 6 docs, 36 chunks, 586 facts), server on :8030 with no API key, `E2E_BASE_URL=http://localhost:8030 npx playwright test` | **11 passed** (desktop + phone). Server stopped, DB dropped afterwards |
| C1-08 | Counts vs QA_PLAN (255 / 20 / 11) | | match exactly (baseline) |

## Coverage (C2)

`uv add --dev pytest-cov`, then `uv run pytest --cov=app --cov-report=term-missing` with all
Phase C tests included.

| Module | Stmts | Miss | Cover | Target | Baseline (before Phase C tests) |
|---|---|---|---|---|---|
| app/pipeline/verify.py | 120 | 3 | **98 %** | ≥ 90 % | 95 % |
| app/retrieval/calculator.py | 61 | 0 | **100 %** | ≥ 90 % | 92 % |
| app/edgar/parser.py | 243 | 18 | **93 %** | ≥ 90 % | 93 % |
| app/edgar/chunker.py | 100 | 0 | **100 %** | ≥ 90 % | 88 % |
| app/edgar/facts.py | 104 | 6 | **94 %** | ≥ 90 % | 94 % |
| app/edgar/lookup.py | 52 | 6 | 88 % | (not parsing) | 88 % |
| app/edgar/client.py | 80 | 30 | 62 % | (network I/O) | 62 % |
| app/edgar/filings.py | 53 | 24 | 55 % | (network I/O) | 55 % |
| **TOTAL (app/)** | 4094 | 500 | **88 %** | ≥ 80 % | 87 % |

Other low modules (out of the targets, listed for visibility): `ingestion/__main__.py` 0 %,
`ingestion/pipeline.py` 31 %, `worker.py` 56 %, `retrieval/embeddings.py` 57 %,
`retrieval/reranker.py` 60 %, `pipeline/graph.py` 60 %, `retrieval/hybrid.py` 65 %. These need
the embedding model or the database plus a real corpus, so they are covered by
`make test-integration` (Phase B5), not by unit tests.

Uncovered lines that matter:

- `edgar/parser.py:344-348`: the F-pages rule that relabels financial statements after
  Item 15/16 as Item 8 (NVIDIA, Netflix). No unit test; a regression would file the income
  statement under the wrong Item.
- `edgar/parser.py:273-283, 290`: TOC headings written as text (not in a table) and the
  out-of-order Item guard.
- `edgar/facts.py:151-157`: in `_best_by_year`, the instant/duration mismatch, quarterly
  durations inside a 10-K FY entry, and periods with no fiscal-year mapping. These are the R2
  (wrong period) guards; only the `fp="Q4"` path is tested.
- `edgar/facts.py:120`: non-annual durations skipped when building the period-end → FY map.
- `pipeline/verify.py:69, 87, 157`: "10x"-style glued figures, a single-letter scale after a
  space ("391 M"), and the ratio → percent path ("1.05" as "105%").

## Defects

S1 = a wrong number shown as verified (QA_PLAN §3). Line numbers refer to the current
working tree. Every defect has a strict xfail test, so a fix turns that test into XPASS,
which fails the suite until the marker is removed.

| ID | Sev | Summary | Test(s) |
|---|---|---|---|
| QA-C-01 | **S1** | Scale errors (×1,000 and ×1,000,000) are verified | `test_wrong_figure_is_flagged[scale_*, nflx_*]` (9 cases) |
| QA-C-02 | **S1** | Scale errors in figures from compute results are marked "computed" | `[scale_computed]` |
| QA-C-03 | **S1** | Wrong year, other company and coincidental amounts are verified (match ignores context) | `[wrong_year_table, wrong_year_xbrl, swapped_company, coincidental_amount]` |
| QA-C-04 | **S1** | Any bare number in a source verifies a percent ("Note 12" → "12%") | `[coincidental_note_number, coincidental_date_digits, coincidental_eps_as_percent]` |
| QA-C-05 | **S1** | "N percentage points" is never extracted, so it is never checked | `[pp_spelled_out_dropped]` |
| QA-C-06 | **S1** | "-12.4%" (ASCII minus) is never extracted, so it is never checked | `[ascii_minus_dropped]` |
| QA-C-07 | **S1** | Sign is ignored: "operating loss of $123.2B" and "fell 2.02%" verify against a gain | `[wrong_sign_loss, wrong_sign_decline]` |
| QA-C-08 | **S1** | pp and % are interchangeable: a 4.76 % relative change verifies "4.8 pp" | `[relative_change_as_pp]` |
| QA-C-09 | S2 | A correct pp change computed with `difference` ("2.1 pp") is always flagged | `test_legitimate_format_passes[pp_from_difference]` |
| QA-C-10 | S3 | "$0.4 trillion" verifies for 391,035 M while "$400 billion" is flagged | `[over_rounded_0.4T]` |
| QA-C-11 | S4 | Calculator returns `inf` on overflow instead of raising | `test_overflow_raises_instead_of_returning_inf` (6 cases) |
| QA-C-12 | S3 | No CAGR operation; multi-year growth must be done by the model | `test_cagr_is_not_supported` (documents the gap) |
| QA-C-13 | S4 | `run_compute_tool` raises KeyError when a value has no `label` | `test_run_compute_tool_reports_missing_label_as_error` |
| QA-C-14 | S3 | Table unit hint without parentheses ("In thousands") is not detected | `test_unit_hint_without_parentheses` |
| QA-C-15 | S4 | "(Dollars in millions)" becomes the table title instead of the caption above it | none (seen in a probe) |

### QA-C-01 (S1): any table figure matches at 1×, 1,000×, 1,000,000× and 10⁹×

- **Where:** `backend/app/pipeline/verify.py:30` (`IMPLIED_SCALES = (1.0, 1e3, 1e6, 1e9)`) and
  `:120` (`amounts.extend(... [raw * s for s in IMPLIED_SCALES])`).
- **Repro:** source `| Total net sales | $391,035 |` from a chunk headed "in millions".
  `verify_answer("Net sales were $391.0 million.", [chunk], [])` → `verified`. The same holds
  for "$391,035 billion", "$391.0 thousand", "$391.0 trillion" and "$391,035". Netflix
  (in thousands): "$39.0 trillion", "$39,000,966 million" and "$39,000,966" all verify against
  `$39,000,966`. EPS "$6.08" in the XBRL facts passage verifies "$6.08 billion".
- **Impact:** R3 (scale/unit error) can never be caught; a wrong answer by a factor of 1,000
  gets the "verified" badge.
- **Proposed fix:** use the unit the passage declares. Chunk headers already end with
  "· in millions" / "· in thousands" (`chunker._context`, parser `Block.unit`), and the XBRL
  passage writes scale words explicitly. Parse that once per chunk and use
  `{raw, raw × declared_unit}` as candidates. With no declared unit, accept `raw` only (or
  `{raw, raw×1e6}` behind a flag). Never scale decimals that carry a `$` and are under 1,000
  (per-share figures).

### QA-C-02 (S1): compute values match at any implied scale

- **Where:** `verify.py:152` (inputs × IMPLIED_SCALES) and `:159` (amount results × IMPLIED_SCALES).
- **Repro:** `difference(391,035, 383,285) = 7,750`; the answer "Net sales rose $7.75 million"
  → `computed`.
- **Proposed fix:** take the scale from the operands' own source chunk (after the QA-C-01 fix,
  `verify_computations` knows which chunk each input came from) and allow only that scale.

### QA-C-03 (S1): matching ignores company, fiscal year and line item

- **Where:** `verify.py:165-169` (first chunk containing any matching number wins) and
  `_source_numbers` (the numbers lose their row and column).
- **Repro:** with Apple's income statement (2024 | 2023 | 2022):
  "Apple's FY2024 net sales were $383.3 billion" (the FY2023 value) → `verified`. With Apple
  and Microsoft chunks: "Microsoft's FY2024 revenue was $391.0 billion" → `verified` (Apple's
  value). "Apple held $29.9 billion in cash" → `verified` against FY2023 R&D 29,915. The same
  happens with the XBRL facts passage (FY2023 net income given as FY2024).
- **Impact:** R2 (wrong period) and the swapped-company risk are invisible to the verifier.
  This is the main remaining way a wrong number gets the badge.
- **Proposed fix (design change):** index table numbers with their row label and column header
  (fiscal year) and the chunk's company/ticker, which are already in the chunk header and the
  chunk dict. Then match a figure only to candidates whose company and year appear in the
  same sentence of the answer (or the question's resolved company/year), and prefer the row
  whose label shares a metric keyword with the sentence. A smaller first step: when an answer
  sentence names a fiscal year, require the candidate to come from that year's column.

### QA-C-04 (S1): any bare source number counts as a percent

- **Where:** `verify.py:113` (`percents.append(raw)`, run for every unscaled number, before
  the year and small-integer filters).
- **Repro:** source "See Note 12 for details." → answer "Operating margin was 12%" → `verified`.
  The XBRL facts header "FY2024 (ended 2024-09-28)" verifies "28%" (and "9%") for every
  company. "$6.08" (EPS) verifies "6.08%".
- **Proposed fix:** accept a bare cell as a percent only when its row label or column header
  contains "%", "percent", "margin" or "rate", or the table's unit is percent. Never accept
  numbers that come from dates, "Note N", "Item N", or `$` amounts.

### QA-C-05 (S1): "percentage points" never extracted

- **Where:** `verify.py:39`. The pattern is compiled with `re.VERBOSE`, which drops the literal
  spaces, so `percent(?:age points?)?` becomes `percent(?:agepoints?)?`. "4.8 percentage
  points" therefore has no unit. It is then skipped as a "ratio" at `:89-90`.
- **Repro:** "Gross margin rose 9.9 percentage points to 46.2%." → status `verified` with one
  figure (46.2%). The invented 9.9 is not counted.
- **Proposed fix:** `percent(?:age\ points?)?` (escape the space) or `percent(?:age\s+points?)?`.
  Add a test asserting `extract_figures("rose 2.1 percentage points")` returns one percent
  figure.

### QA-C-06 (S1): numbers after an ASCII hyphen-minus are dropped

- **Where:** `verify.py:35`. The negative lookbehind `(?<![\w\[\-.,/])` contains `\-`, meant
  for "10-K", so "-12.4%" and "-$2.7 billion" (the latter becomes "2.7 billion", sign lost)
  are skipped or mis-read.
- **Repro:** "Net sales changed by -12.4% to $391.0 billion." → `verified`, 1 figure; the
  -12.4% is not checked. (A Unicode "−12.4%" is extracted and flagged correctly.)
- **Proposed fix:** allow a `-` that is preceded by whitespace, "(", or start of text:
  `(?<![\w\[.,/])(?<!\w-)` with an optional `(?P<sign>[-−])?` group, and keep the sign
  (see QA-C-07).

### QA-C-07 (S1): sign ignored

- **Where:** `verify.py:126` (`abs(abs(c) - fig.value)`); `Figure.value` is documented as
  an absolute value.
- **Repro:** "Apple had an operating loss of $123.2 billion" → `verified` (operating income
  +123,216). With `percent_change = +2.02`: "Net sales fell 2.02%" → `computed`.
- **Proposed fix:** record a sign for each figure (minus sign, parentheses, or words such as
  "loss", "decline", "fell", "decreased" within the clause) and for each source number
  (parentheses or minus) and for each compute result. A mismatch counts as unverified. Words
  are fuzzy, so start with explicit signs and compute results, which are exact.

### QA-C-08 (S1): pp and % are treated as the same unit

- **Where:** `verify.py:77-81` (pp, %, percent and bps all become kind "percent") and
  `:153-155`.
- **Repro:** compute `percent_change(44.1, 46.2) = 4.76`; the answer "Gross margin rose 4.8 pp"
  → `computed`. The real change is 2.1 pp.
- **Proposed fix:** add `kind = "pp"`. pp figures match only `difference` results whose inputs
  are percents, or a pp/"percentage points" phrase in a source. `percent_change` results match
  only `%`/percent.

### QA-C-09 (S2): a correct pp figure from `difference` can never pass

- **Where:** `verify.py:158-159`. `difference` results are added to amounts only.
- **Repro:** compute `difference(46.2, 44.1) = 2.1`; the answer "Gross margin rose 2.1 pp" →
  `unverified` (the correct answer is flagged).
- **Proposed fix:** with QA-C-08, add `difference` results to the pp candidates when both
  inputs are percents.

### QA-C-10 (S3): tolerance from written precision lets "$0.4 trillion" pass

- **Where:** `verify.py:92` (tolerance = half a unit of the last written digit × scale).
- **Repro:** "$0.4 trillion" for 391,035 M → `verified` (tolerance ±$50 B); "$400 billion" →
  `unverified`.
- **Proposed fix:** cap the tolerance at a relative bound, e.g. `min(precision_tol, 1.5 % of value)`,
  so coarse roundings beyond ~1–2 % are flagged however they are written. Note that the
  existing test `test_coarse_rounding_matches_nearby_source` ("about $100 billion" for 99,803)
  is within 0.2 % and would still pass.

### QA-C-11 (S4): calculator returns inf on overflow

- **Where:** `backend/app/retrieval/calculator.py:44-63` (no finiteness check on the result).
- **Repro:** `compute("percent_change", [1e-320, 1])` → `inf`; `compute("average", [1e308, 1e308])`
  → `inf` (the true value 1e308 is finite); also ratio, percentage, difference and sum.
  Unreachable with real filing values, which is why it is S4.
- **Proposed fix:** after computing, `if not math.isfinite(r): raise ValueError("result out of range")`.
  For `average`, use `statistics.fmean` or divide before summing.

### QA-C-12 (S3): no CAGR operation

- **Where:** `calculator.py:20-21` (`BINARY_OPS`/`NARY_OPS`).
- **Impact:** "What was revenue CAGR 2020–2024?" needs a power, which no operation supplies, so
  the model does the math itself (breaking the "math never in the model" rule) and the figure
  comes out unverified.
- **Proposed fix:** add `cagr: [start, end, years] → ((end/start)^(1/years) − 1) × 100`. Raise
  when start ≤ 0, end < 0 or years ≤ 0. Add it to `PERCENT_OPS` in verify.py and to the tool
  description.

### QA-C-13 (S4): missing `label` escapes `run_compute_tool`

- **Where:** `calculator.py:131`. The record is built outside the `try`.
- **Repro:** `run_compute_tool({"operation": "sum", "values": [{"value": 1}]})` → `KeyError`.
  The strict tool schema requires `label`, so this cannot happen through the API today.
- **Proposed fix:** use `v.get("label", "")`, or move the record build inside the `try`.

### QA-C-14 (S3): unit hint without parentheses not detected

- **Where:** `backend/app/edgar/parser.py:62-64` (`UNIT_RE` requires a leading `(`).
- **Repro:** a table whose header cell reads "In thousands" → `Block.unit == ""`, so the chunk
  header has no unit and a thousands table can be read as millions. Related: a later
  table can inherit the previous sub-heading as its title (seen with "(In Millions)" carried
  over to a table whose unit line was "Amounts in thousands of U.S. dollars").
- **Proposed fix:** make the parenthesis optional and anchor on "in/dollars in/amounts in ...
  (millions|thousands|billions)" within the first rows and captions. Clear the carried-over
  heading when a new unit line is seen.

### QA-C-15 (S4): unit line used as the table title

- **Repro:** caption "BERKSHIRE" followed by "(Dollars in millions)" → `table_title ==
  "(Dollars in millions)"` (`parser.py:370-371`: the unit line passes `_is_subheading`).
- **Proposed fix:** exclude lines that match `UNIT_RE` from the caption candidates.

### Not defects (checked, behaving as designed)

- Off by 1 % ("$387.1 billion", "$394,945 million"), off by 0.1 % on a precise source
  ("$391,426 million", "$391.43 billion", "$93.83 billion"), and over-rounding ("$400 billion",
  "$390 billion") are all flagged.
- A split number ("$391 .0 billion") is read as "$391" and flagged. It is not mis-verified.
- "2.1%" where the real change is 2.1 pp (only a `difference` record exists) is flagged.
- Legitimate formats pass: "$391.0 billion", "$391,035 million", "391,035 million",
  "≈$391B", "~$391 billion", "$391.0B", "$391.0bn", "$ 391.0 billion", "$391.04 billion",
  "$0.39 trillion", citation markers, "21.5%", "21.5 percent", the table "46.2%", Amazon
  "(2,722)" as "$2.7 billion", Netflix thousands as "$39.0 billion" / "$39,001 million",
  XBRL "$391,035 million" / "$391.0 billion", EPS "$6.08", and computed "2.02%" / "2.0%" /
  "$7.75 billion".
- Calculator: on 2,000 Hypothesis examples per property, percent_change, margin, percentage,
  ratio, difference, sum and average equal the exact `Fraction` reference rounded
  half-to-even (integer inputs, except exact rounding ties), and stay within half a unit
  of the last decimal on any finite float input, including subnormal and 1e150-scale values.
  A zero base (also `-0.0`) always raises `ValueError`. A negative base for percent_change
  uses the magnitude (documented: the sign follows new − old). max and min return the
  input with its label.
- Parser: Netflix "(in thousands …)" tables give `unit == "in thousands"` and the chunk header
  ends "· in thousands". `(192,165` + `)` gives `(192,165)`; `$(` + `5,000` + `)` gives
  `$(5,000)`; `(4.5` + `)%` gives `(4.5)%`. Em-dash, en-dash and hyphen zero cells keep their
  column. Unit variants "(Dollars in millions)", "($ in thousands)", "(In Millions)",
  "(in billions)" and "(Amounts in thousands)" are detected, as is a unit inside the table's
  header cell. Large tables split by rows repeat the header in every piece and lose no row.

## Files added or changed

| File | Change |
|---|---|
| `docs/qa/phase-c-plan.md` | new: test plan |
| `docs/qa/phase-c-report.md` | new: this report |
| `backend/tests/unit/test_verify_adversarial.py` | new: 93 tests (69 pass, 24 strict xfail) |
| `backend/tests/unit/test_calculator_properties.py` | new: 39 tests, Hypothesis with 2,000 examples per property (32 pass, 7 strict xfail) |
| `backend/tests/unit/test_edgar_parsing.py` | added `TestParserRegression` (13 tests, 1 strict xfail) and a big-table split test; `import pytest` |
| `backend/pyproject.toml`, `backend/uv.lock` | dev dependencies `pytest-cov` (7.1.0), `hypothesis` (6.170.28); pulls in `coverage`, `sortedcontainers` |

## Not done or limits

- `make test-integration` (B5) and live/eval runs are out of Phase C scope.
- BRK-B and bank layouts (QA_PLAN C5) were tested with small synthetic snippets of their unit
  styles, not with real BRK-B or bank filings. No such filings are in the fixtures.
- A unit-test coverage gap remains on the F-pages → Item 8 relabelling and the facts.py
  period guards (listed above). Tests are not added there because Phase B5 covers them on
  real data. Adding fixtures for them is recommended.
