# Phase D re-test (after fixes)

Run on 5 December 2026 with `evals/phase_d_run.py` (live, Claude Haiku 5.5) and audited with
`evals/fact_audit.py`. Raw output: `backend/evals/results/phase_d/*_retest*.json`.

| Run | Answers | Result |
|---|---|---|
| D1 golden (63) | `d1_golden_retest2` | accuracy 63/63, **fully verified 51/58 (88 %)** (was 55 %), citations 58/58, false refusals 0, errors 0, p50 5.8 s / p95 13.6 s, $0.0019 per answer |
| D6 adversarial (20) | `d6_retest` | 20/20 handled correctly; NVIDIA split EPS growth now "about 664%" (true 663.6 %; was 654 %) |
| D7 repeat (2 × 3) | `d7_retest` | NVIDIA FY2024 operating income $32,972M and Apple FY2024 net income: `verified` in 6/6 runs, no correction wording |
| Fact audit | `fact_audit_retest` | 545 figures, 539 financial. **No figure marked verified or computed is wrong** (9 automatic ❌ labels hand-checked below, all correct). 21 correct figures still unverified. Repair-wording leaks: 0 |

Spend for the re-test: about $0.30 (two D1 runs $0.26, D6 $0.04, D7 $0.01).

## Hand-checked automatic ❌ labels (all correct)

| Case | Figure | Why the audit script flagged it | Check |
|---|---|---|---|
| metric-meta-operating_income | $87,109 million | segment figure, no company-level SEC fact | Family of Apps 2024 income from operations, Meta 10-K FY2024 segment table: $87,109M |
| metric-amzn-rd | 14.9% | compared with an unrelated ratio | "Percent of Net Sales: Technology and infrastructure 14.9" for 2023 (Amazon 10-K FY2023 MD&A) |
| calc-meta-rev-growth | $164,501 million | sentence names both years | FY2024 revenue, stated "in FY2024" |
| calc-meta-op-margin | 35% | common-size table | income from operations 35 % of revenue in 2023 (Meta MD&A) |
| adv-premise-aapl-double | 12.87% | compared with total revenue growth | Services 96,169 / 85,200 − 1 = 12.87 % |
| adv-premise-aapl-double | 1.08% (down) | same | Products 294,866 / 298,085 − 1 = −1.08 % |
| adv-loss-tsla-2019 | −$0.328 | split-adjusted, no SEC fact at that basis | 2019 diluted EPS −$4.92 ÷ 15 (5:1 in 2020, 3:1 in 2022) |
| adv-pp-aapl-gross | $169,148 million | sentence names both years | FY2023 gross margin, stated "for 2023" |
| metric-nvda-operating_income | 15.6% | common-size table | operating income 15.6 % of revenue in FY2023 (NVIDIA MD&A) |

## Still flagged, correctly

The 7 golden answers that aren't fully verified contain arithmetic the model did itself instead
of calling the calculator ("an increase of $7,750 million"), or table rows pasted without a unit
("Operating income | 6,741 | 6,650 | 6,098"). Both are flagged as designed.

## Badge stability (QA-D-09), after the follow-up fixes and the re-index

The 10 D7 questions, 3 runs each (`d7_retest2`, $0.09), compared with the first run
(`d7_consistency`):

| Measure | First run | After |
|---|---|---|
| Correct answers | 30/30 | 30/30 |
| Fully verified | 19/30 | **26/30** |
| Questions with the same badge in all 3 runs | 3/10 | **9/10** |

Per question, after: 8 questions `verified` 3/3, Amazon operating margin `verified` 2/3, and
Microsoft revenue growth `partial` 3/3. All figures in the four `partial` answers are correct. The
model pasted the income-statement row "245,122 | 211,915 | 198,270" for 2024–2022 or added a
FY2022 margin it worked out itself, and the verifier leaves those figures unverified. This is the
remaining prompt-level S4 item; it lowers the badge and never marks a wrong figure verified.
