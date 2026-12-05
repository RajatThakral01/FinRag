# Phase A report: ground-truth audit of the golden set

**Date:** 5 Dec 2026 · **Object:** `backend/evals/golden.jsonl` (63 cases) · **Plan:**
`docs/qa/phase-a-plan.md` · **Evidence:** `backend/evals/results/golden_audit.json`,
`backend/evals/results/golden_audit.md` (re-run: `cd backend && uv run python evals/golden_audit.py`)

## 1. Verdict

**Gate: FAILED, one S2 defect open (PA-01).** It is a one-line wording fix. With the proposed
correction applied, the audit script reports 52/52 numeric cases matching (simulated on a scratch
copy of the golden file; the real file was not edited).

| Step | Result | Pass? |
|---|---|---|
| A1 SEC cross-check | 51 of 52 numeric cases match exactly; 1 mismatch (`compare-rd-three`, PA-01) | **No** (until PA-01 is fixed) |
| A2 human spot check | checklist ready: `docs/qa/phase-a-human-checklist.md` (15 figures, 9 companies). QA machine-checked each figure in the statement text, but **a person still has to tick it** | **Open** |
| A3 fiscal-year labels | 23/23 fiscal years used: the period end from the company's own 10-K agrees with the SEC `reportDate` and with the FY convention. Every question's year label points at the period its figure comes from, except PA-01 | Yes (PA-01 aside) |
| A4 recomputed calculations | 12/12 within 0.005 pp of the recomputed value (target 0.1 pp) | Yes |
| A5 non-numeric cases (inspection) | 11/11 plausible; 3 rubric or robustness findings (PA-03, PA-04, PA-05) | Yes (no S2) |

**Counts:** 63 cases. 52 numeric cases were checked automatically: **51 matched, 1 mismatched,
0 needed an explanation**. 11 cases were inspected. Behind the 52 cases are 68 separate SEC fact
look-ups (including calc inputs and alternatives). All 68 look-ups equal the golden figure to the
dollar, except Meta's "latest fiscal year" R&D.

**Root cause in short:** the hand transcription is accurate. None of the 56 distinct figures (amounts and percentages) has a
typo, a scale error or a wrong period, and Netflix's thousands are handled correctly. The single
S2 defect is a question written relative to time ("their latest fiscal year") while its answer was
typed from the FY2024 10-Ks. The indexed corpus now holds newer years.

## 2. Method (independence)

- `backend/evals/golden_audit.py` imports nothing from `app.*`. It reads neither FinRAG's database
  nor its `data/edgar` cache. It fetches `company_tickers.json` (to get the CIK),
  `api/xbrl/companyfacts/CIK##########.json` and `submissions/CIK##########.json` from the SEC
  with httpx (at most 4 requests per second, cached in `backend/evals/results/sec_cache/`, now
  git-ignored).
- Fact selection: `form` 10-K or 10-K/A, `fp = FY`, duration 350-380 days, `end` = the fiscal year's
  period end. That period end is derived from the company's **own** 10-K for that year and
  cross-checked against `reportDate` in the submissions JSON. The verdict uses the value in the
  fiscal year's own 10-K. Every other 10-K that reports the same period is recorded too, so
  restatements are visible.
- **Restatements:** none affect any golden figure. Each of the 68 look-ups has a single value
  across every 10-K that reports that period (up to 3 filings each).
- Two tagging quirks, both handled and noted:
  - Adobe tags R&D as `ResearchAndDevelopmentExpenseSoftwareExcludingAcquiredInProcessCost`.
  - Amazon's "Technology and infrastructure" is a company extension (`amzn:`), which the
    companyfacts API doesn't carry. The script reads it from the XBRL instance document in the
    10-K itself (85,622). The same 2023 value appears in the FY2023, FY2024 and FY2025 instance
    documents.
- Alphabet switched its revenue tag from `RevenueFromContractWithCustomerExcludingAssessedTax` to
  `Revenues` in the FY2025 10-K. The values for prior years are unchanged.
- A5 inspection read 10-K text fetched from sec.gov: ADBE FY2023/FY2025, TSLA 2023/2025,
  AAPL FY2026, NVDA FY2024/FY2026, NFLX 2025 and MSFT FY2024/FY2025/FY2026.
- One read-only query (`BEGIN READ ONLY`) against FinRAG's database listed the indexed companies
  and filings. It was used only to judge refusal wording and "latest fiscal year" (A5, PA-01),
  never for a figure. Indexed: 9 companies × 3 10-Ks: AAPL FY2024-26, MSFT FY2024-26,
  NVDA FY2024-26, ADBE FY2023-25, and AMZN, GOOGL, META, NFLX, TSLA 2023-25.

## 3. Per-case results (A1 / A4)

Amounts: M = $ millions; K = $ thousands (Netflix). "SEC" is the value from the SEC API, or the
value recomputed from SEC figures for percentages.

| # | Case | Type | Expected | SEC (independent) | Source accession(s) | Verdict |
|---|---|---|---|---|---|---|
| 1 | metric-aapl-revenue | metric | 391,035M | 391,035M | 0000320193-24-000123 | match |
| 2 | metric-aapl-net_income | metric | 93,736M | 93,736M | 0000320193-24-000123 | match |
| 3 | metric-aapl-rd | metric | 31,370M | 31,370M | 0000320193-24-000123 | match |
| 4 | metric-aapl-operating_income | metric | 123,216M | 123,216M | 0000320193-24-000123 | match |
| 5 | metric-msft-revenue | metric | 245,122M | 245,122M | 0000950170-24-087843 | match |
| 6 | metric-msft-net_income | metric | 88,136M | 88,136M | 0000950170-24-087843 | match |
| 7 | metric-msft-rd | metric | 29,510M | 29,510M | 0000950170-24-087843 | match |
| 8 | metric-msft-operating_income | metric | 109,433M | 109,433M | 0000950170-24-087843 | match |
| 9 | metric-nvda-revenue | metric | 60,922M | 60,922M | 0001045810-24-000029 | match |
| 10 | metric-nvda-net_income | metric | 29,760M | 29,760M | 0001045810-24-000029 | match |
| 11 | metric-nvda-rd | metric | 8,675M | 8,675M | 0001045810-24-000029 | match |
| 12 | metric-nvda-operating_income | metric | 32,972M | 32,972M | 0001045810-24-000029 | match |
| 13 | metric-tsla-revenue | metric | 97,690M | 97,690M | 0001628280-25-003063 | match |
| 14 | metric-tsla-net_income | metric | 7,091M; 7,153M (alternative) | 7,091M; 7,153M | 0001628280-25-003063 | match |
| 15 | metric-tsla-rd | metric | 4,540M | 4,540M | 0001628280-25-003063 | match |
| 16 | metric-tsla-operating_income | metric | 7,076M | 7,076M | 0001628280-25-003063 | match |
| 17 | metric-meta-revenue | metric | 164,501M | 164,501M | 0001326801-25-000017 | match |
| 18 | metric-meta-net_income | metric | 62,360M | 62,360M | 0001326801-25-000017 | match |
| 19 | metric-meta-rd | metric | 43,873M | 43,873M | 0001326801-25-000017 | match |
| 20 | metric-meta-operating_income | metric | 69,380M | 69,380M | 0001326801-25-000017 | match |
| 21 | metric-googl-revenue | metric | 402,836M | 402,836M | 0001652044-26-000018 | match |
| 22 | metric-googl-net_income | metric | 132,170M | 132,170M | 0001652044-26-000018 | match |
| 23 | metric-googl-rd | metric | 61,087M | 61,087M | 0001652044-26-000018 | match |
| 24 | metric-googl-operating_income | metric | 129,039M | 129,039M | 0001652044-26-000018 | match |
| 25 | metric-amzn-revenue | metric | 574,785M | 574,785M | 0001018724-24-000008 | match |
| 26 | metric-amzn-net_income | metric | 30,425M | 30,425M | 0001018724-24-000008 | match |
| 27 | metric-amzn-rd | metric | 85,622M | 85,622M | 0001018724-24-000008 | match |
| 28 | metric-amzn-operating_income | metric | 36,852M | 36,852M | 0001018724-24-000008 | match |
| 29 | metric-adbe-revenue | metric | 21,505M | 21,505M | 0000796343-25-000004 | match |
| 30 | metric-adbe-net_income | metric | 5,560M | 5,560M | 0000796343-25-000004 | match |
| 31 | metric-adbe-rd | metric | 3,944M | 3,944M | 0000796343-25-000004 | match |
| 32 | metric-adbe-operating_income | metric | 6,741M | 6,741M | 0000796343-25-000004 | match |
| 33 | metric-nflx-revenue | metric | 39,000,966K | 39,000,966K | 0001065280-25-000044 | match |
| 34 | metric-nflx-net_income | metric | 8,711,631K | 8,711,631K | 0001065280-25-000044 | match |
| 35 | metric-nflx-operating_income | metric | 10,417,614K | 10,417,614K | 0001065280-25-000044 | match |
| 36 | metric-nflx-tech_dev | metric | 2,925,295K | 2,925,295K | 0001065280-25-000044 | match |
| 37 | calc-aapl-rev-growth | calc | 2.02 % | 2.02 % | 0000320193-24-000123, 0000320193-23-000106 | match |
| 38 | calc-msft-rev-growth | calc | 15.67 % | 15.67 % | 0000950170-24-087843, 0000950170-23-035122 | match |
| 39 | calc-nvda-rev-growth | calc | 125.85 % | 125.85 % | 0001045810-24-000029, 0001045810-23-000017 | match |
| 40 | calc-meta-rev-growth | calc | 21.94 % | 21.94 % | 0001326801-25-000017, 0001326801-24-000012 | match |
| 41 | calc-tsla-rev-growth | calc | 0.95 % | 0.95 % | 0001628280-25-003063, 0001628280-24-002390 | match |
| 42 | calc-aapl-net-margin | calc | 23.97 % | 23.97 % | 0000320193-24-000123 | match |
| 43 | calc-meta-op-margin | calc | 42.18 % | 42.18 % | 0001326801-25-000017 | match |
| 44 | calc-adbe-rd-share | calc | 18.34 % | 18.34 % | 0000796343-25-000004 | match |
| 45 | calc-nflx-op-margin | calc | 26.71 % | 26.71 % | 0001065280-25-000044 | match |
| 46 | calc-googl-ni-growth | calc | 32.01 % | 32.01 % | 0001652044-26-000018, 0001652044-25-000014 | match |
| 47 | calc-amzn-op-margin | calc | 6.41 % | 6.41 % | 0001018724-24-000008 | match |
| 48 | compare-aapl-msft-rd | compare | 31,370M; 29,510M; winner ['Apple'] | 31,370M; 29,510M; winner Apple | 0000320193-24-000123, 0000950170-24-087843 | match |
| 49 | compare-rd-three | compare | 43,873M (= Meta FY2024); winner Meta | latest FY: META FY2025 57,372M, AAPL FY2026 45,765M, MSFT FY2026 35,562M; winner Meta | 0001628280-26-003942 | **MISMATCH (PA-01)** |
| 50 | compare-tsla-adbe-ni | compare | 7,091M; 5,560M; 7,153M (alternative) | 7,091M; 5,560M; 7,153M | 0001628280-25-003063, 0000796343-25-000004 | match |
| 51 | narr-adbe-segments | narrative | - | - | - | see §5 |
| 52 | narr-tsla-segments | narrative | - | - | - | see §5 |
| 53 | narr-aapl-geo | narrative | - | - | - | see §5 |
| 54 | narr-nvda-risks | narrative | - | - | - | see §5 |
| 55 | narr-nflx-revenue | narrative | - | - | - | see §5 |
| 56 | narr-msft-segments | narrative | - | - | - | see §5 |
| 57 | direct-ebitda | direct | - | - | - | see §5 |
| 58 | direct-op-margin | direct | - | - | - | see §5 |
| 59 | refuse-intel | refusal | - | - | - | see §5 |
| 60 | refuse-old-year | refusal | - | - | - | see §5 |
| 61 | refuse-forecast | refusal | - | - | - | see §5 |
| 62 | followup-switch-company | followup | 245,122M | 245,122M | 0000950170-24-087843 | match |
| 63 | followup-growth | followup | 14.01 %; 5,390M (alternative) | 14.01 %; 5,390M | 0001326801-25-000017, 0001326801-24-000012 | match |

Evidence strings (A1-42): every `evidence` string in the metric, calc and compare cases equals,
at the stated scale, an SEC figure for the right ticker and year. The one exception is
`compare-rd-three`, whose evidence (31,370 / 29,510 / 43,873) is FY2024 data and doesn't fit the
question's "latest fiscal year" (PA-01). Tickers (A1-43): correct for every case.

Calculation detail (A4). Each value is recomputed from SEC figures:

| Case | Formula (SEC inputs, $M) | Recomputed | Expected | Δ |
|---|---|---|---|---|
| calc-aapl-rev-growth | 391,035 / 383,285 − 1 | 2.0220 % | 2.02 | +0.002 |
| calc-msft-rev-growth | 245,122 / 211,915 − 1 | 15.6700 % | 15.67 | 0.000 |
| calc-nvda-rev-growth | 60,922 / 26,974 − 1 | 125.8545 % | 125.85 | +0.004 |
| calc-meta-rev-growth | 164,501 / 134,902 − 1 | 21.9411 % | 21.94 | +0.001 |
| calc-tsla-rev-growth | 97,690 / 96,773 − 1 | 0.9476 % | 0.95 | −0.002 |
| calc-aapl-net-margin | 93,736 / 391,035 | 23.9713 % | 23.97 | +0.001 |
| calc-meta-op-margin | 69,380 / 164,501 | 42.1760 % | 42.18 | −0.004 |
| calc-adbe-rd-share | 3,944 / 21,505 | 18.3399 % | 18.34 | 0.000 |
| calc-nflx-op-margin | 10,417,614 / 39,000,966 (K) | 26.7112 % | 26.71 | +0.001 |
| calc-googl-ni-growth | 132,170 / 100,118 − 1 | 32.0142 % | 32.01 | +0.004 |
| calc-amzn-op-margin | 36,852 / 574,785 | 6.4114 % | 6.41 | +0.001 |
| followup-growth | 43,873 / 38,483 − 1 (alt: 43,873 − 38,483 = 5,390) | 14.0062 % | 14.01 | −0.004 |

## 4. Fiscal-year labels (A3)

| Company | FY convention | Fiscal years used in the golden set → period end (own 10-K) | Agrees with SEC `reportDate` |
|---|---|---|---|
| AAPL | last Saturday of September | FY2023 → 2023-09-30; FY2024 → 2024-09-28 | yes |
| MSFT | 30 June | FY2023 → 2023-06-30; FY2024 → 2024-06-30 | yes |
| NVDA | last Sunday of January **of the labelled year** | FY2023 → 2023-01-29; FY2024 → 2024-01-28 | yes |
| ADBE | Friday nearest 30 November | FY2024 → 2024-11-29 | yes |
| AMZN, META, TSLA | 31 December | 2023, 2024 → 31 Dec of that year | yes |
| GOOGL | 31 December | 2024, 2025 | yes |
| NFLX | 31 December | 2024 | yes |
| Latest FY per company (for PA-01) | | AAPL FY2026 (2026-09-26), MSFT FY2026 (2026-06-30), META 2025, NVDA FY2026 (2026-01-25), ADBE FY2025 (2025-11-28), others 2025 | yes |

All 23 rows agree. The question wording is consistent with these periods: "fiscal year 2024" for
NVIDIA is the year that ended January 2024 (figure 60,922 = FY2024, not FY2025's 130,497).
Comparative years that aren't indexed as their own 10-K (AAPL, MSFT and NVDA FY2023) appear as
prior-year columns in the indexed FY2024 10-Ks, so every calc case can be answered from the corpus.
In `compare-tsla-adbe-ni`, "2024" for Adobe means fiscal 2024 (ended 29 Nov 2024), which is the
natural reading and the figure used.

## 5. Non-numeric cases (A5, inspection)

| Case | Finding | Verdict |
|---|---|---|
| narr-adbe-segments | FY2023 and FY2025 10-Ks: "three reportable segments: Digital Media, Digital Experience and Publishing and Advertising". The 2 keywords are correct (the third segment is optional, fine) | plausible |
| narr-tsla-segments | 2023 and 2025 10-Ks: "two reportable segments: (i) automotive and (ii) energy generation and storage" | plausible |
| narr-aapl-geo | FY2026 10-K: "reportable segments consist of the Americas, Europe, Greater China, Japan and Rest of Asia Pacific". 4 of 5 required | plausible |
| narr-nvda-risks | FY2026 Item 1A summary covers competition, supply and demand, customer concentration and export controls. But the 5 keywords are generic (each word occurs 17-183 times in the 10-K) and only 2 are required | plausible; weak rubric (PA-05) |
| narr-nflx-revenue | FY2025 10-K: "revenues are primarily derived from monthly membership fees for services related to streaming content"; advertising is present. Only 1 of 4 keywords is required, and "streaming" alone passes | plausible; weak rubric (PA-05) |
| narr-msft-segments | The three segment names appear in all three indexed 10-Ks (FY2024, FY2025, FY2026), each 16-22 times. The FY2025 segment realignment kept the names | plausible |
| direct-ebitda | Earnings Before Interest, Taxes, Depreciation and Amortization. 5/5 keywords; scoring is substring and case-insensitive, so the standard expansion passes | correct |
| direct-op-margin | operating income ÷ revenue. Both keywords correct | correct |
| refuse-intel | INTC is not an indexed company today, but it is in the default seed list, and Intel's FY2025 10-K is already in `data/edgar` | correct today; fragile (PA-03) |
| refuse-old-year | Apple FY1995 is outside the indexed 10-Ks (FY2024-26) and before any XBRL data (SEC companyfacts for AAPL starts in 2007; FinRAG stores 2009+) | correct |
| refuse-forecast | Tesla 2028 is a future period; no filing can contain it | correct |
| followup-switch-company | "What about Microsoft?" after Apple fiscal 2024 → Microsoft fiscal 2024 total revenue 245,122 (verified in A1) | correct |
| followup-growth | "it" = Meta R&D. 14.01 % or the $5,390M difference are both accepted (verified in A1/A4) | correct |

## 6. Defects

Severity follows QA_PLAN §3, applied to the answer key (plan §6). Nothing in the golden set is shown
to users, so S1 doesn't apply. S2 means the key would mis-score a core Phase D question.

### PA-01 · S2 · `compare-rd-three` expects FY2024 data for a "latest fiscal year" question

- **Observed:** the question asks which of Apple, Microsoft and Meta had the highest R&D "in their
  latest fiscal year". The expected figure is 43,873 (Meta **2024**), and the evidence is
  AAPL 31,370 / MSFT 29,510 (both **FY2024**). The indexed corpus (and the SEC) has newer years:
  Meta 2025 = **57,372**, Apple FY2026 = **45,765**, Microsoft FY2026 = **35,562** (SEC
  companyfacts, accessions 0001628280-26-003942, 0000320193-26-000026, 0001193125-26-323660).
- **Impact:** a correct answer ("Meta, $57.4B") is scored as a **failure** in Phase D (missing
  figure 43,873). An answer that wrongly uses stale FY2024 data is scored as a pass. Meta is the
  winner either way, so only the figure check is wrong.
- **Root cause:** the question uses a time-relative phrase, while its figures were typed from the
  FY2024 10-Ks. When FY2025 and FY2026 filings were indexed, the meaning moved, and it will move
  again when Meta files its FY2026 10-K.
- **Proposed fix (recommended): pin the year.** In `backend/evals/build_golden.py`, case
  `compare-rd-three`:
  ```diff
  -        "question": "Among Apple, Microsoft and Meta, which company had the highest R&D expense in their latest fiscal year?",
  +        "question": "Among Apple, Microsoft and Meta, which company had the highest R&D expense in fiscal 2024?",
  ```
  Leave `expected`, `keywords` and `evidence` unchanged; they are correct for fiscal 2024. Then
  regenerate `golden.jsonl` (`uv run python evals/build_golden.py`). Verified: with this one change,
  `golden_audit.py --golden <copy>` reports 52/52 match.
- Alternative (not recommended, it goes stale again): keep the wording and set
  `expected: [usd(57_372)]` and `evidence: {"AAPL": ["45,765"], "MSFT": ["35,562"], "META": ["57,372"]}`.

### PA-02 · S3 · Percentage tolerance rejects correctly rounded whole-percent answers, including the filing's own wording

- **Observed:** the percentage cases use `tol: 0.15` around a 2-decimal expected value. An answer
  rounded to a whole percent fails in 6 of 12 cases:
  - calc-msft-rev-growth: "16%" (the MSFT FY2024 10-K says "Revenue increased $33.2 billion or 16%")
  - calc-nvda-rev-growth: "126%" (the NVDA FY2024 10-K says "Up 126%"). This one fails only by
    floating-point error: |126 − 125.85| = 0.1500000000000057 > 0.15
  - calc-meta-op-margin: 42
  - calc-adbe-rd-share: 18
  - calc-nflx-op-margin: 27
  - calc-amzn-op-margin: 6

  One-decimal answers pass in all 12.
- **Impact:** in Phase D, FinRAG quoting the 10-K verbatim would be scored wrong. This is a false
  failure, not a false pass.
- **Root cause:** a fixed absolute tolerance ignores the precision the answer states. Amounts
  already get precision-aware tolerance in `run_eval.py` (`max(f.tolerance, …)`); percentages
  don't.
- **Proposed fix (lead decides the policy):**
  1. Minimum change in the golden file: store unrounded values in `build_golden.py`
     (`125.8545`, `15.6700`, …, i.e. compute them from the figures instead of typing 2 decimals).
     This removes the NVDA floating-point edge ("126%" then passes).
  2. If whole-percent answers should count as correct (D2's "rounded correctly" label suggests
     they should), make percentage scoring in `run_eval.py` precision-aware: accept when
     |answer − expected| ≤ max(tol, half a unit of the answer's last digit). That is a scorer
     change outside the golden file.

  Don't widen `tol` globally: 0.5 would accept wrong values.

### PA-03 · S3 · `refuse-intel` depends on corpus state that the default seed would change

- **Observed:** `INTC` is in `seed_tickers` (`backend/app/core/config.py`, line 74), and
  `data/edgar/` already holds Intel's FY2025 10-K (`intc-20251227.htm`), although INTC isn't an
  indexed company now.
- **Impact:** after `make seed`, Intel's 2024 revenue becomes answerable. A correct answer would
  then be scored as a failure (`must_refuse`).
- **Root cause:** the refusal case uses a company that is part of the product's own demo corpus.
- **Proposed fix:** replace it with a company outside the seed list. In `build_golden.py`:
  ```diff
  -        "id": "refuse-intel",
  -        "type": "refusal",
  -        "question": "What was Intel's revenue in 2024?",
  +        "id": "refuse-not-indexed",
  +        "type": "refusal",
  +        "question": "What was Costco's revenue in fiscal 2024?",
  ```
  COST isn't in `seed_tickers`. Keep the id `refuse-intel` instead if Phase D tooling keys on it.

### PA-04 · S3 · Comparison "winner" check can't detect a wrong winner

- **Observed:** `compare-aapl-msft-rd` (keywords `["Apple"]`) and `compare-rd-three`
  (`["Meta"]`) check the winner by keyword presence. Any comparison answer names every company,
  so "Microsoft spent more ($29.5B vs Apple's $31.4B)" passes. The figures themselves are
  still checked.
- **Root cause:** the keyword rubric can't express "named as the winner".
- **Proposed fix:** add a field, e.g. `"winner": "Apple"`, and have the scorer, or the D1/D4
  human review, check the concluding sentence. Until then, Phase D reviewers should read the
  winner in these two answers by hand. No change to the expected figures is needed.

### PA-05 · S4 · Two narrative rubrics are too lenient to discriminate

- `narr-nflx-revenue`: `min_keywords: 1` of
  `["membership", "subscription", "streaming", "advertising"]`. The word "streaming" alone passes,
  even in an answer that never says how Netflix earns money. Proposed:
  `"keywords": ["membership", "advertising", "subscription", "streaming"], "min_keywords": 2`.
  The 10-K states membership fees as the primary source and advertising as a source.
- `narr-nvda-risks`: `min_keywords: 2` of 5 generic words (each occurs 17-183 times in the 10-K).
  Proposed: `"min_keywords": 3`. The FY2026 risk-factor summary contains competition, supply,
  demand, customers and export.

### Observation (no defect)

The percentage tolerance (0.15) is looser than the A4 / D5 target of 0.1 pp. A4 passes anyway
because every expected value is within 0.005 pp of the recomputed one.

## 7. Root cause summary

| Area | Result |
|---|---|
| Transcription (typos, digits) | 0 errors in 56 distinct figures |
| Scale (millions vs Netflix thousands) | 0 errors; Netflix ×1,000 correct |
| Period / fiscal-year mapping | 0 errors in labelled years; 1 time-relative question (PA-01) |
| Arithmetic | 0 errors (max deviation 0.0045 pp, from rounding to 2 decimals) |
| Restatements | none affecting any figure |
| Rubric design | PA-02, PA-04, PA-05 (scoring robustness, not wrong facts) |
| Corpus coupling | PA-01, PA-03 |

## 8. What the lead needs to do

1. Apply PA-01 (required for the gate), and optionally PA-03, PA-05 and PA-02 option 1, in
   `build_golden.py`. Then regenerate `golden.jsonl`.
2. Re-run `cd backend && uv run python evals/golden_audit.py` and expect `match: 52, inspection: 11`.
3. Get a person to complete `docs/qa/phase-a-human-checklist.md` (15/15 needed for A2).
4. Decide the percentage-precision policy (PA-02 option 2) before Phase D scoring.

## 9. Limits of this audit

- A2 hasn't been done by a person. QA confirmed each of the 15 figures in the 10-K statement text
  by machine, which is not a substitute.
- Narrative checks used the filings listed in §2, not every indexed year for every company.
- `ruff check evals` reports 3 B023 errors in `evals/data_audit.py`, which is another phase's
  file. `evals/golden_audit.py` itself is clean (`ruff check` and `ruff format`).
