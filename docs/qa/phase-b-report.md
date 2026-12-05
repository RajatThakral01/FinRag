# Phase B report: is the stored data right? (ingestion audit)

Run date: 5 Dec 2026 · plan: `docs/qa/phase-b-plan.md` · script: `backend/evals/data_audit.py` ·
raw results: `backend/evals/results/data_audit.json` · system under test: dev Postgres `finrag`
(read-only; every connection runs with `default_transaction_read_only=on`, SELECT only).

## Gate verdict: **FAIL**

| Step | Pass criterion (QA_PLAN) | Result | Verdict |
|---|---|---|---|
| B1 facts reconciliation | ≥ 99.5 % identical, every mismatch explained | **2,053 / 2,237 = 91.78 % exact**; 184 not exact, 0 explained by restatement or alias choice; 16 (metric, FY) pairs missing | **FAIL** |
| B2 fiscal-year mapping | 100 % | **2,053 / 2,237 = 91.78 %**; 184 facts carry the wrong FY label or period | **FAIL** |
| B3 text completeness | 100 % | 27/27 filings have Items 1, 1A, 7, 7A, 8; 135/135 sampled sentences found; 28,113/28,113 sentences of the original HTML found | PASS |
| B4 tables | no lost rows, units kept | 9/9 income statements: 184/184 rows, 9/9 year headers, 9/9 units, 9/9 in Item 8. **But** 23 continuation pieces of split tables (15 filings) lose their year column header | PASS on the plan's criterion, with an S2 defect |
| B5 integration suite | all pass | 13 passed, 0 failed, 0 skipped | PASS |

All 184 bad facts come from **one root cause in the fiscal-year mapping** (`app/edgar/facts.py`)
and sit in old years: every fact for **FY2017 and later (1,344 facts) is exact, including all
635 facts for FY2022–FY2026**, which are the years the 27 indexed 10-Ks cover. The bad facts are
the first stored year of each of the 9 companies, NVIDIA FY2010–FY2014, and Meta's FY2016
balance sheet. They are still served to users: the charts (`time_series`) return all years, and
`facts_document` makes them a citable source that the verifier trusts. So a question such as
"Apple revenue in fiscal 2009" would get FY2008's figure, shown as verified.

**Phase D is blocked until D-B1 to D-B3 are fixed and B1/B2 re-run** (`uv run python evals/data_audit.py --only b1,b2`).

## B1: facts reconciliation (SEC XBRL Company Facts API)

Method: `companyfacts/CIK##########.json` fetched directly (urllib, own throttle at 4 req/s,
cached). The reference for (company, metric, FY) is the value **as reported in that fiscal year's
own 10-K**, using the highest-priority alias tag in that filing. The FY's own 10-K is found
independently: the 10-K whose latest annual period ends on the FY's calendar end date (see B2).
If the own 10-K has no value, the reference is the earliest-filed 10-K value (25 facts, all
exact). The fiscal year comes from the calendar in B2, never from the SEC `fy` field.

**Alias mapping (FinRAG's, `app/edgar/facts.py:30-68`; the audit uses it as a specification):**

| Metric | us-gaap tags, priority order | Unit |
|---|---|---|
| revenue | Revenues → RevenueFromContractWithCustomerExcludingAssessedTax → SalesRevenueNet → RevenueFromContractWithCustomerIncludingAssessedTax | USD |
| cost_of_revenue | CostOfRevenue → CostOfGoodsAndServicesSold → CostOfGoodsSold | USD |
| gross_profit | GrossProfit | USD |
| research_and_development | ResearchAndDevelopmentExpense → …ExcludingAcquiredInProcessCost | USD |
| sga | SellingGeneralAndAdministrativeExpense → GeneralAndAdministrativeExpense | USD |
| operating_income | OperatingIncomeLoss | USD |
| net_income | NetIncomeLoss → ProfitLoss | USD |
| eps_diluted | EarningsPerShareDiluted | USD/shares |
| operating_cash_flow | NetCashProvidedByUsedInOperatingActivities | USD |
| capex | PaymentsToAcquirePropertyPlantAndEquipment → PaymentsToAcquireProductiveAssets → PaymentsForProceedsFromProductiveAssets | USD |
| total_assets / total_liabilities | Assets / Liabilities (instant) | USD |
| stockholders_equity | StockholdersEquity → …IncludingPortionAttributableToNoncontrollingInterest (instant) | USD |
| cash | CashAndCashEquivalentsAtCarryingValue → CashCashEquivalentsRestrictedCash… (instant) | USD |
| long_term_debt | LongTermDebtNoncurrent → LongTermDebt (instant) | USD |
| diluted_shares | WeightedAverageNumberOfDilutedSharesOutstanding | shares |
| free_cash_flow | derived: operating_cash_flow − capex | USD |

| Test | Result |
|---|---|
| B1-01 exact | 2,053 / 2,237 (91.78 %) |
| B1-02 explained (restatement / alias) | 0 / 0. The 184 non-exact facts are 182 `mismatch` + 2 `no_reference`; none equals a restated or alternative-alias SEC value for the labelled year. All 184 are the FY-label defects below |
| B1-03 provenance (stored concept + accession + form + period + value exist in SEC data) | 2,109 / 2,109 tagged facts (0 failures). The stored numbers are real SEC numbers, attached to the wrong year |
| B1-04 free cash flow = OCF − capex | 118 / 128 exact; the 10 others inherit the FY defect |
| B1-05 completeness (FYs inside each company's stored range) | 16 missing: NVDA FY2014 × 14 metrics (the whole year), NVDA FY2012 capex and free cash flow |
| B1-06 units / scale | 0 unit errors, 0 ×10³/×10⁶ errors |
| Same value, different tag from the reference | 0 |

| Ticker | Facts | Exact | Not exact | Bad FY(s) |
|---|---|---|---|---|
| AAPL | 301 | 285 | 16 | 2009 |
| ADBE | 263 | 247 | 16 | 2009 |
| AMZN | 239 | 224 | 15 | 2009 |
| GOOGL | 169 | 155 | 14 | 2015 |
| META | 217 | 199 | 18 | 2012, 2016 (assets, liabilities) |
| MSFT | 285 | 269 | 16 | 2010 |
| NFLX | 273 | 256 | 17 | 2009 |
| NVDA | 248 | 191 | 57 | 2010, 2011, 2012, 2013 (+ FY2014 missing) |
| TSLA | 242 | 227 | 15 | 2011 |

Examples (stored vs SEC value for the labelled year, own 10-K):

| Fact | Stored (period end) | SEC reference | Note |
|---|---|---|---|
| AAPL revenue FY2009 | $32,479M (2008-09-27) | $36,537M (FY2009 10-K) | stored value is FY2008 |
| MSFT revenue FY2010 | $58,437M (2009-06-30) | $62,484M | stored value is FY2009 |
| GOOGL revenue FY2015 | $66,001M (2014-12-31) | $74,989M | stored value is FY2014 |
| NFLX net income FY2009 | $83.0M (2008-12-31) | $115.9M | stored value is FY2008 |
| NVDA revenue FY2010 | $3,424.9M (2009-01-25) | $3,326.4M | stored value is FY2009 |
| NVDA revenue FY2011 | $3,997.9M (2012-01-29) | $3,543.3M | stored value is FY2012 |
| NVDA revenue FY2013 | $4,130.2M (2014-01-26) | $4,280.2M | stored value is FY2014 |
| META total assets FY2016 | $52,262M (2016-03-31) | $64,961M (2016-12-31) | a 31 March instant |
| META total liabilities FY2016 | $3,674M (2016-03-31) | $5,767M | a 31 March instant |

## B2: fiscal-year mapping

Independent calendar: AAPL last Saturday of September; ADBE Friday closest to 30 Nov; MSFT 30 Jun;
NVDA last Sunday of January; AMZN, GOOGL, META, NFLX, TSLA 31 Dec. FY label = calendar year of the
period end (NVIDIA FY2025 ended 26 Jan 2025; Adobe FY2023 ended 1 Dec 2023).

| Test | Result |
|---|---|
| B2-01/02 label matches period end and period end is on the calendar | 2,053 / 2,237 (91.78 %) |
| B2-03 duration one year, start = previous FY end + 1 | included above; no additional failures |
| B2-04 `companies.fiscal_year_end` = SEC submissions `fiscalYearEnd` | 9 / 9 |
| B2-05 10-K documents: FY label, SEC `reportDate`, primary document | 27 / 27 |
| B2-05 chunks: ticker and FY equal their document's | 11,232 / 11,232 |

Failures by cause:

| Cause | Facts | Where |
|---|---|---|
| First stored year holds the prior year's comparative | 139 | AAPL 2009, ADBE 2009, AMZN 2009, GOOGL 2015, META 2012, MSFT 2010, NFLX 2009, NVDA 2010, TSLA 2011 |
| NVIDIA FY labels one year low (SEC `fy` field is wrong in those filings) | 43 | NVDA 2011, 2012, 2013 (and FY2014 missing, FY2010/FY2011 true values lost) |
| Off-calendar instant chosen for a balance-sheet item | 2 | META 2016 total assets, total liabilities |

## B3: text completeness (all 27 filings, 9 companies)

The original 10-K HTML was downloaded from EDGAR Archives. The primary document name came from
the SEC submissions API, not from FinRAG's `source_url` (B2-05 confirms they agree). It was
parsed with the standard-library `html.parser`, skipping the hidden XBRL header and
`display:none`.

| Test | Result |
|---|---|
| B3-01 Items 1, 1A, 7, 7A, 8 present | 27 / 27 filings (135 / 135 items) |
| B3-02 item plausibility | no item under 200 characters; smallest is TSLA Item 7A (1 chunk, ~1k chars, which matches the short 7A in the filing); Item 8 has 33–62 table chunks per filing |
| B3-03 5 sampled sentences per filing (seeded, 5 document regions, unique, 80–400 chars) | **135 / 135** found inside a single chunk |
| B3-04 every qualifying prose sentence in the filing | **28,113 / 28,113** found inside a single chunk (0 split across chunks, 0 missing) |
| Controls | negative: 14 / 683 Apple FY2024 sentences "found" in Microsoft FY2024 chunks (shared legal boilerplate only); perturbed sentences: 0 / 683 found. So the matcher can fail |

## B4: income statement tables (latest 10-K of each of the 9 companies; the plan's minimum is 5)

| Filing | Rows with values (HTML → stored) | Year headers | Unit HTML → stored | Item | Stored chunk(s) |
|---|---|---|---|---|---|
| AAPL FY2026 | 20 / 20 | 2026, 2025, 2024 ✓ | millions → millions | 8 | 1 |
| ADBE FY2025 | 28 / 28 | 2025, 2024, 2023 ✓ | millions → millions | 8 | 1 |
| AMZN FY2025 | 23 / 23 | 2023, 2024, 2025 ✓ (ascending, as filed) | millions → millions | 8 | 1 |
| GOOGL FY2025 | 13 / 13 | 2023, 2024, 2025 ✓ | millions → millions | 8 | 1 |
| META FY2025 | 15 / 15 | 2025, 2024, 2023 ✓ | millions → millions | 8 | 1 |
| MSFT FY2026 | 20 / 20 | 2026, 2025, 2024 ✓ | millions → millions | 8 | 1 |
| NFLX FY2025 | 15 / 15 | 2025, 2024, 2023 ✓ | **thousands → thousands** | 8 | 1 |
| NVDA FY2026 | 19 / 19 | 2026, 2025, 2024 ✓ | millions → millions | 8 | 1 |
| TSLA FY2025 | 31 / 31 | 2025, 2024, 2023 ✓ (first piece only) | millions → millions | 8 | **2** |

A row matches when the normalised label and all of its numbers, in order, are equal (duplicate
labels such as NFLX "Basic"/"Diluted" are compared as a multiset). Stored rows all have the
table's width (4 cells), and no number sits in the label column, so no row shifted columns
(B4-05).

**B4-06 (added during execution):** when a table is split into several chunks, each piece
should repeat the column header. Across all 27 filings, 208 continuation pieces were found. In
**23 of them (15 filings) the year header row is missing**: the cash-flow statements of AMZN,
META, GOOGL, NFLX and TSLA, the balance sheets of GOOGL FY2023 and NFLX, the TSLA income
statement (weighted-average share rows) and a GOOGL tax note. Example, AMZN FY2025 chunk 160
(Amazon's columns run 2023 → 2025, oldest first):

```
… CONSOLIDATED STATEMENTS OF CASH FLOWS · in millions
|  |  |  | Year Ended December 31, |
| Net cash provided by (used in) financing activities | (15,879) | (11,812) | 9,661 |
```

No row or unit is lost, so B4 passes on the plan's wording. But a model that reads this chunk
alone cannot tell which column is which year, and for Amazon the natural guess is wrong. This is
an R2 (wrong-period) risk, filed as D-B4.

## B5: integration suite

`cd backend && uv run pytest -m integration -q` → **13 passed, 400 deselected, 0 failed, 0 skipped
(23 s)**. I read `tests/integration/test_retrieval.py`, `tests/integration/test_edgar.py` and
`app/retrieval/hybrid.py` beforehand: they only read the dev DB (SELECT) and EDGAR through the
app's disk-cached client, so nothing needed skipping. The suite does not catch D-B1 to D-B3:
`test_xbrl_facts_match_filings` checks only AAPL FY2023/2024 and NVDA FY2024 revenue.

## Defects

| ID | Sev | Summary | Root cause | Proposed fix |
|---|---|---|---|---|
| D-B1 | **S1** | The first stored fiscal year of all 9 companies holds the previous year's figures (139 facts, e.g. AAPL "FY2009" revenue = FY2008's $32.5B). That FY's true values are not stored at all | `app/edgar/facts.py:108-125` `fiscal_years_by_period_end` gives a period end the smallest `fy` of any 10-K that reports it. A period that only appears as a comparative in the company's first XBRL 10-K gets that filing's `fy` (one too high), and the clamp at `:125` allows ±1. Then in `_best_by_year` (`:170-173`) a comparative counts as "own" (`e.fy == fy` holds for every fact in that filing), so when two period ends map to one FY the first entry in SEC list order wins (the older period) | Derive the FY of a period from the 10-K whose own reporting period it is: the accession's `dei:DocumentPeriodEndDate`, or the latest annual end in the accession. Never take it from a comparative's `fy`. Make "own" mean `end == that accession's period end`. Fail loudly if two different period ends map to one (metric, FY). Add unit tests with Apple FY2008/2009 and NVIDIA FY2012–2014 fixtures, then re-ingest facts |
| D-B2 | **S1** | NVIDIA FY2010–FY2014 scrambled: "FY2011" = the year ended Jan 2012, "FY2012" = Jan 2013, "FY2013" = Jan 2014; FY2014 missing (14 metrics); true FY2010/FY2011 lost (43 mislabelled + 16 missing facts) | Same function, `app/edgar/facts.py:116-125` (and the module docstring `:5-7`, which assumes the SEC `fy` is the company's FY label). NVIDIA's 10-Ks for FY2012–FY2014 carry `fy` = 2011–2013 in Company Facts, so the min-`fy` rule shifts them one year back. The clamp keeps them, and collisions drop years | Same fix as D-B1. The FY label must come from the period end and the company's calendar (FY = year of the period end; for 52/53-week years that end in the first days of January, the year before), not from the SEC `fy` field. `app/ingestion/pipeline.py:208` uses the same `fy` for document labels (correct for the 27 current documents, but the same risk) |
| D-B3 | **S1** | Meta FY2016 total assets $52,262M and total liabilities $3,674M come from a 31 Mar 2016 instant; the FY2016 10-K reports $64,961M / $5,767M at 31 Dec 2016 | `app/edgar/facts.py:118-119` skips the date filter for instants, so any instant date in a 10-K (here a Q1 context in the FY2016 10-K) gets mapped to an FY at `:122`. `_best_by_year` `:150-173` doesn't require an instant to fall on the FY end and keeps the first match | Accept an instant only if its date equals the FY's period end (the same date as the duration facts of that 10-K); prefer the entry whose date equals the own 10-K's period end |
| D-B4 | **S2** | 23 continuation pieces of split tables (15 filings, mostly cash-flow statements; also TSLA income statement shares rows, GOOGL/NFLX balance sheets) lose the year column header, so the numbers are unlabelled by year (wrong-period risk, worst for Amazon's oldest-first column order) | `app/edgar/chunker.py:80-83` `_table_pieces`: `first_data` is the first row with any digit in `r[1:]`, so the year header row (`| | 2025 | 2024 | 2023 |`) counts as data and only the row above it is repeated | Treat rows whose non-empty cells are all years (or dates / "fiscal 20xx") as header rows. Or reuse the parser's `first_data` (`app/edgar/parser.py:151-153`, which needs a numeric cell that isn't a year). Add a chunker test with a cash-flow table over 700 tokens. Re-chunk the affected filings |
| D-B5 | S4 | The integration suite can't catch D-B1 to D-B4: one revenue figure per company for recent years, and no test of split-table headers | `tests/integration/test_retrieval.py:68-74`, `tests/integration/test_edgar.py` | Run `evals/data_audit.py --only b1,b2` in CI (or a nightly job) with a ≥ 99.5 % / 100 % gate; add the chunker regression test from D-B4 |

No S3 defects were found. Not defects: `companies.fiscal_year_end` = "0925" for Apple while
FY2026 ended 26 Sep. That is the SEC's own `fiscalYearEnd`, and FinRAG doesn't use it to label
years.

## What was not checked / limitations

- B3 checks that Items exist and that sentences survive. It does not check that each sentence is
  labelled with the *right* Item (a sentence from Item 7 tagged as Item 1A would still pass).
- B3 sampling is automated (seeded random from 5 regions), not hand-picked. To make up for that,
  B3-04 checks every qualifying prose sentence in the filing. Sentences inside tables (including
  layout tables) are excluded from B3, and table content is covered only by B4.
- B4 covers the income statement of the latest 10-K per company (9 of 27 filings); other tables
  are covered only by the B4-06 header check.
- B1 reference values are "as originally reported in the FY's own 10-K". Later restatements
  (e.g. Apple's FY2009 revenue restated from $36.5B to $42.9B) are not what FinRAG stores and are
  not checked as alternatives, except to classify differences (none were needed).
- The `dei` namespace, 10-Q data, uploads and embeddings are out of scope.
- `backend/evals/results/sec_cache/` is also used by another QA agent (its files have different
  names, `companyfacts_*`, `doc_*`, etc.). My script reads only its own cache keys
  (`data.sec.gov_*`, `www.sec.gov_*`). The directory is git-ignored by
  `backend/evals/results/sec_cache/.gitignore`. SEC traffic for this phase: 46 requests in total (9 Company Facts, 10 submissions pages, 27 filings)
  at ≤ 4 req/s, all later runs served from the cache.
