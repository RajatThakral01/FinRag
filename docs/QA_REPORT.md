# FinRAG QA report

**Date:** 5 December 2026 · **Plan:** [QA_PLAN.md](QA_PLAN.md) · **Detail:** per-phase plans and
reports in [`qa/`](qa/), defect → fix → guard log in [qa/FIXES.md](qa/FIXES.md)

Six phases ran, five of them in parallel, each planned and run by a separate QA agent. I fixed the
defects they found and re-tested each fix against the original repro or real SEC data. This page
gives the result of each phase **after** those fixes.

## Verdict

| Phase | What it checks | First run | After fixes |
|---|---|---|---|
| A: answer key | 63 golden questions against the SEC's own XBRL data | FAIL (1 S2) | **PASS**: 52/52 numeric cases match the SEC, 11 inspected. 15 figures await a human tick |
| B: stored data | 2,505 stored facts and 27 filings against the SEC and the original HTML | FAIL (3 S1, 1 S2) | **PASS**: 0 unexplained facts, fiscal-year labels 2,505/2,505, text 28,113/28,113 sentences |
| C: code | test suites, coverage, adversarial verifier tests | FAIL (8 S1) | **PASS**: 455 backend tests, 0 expected failures, 121 adversarial verifier cases |
| D: answers and per-number facts | 134 live answers; every figure checked against SEC data | FAIL (1 S1, 4 S2) | **PASS**: 63/63 correct, 88 % fully verified, 0 wrong figures marked verified or computed in the re-test |
| E: product and UI | exploratory, 4 browsers and viewports | FAIL (7 S2) | **PASS**: all 7 S2 and the 10 S3/S4 fixed |
| F: non-functional | latency, load, cost, security, resilience, backup | FAIL (2 S2) | **PASS**: both S2 and the 4 S3 fixed |

**Open S1/S2: none.** One S4 item and one data note remain, listed [below](#open-items).

## What "the numbers are factual" rests on

1. **The answer key is right.** Every golden figure was re-fetched from the SEC Company Facts API
   by an independent script that imports nothing from the app (`evals/golden_audit.py`). All 68
   look-ups match to the dollar, and 12/12 calculated answers match within 0.005 pp.
2. **The stored data is right.** Every stored fact was compared with what that fiscal year's 10-K
   reported (`evals/data_audit.py`): 2,359 identical, 142 restated for stock splits (labelled
   "split-adjusted"), 4 later restatements, 0 unexplained.
3. **The verifier can't be fooled cheaply.** A figure counts as verified only if a source holds it
   in the same unit, scale, sign, company, fiscal year and line item. A figure in the wrong year,
   at the wrong company, at 1,000× scale, with the wrong sign, or as a % where the source holds a
   plain number is flagged. Unverified figures are flagged in the answer, and an answer with no
   verified figure is withheld.
4. **Real answers were audited figure by figure.** In the first Phase D run, 1,012 of 1,014
   financial figures in 134 answers matched SEC data fetched independently (99.8 %), with no
   invented figure and none in the wrong period or scale. One wrong figure was marked `computed`
   (an EPS growth rate computed from a rounded input); it is fixed, and the verifier now rejects
   that pattern. In the re-test (545 figures), every figure marked verified or computed is right.

## Answer quality (Phase D re-test)

| Measure | Gate | First run | Re-test |
|---|---|---|---|
| Correct answers (63 golden) | ≥ 80 % | 100 % | **100 %** |
| Answers with every figure verified | ≥ 85 % | 55 % | **88 %** |
| Answers with citations | ≥ 90 % | 100 % | **100 %** |
| Wrong figure shown as verified or computed | 0 | 1 | **0** |
| Draft-revision wording in answers | 0 | 1 | **0** |
| Adversarial questions handled (20) | all | 20/20 | **20/20** |
| Latency p50 / p95 | p95 ≤ 45 s | 10.1 s / 18.2 s | **5.8 s / 13.6 s** |
| Cost per answer | ≤ $0.02 | $0.0025 | **$0.0019** |

Detail: [qa/phase-d-report.md](qa/phase-d-report.md), [qa/phase-d-retest.md](qa/phase-d-retest.md).

## Defects found and fixed

| Severity | Found | Fixed | Open |
|---|---|---|---|
| S1 (wrong number shown as right) | 12 | 12 | 0 |
| S2 (misleading or blocking) | 15 | 15 | 0 |
| S3/S4 | 46 | 45 | 1, see below |

The S1 defects, in short:

- **Fiscal-year mapping (B):** the first stored year of each company, NVIDIA FY2010–FY2014 and
  Meta's FY2016 balance sheet carried the previous year's figure. The cause was trusting a
  comparative column's `fy` tag. The fiscal year now comes from the period's end date plus each
  company's own labelling convention, voted over its 10-Ks.
- **Verifier (C):** it accepted a number of about the right size anywhere in any passage, at any
  of four scales, ignoring sign. It was rewritten to check unit, scale, sign and context.
- **Rounded input (D):** NVIDIA's split-adjusted FY2022 EPS (0.385) was shown to the model as
  $0.39, so the growth it computed was 654 % instead of 663.6 %, and the result was badged
  `computed`. The passage now keeps the precision, and a result computed from rounded inputs is
  checked against the precise sources.

The full list, with the test guarding each fix, is in [qa/FIXES.md](qa/FIXES.md).

## Measured performance (Phase F)

| Measure | Target | Result |
|---|---|---|
| Latency, one user | p50 ≤ 15 s, p95 ≤ 45 s | p50 13.3 s, p95 17.9 s |
| Latency, 10 concurrent users | p95 within 2× single | p95 20.3 s (1.13×), 0 errors |
| Cost per answer | ≤ $0.02 | mean $0.0030, p95 $0.0059 |
| Worker killed mid-ingest | recovers, no corruption | re-claimed, 570/570 chunks, no duplicates |
| Backup and restore | counts match | identical, including content checksums |

## Retrieval

Measured after the re-index:

| Configuration | recall@5 | recall@8 |
|---|---|---|
| Hybrid search (RRF) | 80 % | 90 % |
| + reranker | 86 % | 90 % |
| Full pipeline (+ XBRL facts document) | 50/50 | 50/50 |

## Open items

The 18 S3/S4 items open after the first round are fixed; each fix and its test is in
[qa/FIXES.md](qa/FIXES.md#follow-up-the-18-open-s3s4-items). After the fixes and a re-index, the
badge-stability re-test gave the same badge in all 3 runs for 9 of 10 questions (was 3/10), with
26/30 answers fully verified (was 19/30).

| ID | Sev | What | Where |
|---|---|---|---|
| n/a | S4 | the model sometimes pastes a table row or does small arithmetic itself despite the prompt. Those figures are flagged and cost the "fully verified" badge (4 of 30 answers in the re-test, all figures correct) | prompt |
| n/a | data | the SEC now maps the XOM ticker to a new ExxonMobil holding company with no 10-K yet, so XOM has no data (29 of 30 seed companies indexed) | seed list |

## Tests

507 automated tests pass: 455 backend unit and database tests, 13 integration tests, 28 frontend
unit tests and 11 Playwright end-to-end tests.

## Needs a person

- Tick the 15 figures in [qa/phase-a-human-checklist.md](qa/phase-a-human-checklist.md) against
  the linked filings (about 15 minutes).
- Tick the 15 sampled citations in
  [qa/phase-d-human-citation-checklist.md](qa/phase-d-human-citation-checklist.md): does the cited
  passage support the sentence?
