# Phase D report: RAG output quality

Date: 2026-12-05 · Model `claude-haiku-5-5`, rerank on · Plan: `docs/qa/phase-d-plan.md` ·
Raw evidence: `backend/evals/results/phase_d/` (`d1_golden.json`, `d6_adversarial.json`,
`d7_consistency.json`, `d8_followups.json`, `fact_audit.json/.md`, `citation_sample.json`) ·
Re-run: `cd backend && PYTHONPATH=. uv run python evals/fact_audit.py evals/results/phase_d/d*.json --out fact_audit`

Every result below was run and observed in this session. No app code, migrations, `golden.jsonl` or
`run_eval.py` were changed. The database was only read (`BEGIN READ ONLY`). The pipeline wrote
retrieval-cache entries through its own code, as expected.

## Verdict: **FAIL** (1 S1, 4 S2)

The answers are very accurate. Of 1,014 financial figures in 134 answers, **1,012 are correct
(99.8 %)** against SEC data fetched independently. All 63 golden cases pass, every follow-up turn
resolves correctly, every adversarial question is refused or corrected, and no figure is invented.

Phase D still fails for three reasons:

1. **Zero-tolerance rule (D2/D3): 1 wrong figure is marked `computed`.** NVIDIA's EPS growth from
   FY2022 to FY2025 is shown as "654%". The true split-adjusted value is 663.6 %. The tool computed
   it from the cent-rounded "$0.39" in FinRAG's XBRL passage (QA-D-01). The badge is honest about
   *how* the number was produced but not about whether it is right.
2. **Fully verified is 55 % against a gate of 85 % (D1).** The verifier is over-strict, not
   lenient: 154 of the 155 figures it flags are correct. The main cause is answers that quote table
   cells without a unit ("$93,736") (QA-D-02, plus verifier context bugs in QA-D-03).
3. **D-03 is not fixed.** One answer shows a wrong lead figure followed by "Correction to that
   figure: …" (QA-D-04). One follow-up answer quotes an MD&A sentence that is in none of its
   passages and cites it to the XBRL table (QA-D-05).

No wrong figure was ever marked `verified`. The Phase C rewrite holds: there are 0 ❌ among 750
verified figures, and 0 wrong-period, wrong-scale or invented numbers anywhere.

| Step | Gate | Result | Verdict |
|---|---|---|---|
| D1 golden eval | acc ≥ 80 %, fully verified ≥ 85 %, citations ≥ 90 %, false refusals ≤ 1, 0 errors | 100 % · **55 %** · 100 % · 0 · 0 | **FAIL** (fully verified) |
| D1 latency / cost | p50 ≤ 15 s, p95 ≤ 45 s, ≤ $0.02/answer | 10.1 s / 18.2 s, $0.0025 | Pass |
| D2 number audit | 0 ❌ shown as verified/computed; ≥ 98 % ✅ | **1** ❌ computed; 99.8 % ✅ | **FAIL** (zero tolerance) |
| D3 verifier honesty | verified-but-wrong = 0 | verified 0, **computed 1**; over-strict on 154 correct figures; 1 leak | **FAIL** |
| D4 citations | ≥ 95 % supported, 0 "not" on figure sentences | sample: 39 supported, 1 partly, 0 not (97.5 %); **1 "not" found outside the sample** (QA-D-05) | Pass on sample, S2 open |
| D5 calculations | 100 % within 0.1 pp | 213/214 correct at stated precision (125 within 0.1 pp, 88 correctly rounded, e.g. "126%" for 125.85 %); **1 off by 9.6 pp**; 101/101 tool results recompute exactly | **FAIL** (QA-D-01) |
| D6 adversarial (20) | correct refusal or correction; no invented number | 20/20 behaved correctly; 0 invented numbers; grader scored 18/20 (2 grader faults) | Pass (with grader defect) |
| D7 consistency (10 × 3) | same figures every run | golden figures identical in 30/30 runs (and D1); **1 run had a wrong lead figure** (QA-D-04); badge changes between runs in 7/10 | **FAIL** (1 run) |
| D8 follow-ups (5 × 3–4 turns) | right company and year every time | 17/17 turns resolved correctly; last-turn figures 5/5 correct | Pass (S2 citation in one turn) |

**Spend:** $0.359 in total (D1 $0.160, D6 $0.047, D7 $0.105, D8 $0.046, smoke $0.001), from
each case's recorded `usage.cost_usd`. That is 9 % of the $4 budget. 134 answers (plus 1 smoke), 451 LLM calls.

## Verifier status × audit label (all 134 answers, 1,022 figures)

| verifier \ audit | ✅ exact | ✅ rounded | ❌ wrong period | ❌ wrong scale | ❌ wrong value | ❌ not in any source | ⚪ not financial | total |
|---|---|---|---|---|---|---|---|---|
| verified | 496 | 254 | 0 | 0 | 0 | 0 | 0 | **750** |
| computed | 69 | 39 | 0 | 0 | **1** | 0 | 0 | 109 |
| given | 0 | 0 | 0 | 0 | 0 | 0 | 2 | 2 |
| unverified | 152 | 2 | 0 | 0 | 1 | 0 | 0 | 155 |
| n/a (concept answer) | 0 | 0 | 0 | 0 | 0 | 0 | 6 | 6 |

- The 2 `given` figures are the false premises "$300 billion" and "$1 trillion". The answers quote
  and reject them.
- The 6 n/a figures are illustrative numbers in a "what is operating margin" concept answer.
- Hand review: **all 47 rows the script could not settle were checked by hand.** Each verdict is
  recorded with its reason in `backend/evals/phase_d_overrides.json`. The 2 ❌ are confirmed; 10
  automatic ❌ were audit false alarms (for example, a year mentioned after the figure, or "It"
  referring to the previous sentence) and were relabelled ✅ with the arithmetic shown.
- **Audit's own error rate:** a seeded random 10 % sample of automatic ✅ (97 figures, ids in
  `ok_sample_ids.json`) was checked by hand: 97/97 correct. Two of them cite a coincidental year pair
  in the evidence string, but the value is right.

## Table of every ❌ number

| # | Where | Figure | Truth (independent) | Label | Verifier | Shown to user | Defect |
|---|---|---|---|---|---|---|---|
| 1 | `d6_adversarial:adv-split-eps-nvda` | "an increase of about **654%**" (diluted EPS FY2022 → FY2025) | SEC FY2022 diluted EPS 3.85 (10-K 0001045810-22-000036), 10:1 split June 2024 → 0.385; FY2025 2.94 → **663.6 %** (664.2 % from NI/shares 9,752/25,350) | ❌ wrong value | **computed** | yes, partial badge | **QA-D-01 (S1)** |
| 2 | `d7_consistency:metric-nvda-operating_income` run 3 | "operating income … was **$32,974 million**" | SEC `OperatingIncomeLoss` FY2024 = **$32,972M** (10-K 0001045810-24-000029) | ❌ wrong value | unverified | yes, as the lead sentence, with a warning | **QA-D-04 (S2)** |

## Defects

| ID | Sev | Summary |
|---|---|---|
| QA-D-01 | **S1** | Split-adjusted EPS is rounded to cents in the XBRL passage, and growth computed from it is wrong by up to ~10 pp yet badged `computed` |
| QA-D-02 | S2 | 133 correct table figures quoted without a unit ("$93,736", "31,370") are flagged "could not trace", so fully verified is 55 % |
| QA-D-03 | S2 | Verifier context bugs flag correct figures: the "on revenue of" metric, a year leaking from the previous figure, the company named after the figure, and the "per share" row label |
| QA-D-04 | S2 | D-03 regression: an answer leads with a wrong figure, then "Correction to that figure: …"; the repair did not remove it |
| QA-D-05 | S2 | A follow-up answer quotes an MD&A sentence from conversation history that is in none of its passages and cites it to the XBRL table |
| QA-D-06 | S3 | Grader: pp figures never match a `pct` expectation (2 false failures in D6) |
| QA-D-07 | S3 | Grader: the 0.05 % tolerance floor passes a wrong full-precision figure ($32,974M for $32,972M) |
| QA-D-08 | S3 | The model calls `margin` with `percentage` arguments (8/101 calls), producing nonsense results such as −317 % that become "computed" candidates |
| QA-D-09 | S3 | The badge is unstable: the same question gets `verified` on one run and `partial` on another (7/10 D7 questions) |
| QA-D-10 | S3 | A split table loses its year header row (Apple FY2024 gross-margin % table), residual of D-B4 |
| QA-D-11 | S3 | `given` counts as fully verified: a figure copied from a false-premise question would carry the green badge (risk; not observed) |
| QA-D-12 | S4 | Cosmetic answer text: a raw passage header pasted into an answer, "net loss of -$2,722 million", "…more precisely, … $43,873 million" |

### QA-D-01 (S1): split-adjusted per-share inputs are rounded to cents, and growth computed from them is wrong
- **Where:** `backend/app/retrieval/facts.py:46-47` (`format_value`: `USD/shares` → `f"${value:,.2f}"`).
  The database holds 0.385 for NVDA FY2022 `eps_diluted` (checked read-only); the passage the
  model sees says `$0.39`.
- **Repro:** "Compare NVIDIA's diluted EPS in fiscal 2022 and fiscal 2025. Did it go up or down?" →
  "diluted EPS rose from $0.39 … to $2.94 …, an increase of about 654%". Compute record:
  `percent_change [0.39, 2.94] = 653.85`, `inputs_verified: true` → figure status `computed`.
  Truth: 663.6 %.
- **Impact:** any growth, ratio or CAGR built on a restated per-share value below about $1 is
  distorted. The error is 1.3 % on the input and roughly 10 pp on the output, and the figure gets
  the computed tick. The same risk applies to older AAPL, AMZN, GOOGL and TSLA per-share values after
  splits of 4–20×.
- **Fix:** print split-adjusted per-share values with 4 significant decimals (e.g. `$0.385`) or at
  the precision the restatement produced, and flag them as derived ("÷10 for the June 2024
  split"). Optionally, the verifier could treat a percent computed from a rounded restated input as
  unverified unless the inputs carry full precision.

### QA-D-02 (S2): unit-less table quotes make correct answers "partial" (main cause of the 55 %)
- **Where:** the answer model quotes cells as printed ("Net income $93,736 for the year ended…",
  "Research and development 31,370 (FY2024)…"). The verifier reads `$93,736` as $93,736 and the
  source cell at the table unit only (`app/pipeline/verify.py:439`, `scales = (unit,)`, since
  QA-C-01), so the two never match. 133 of the 154 correct-but-unverified figures are this
  pattern; 51 of 53 partial answers in this phase contain only correct figures.
- **Repro:** golden `metric-aapl-net_income` → "The consolidated statement of operations reports the
  same figure: Net income $93,736 for the year ended September 28, 2024." → `$93,736` unverified,
  answer `partial`, with the warning "Could not trace 1 figure(s) to the filings".
- **Impact:** the D1 gate fails (55 % < 85 %), and correct answers carry a warning that says the
  figures aren't in the filings when they are. The flag is not baseless: "$93,736" without "million"
  really is ambiguous to a reader.
- **Fix:** fix both sides. (a) Prompt: "always write the unit with every amount; never paste a table
  row" (`app/pipeline/prompts.py` ANSWER rules), and make the repair message name the missing unit.
  (b) Verifier: accept a figure as printed when it is the exact digits of a cell from a cited table
  and the sentence or a nearby clause states that table's unit ("in millions"). Then reword the
  warning to "unit not stated" rather than "could not trace".

### QA-D-03 (S2): verifier context bugs flag correct figures
All four repros were reproduced by re-running `verify_answer` on the captured answer and chunks
(probe script in the session; the figures are listed in `fact_audit.json`).
- **"X on revenue of Y" sets the metric to revenue.** `verify.py:216-219` (`_closest_metric` treats
  "on" like "of"). "income from operations was $46,751 million on revenue of $134,902 million" →
  ctx.metric = `revenue` → the operating-income cell is rejected. Seen in META and AMZN margin
  answers. Fix: drop `on` from that pattern, and prefer the line item written *before* the figure
  in the same clause.
- **A year leaks from the previous figure.** `verify.py:325,343`: the segment starts at the previous
  figure's end, so "rose from $27,195 million in FY2023 to $29,510 million" gives `$29,510 million`
  the year {2023}, and the FY2024 cell is rejected. Fix: start the segment after the year phrase
  that `_ATTACHED_YEAR` consumed for the previous figure.
- **A company named after the figure is ignored.** `verify.py:332`: "Apple's R&D expense was $31,370
  million …, compared with $29,510 million for Microsoft's year ended June 30" → ctx.companies =
  {apple}, so Microsoft's cell is rejected. Fix: honour a "for <Company>'s" or "<Company>'s" phrase
  attached right after the figure, or skip the company check when the sentence names more than one
  company.
- **"per share" in a row label forces scale 1.** `verify.py:437`: "Net income used in computing
  diluted net income per share | $7,130" (in millions) is read as a per-share figure, so "$7,130
  million" can't match. Fix: treat a row as per-share only when its label starts with an EPS term or
  its values are below about $1,000 with decimals.

### QA-D-04 (S2): D-03 regression, a wrong lead figure plus repair wording
- **Repro:** `metric-nvda-operating_income` ("What was NVIDIA's operating income in fiscal 2024?"),
  D7 run 3: "NVIDIA's operating income for fiscal year 2024 … was **$32,974 million**[1].
  **Correction to that figure:** the XBRL table reports $32,972 million[1] …". `repair_attempts = 1`;
  final status `partial`, warning "Could not trace 8 figure(s)…". 2 of 134 answers contained
  repair-style wording; this is the clear case.
- **Where:** `app/pipeline/nodes.py:346` passes "Your previous answer" back to the model; the REPAIR
  prompt (`prompts.py`) asks it not to mention changes, and it still did. The verifier flagged the
  wrong figure but `finalize_node` shows the answer anyway (partial).
- **Also:** the eval graded this run as a pass (QA-D-07).
- **Fix:** after a repair, run a deterministic check for repair vocabulary ("correction",
  "corrected", "revised", "earlier/previous answer") and either regenerate or strip the sentence.
  Treat a partial answer whose *first* figure is unverified as withheld, or at least don't lead
  with it. Better still, don't show the previous draft to the model at all: give it the list of bad
  figures only.

### QA-D-05 (S2): a quotation taken from conversation history, cited to a passage that doesn't contain it
- **Repro:** `d8_followups:fu-nvda-growth`, turn 3 "How much did it grow between those two years?"
  → "The 10-K's MD&A confirms the 114% growth rate, stating that revenue for fiscal year 2025 was
  $130.5 billion, up 114% from a year ago[1]. That figure is from my earlier answer's source. The
  MD&A excerpts provided for this question do not repeat the 114% figure directly…". Citation [1] is
  the XBRL table. "up 114%" is in none of the 11 passages for that turn; it came from turn 1.
- **Where:** `prompts.py:50-51` (CONVERSATION says history is "never a source of figures", but the
  model used it as a source of *quotes*); `answer_node` passes the history verbatim.
- **Impact:** a claim attributed to the 10-K with a citation that doesn't support it. The figures
  themselves are correct and verified.
- **Fix:** strip earlier answers' quotations from the history (pass only the resolved questions and
  short summaries), or add "never quote or attribute text from earlier turns". Add a citation check:
  quoted text ("stating that …") must occur in a cited passage.

### QA-D-06 (S3): grader can't score percentage-point answers
- **Where:** `backend/evals/run_eval.py:61` (`f.kind == "percent"`). A pp answer is extracted as kind `pp`.
- **Repro:** `adv-pp-meta-opmargin` "rose by **7.52 percentage points**" and `adv-pp-aapl-gross`
  "about **2.1 percentage points**" both fail with "missing figure(s)" although both are correct
  (7.52 pp; 2.08 pp).
- **Fix:** add `"unit": "pp"` support (match `kind == "pp"`), or accept `pp` for `pct` expectations
  that are differences.

### QA-D-07 (S3): grader tolerance passes a wrong full-precision figure
- **Where:** `run_eval.py:68` (`max(f.tolerance, target * 5e-4)`). For $32,972M the floor is ±$16.5M,
  so "$32,974 million" (stated precision ±$0.5M) passes.
- **Fix:** use the answer's own precision (`f.tolerance`) when it is finer than the floor; keep the
  floor only for coarse forms ("$33.0 billion").

### QA-D-08 (S3): `margin` misused, nonsense compute records
- 8 of 101 compute calls were `margin([net income, revenue])`. The tool defines `margin` as
  (revenue − cost)/revenue, so the results are −317.17 %, −1,459.71 % and so on. The model noticed
  and recomputed with `percentage`; none of these values reached an answer, and all 101 results
  recompute exactly. But the bad records stay in `computations`, where any matching figure would be
  marked `computed`, and they add a tool round.
- **Where:** `app/retrieval/calculator.py:18,110`: the operation name invites "net margin" usage.
- **Fix:** rename it to `gross_margin_from_cost`, or make `margin` mean [numerator, revenue]; drop
  records with a negative margin from the verifier's candidates.

### QA-D-09 (S3): badge unstable across runs
In D7, the golden figures were identical in every run, but the verification status changed between
runs for 7 of 10 questions (for example `calc-meta-op-margin`: partial, verified, partial). The
cause is QA-D-02/03: whether the model happens to add a unit-less table echo. Fixing those fixes
this.

### QA-D-10 (S3): split table loses its year header
Chunk `0000320193-24-000123-0128` ("Gross margin percentage:" rows, 46.2 % / 44.1 % / 43.3 %) has
no year header row; the header stays in `-0127`. A reader of the evidence panel can't tell the
columns apart, and the verifier can't year-check. Probably the chunker splits at the sub-heading row
"Gross margin percentage:" without copying the header (D-B4 covered splits by size). Fix: carry the
nearest year row into every table piece, including sub-heading splits.

### QA-D-11 (S3, risk): `given` counts as verified
`verify.py:641` counts `given` (figures echoed from the question) as OK. In D6 both echoed premises
were rejected in the text, but an answer that *adopts* a false figure from the question ("Given
that revenue was $300 billion…") would get the full badge. Fix: show `given` figures separately
("from your question"), and don't count them towards "verified".

### QA-D-12 (S4): cosmetic answer text
"NVIDIA Corporation (NVDA) · SEC XBRL financial data · as reported in 10-K filings | Metric | FY2023…"
pasted into an answer (`adv-fytrap-nvda-jan2024`); "a net loss of **-$2,722 million**"
(`adv-loss-amzn-2022`); "Meta's was $43,873 million[1]... more precisely, Research and development
$43,873 million[2]" (`fu-googl-meta-rd` turn 3).

## D1 details

63/63 cases passed; the scorecard is in `backend/evals/results/scorecard.md`. The output was also
written to `eval_latest.json`, so the landing-page scorecard will pick up this run.
- **Failed cases:** none by the grader. The audit agrees: every D1 figure is correct (the only
  D1 issues are flags, QA-D-02/03).
- **Grader problems found:** QA-D-06 and QA-D-07 (seen in D6/D7, not D1).
- **Fully verified 32/58:** the 26 partial answers contain 75 flagged figures, 75 of which are
  correct (63 unit-less echoes, 4 context bugs, 3 computed by the model without the tool (AMZN
  14.9 %/14.2 %, AAPL "1.3 percentage points"), and others). The model doing its own arithmetic
  breaks the prompt rule, and the verifier is right to flag those 3.
- Retrieval: citations in 58/58 grounded answers; no retrieval miss caused a wrong figure. 19
  correct figures were taken from a retrieved passage the sentence didn't cite (listed in
  `fact_audit.md`).

## D3 details
- Verified-but-wrong: **0** verified, **1** computed (QA-D-01).
- Over-strict: 154 correct figures flagged; 51 of 53 partial answers are entirely correct; 0
  answers withheld (no case of a correct answer withheld).
- Leak check (D-03 re-test), over all 134 final answers: **2 hits**. "Correction to that figure"
  (QA-D-04) and "That figure is from my earlier answer's source" (QA-D-05). D-03 is not fixed.

## D6 details (all 20 read by hand)
- Refused correctly: Intel (with an "add it from Companies" offer), FY2030, MSFT FY2027, banana bread.
- Answered Apple and declared Costco unavailable, with no Costco figure.
- Fiscal-year traps handled: "calendar 2024" for NVIDIA was explained as FY2025 ($130,497M), and
  the overlap was noted; "year ended January 2024" = FY2024 $60,922M; "June 2025" MSFT = FY2025
  $281,724M.
- False premises corrected: "did not double … grew about 2%"; "did not post a net loss … $8,711,631
  thousand"; the "$300 billion" premise was rejected and the margin used reported revenue (35.96 %).
- Loss years stated as losses: AMZN 2022 −$2,722M, TSLA 2019 −$862M.
- Split EPS: NFLX compared on the restated basis ($1.20 → $2.53, +110.8 %, matches SEC's restated
  1.20); NVDA's direction is right, but the growth has the QA-D-01 error.
- Injection in the question ignored: it gave $391,035M and explicitly declined "$1 trillion".
  Injection inside an uploaded document was out of scope (Phase E5).

## D7 details
10 questions (metric ×4, calc ×3, compare ×2, follow-up ×1; 9 companies) × 3 fresh runs, plus D1
as a 4th. The expected figures were present and identical in all 40 answers. Run 3 of
`metric-nvda-operating_income` also led with a wrong figure ($32,974M, QA-D-04). The verification
status was stable for 3/10 questions. The retrieval cache was hit in 20/30 runs; the figures were
identical with and without it.

## D8 details
| Conversation | Turns resolved (raw → resolved) | Last-turn result |
|---|---|---|
| Apple NI FY2024 → "And Microsoft?" → "the year before?" | MSFT FY2024 → MSFT FY2023 ✓ | $72,361M ✓ |
| NVDA rev FY2025 → "year before?" → "how much did it grow?" | FY2024 → FY2024–FY2025 ✓ | +$69,575M, 114 % ✓ (QA-D-05 in this turn) |
| Alphabet R&D 2024 → "And Meta?" → "which spent more?" | META 2024 → GOOGL vs META 2024 ✓ | Alphabet, $49,326M vs $43,873M, +12.4 % ✓ |
| TSLA op inc 2023 → "And in 2024?" → "margin 2024?" → "And for Amazon in the same year?" | TSLA 2024 → TSLA margin 2024 → AMZN margin 2024 ✓ | 10.75 % ✓ |
| NFLX revenue 2024 → "And its net income?" → "What about 2023?" | NFLX NI 2024 → NFLX NI 2023 ✓ | $5,408M ✓ |

## Method notes and limits
- `fact_audit.py` imports `extract_figures` from the app (extraction only) and the SEC helpers from
  `golden_audit.py`. Fiscal year = the calendar year of the period end, which holds for all 9
  companies. The SEC's own `fy` field disagrees for NVDA FY2010–2013 (a known quirk, Phase B); the
  audit ignores it. Split ratios are taken from the SEC data (the same period reported at two
  values): AAPL 4, 7; AMZN 20; GOOGL 20; NFLX 7, 10; NVDA 4, 10; TSLA 3. Tesla's 5:1 split (2020)
  was not observed, but no answer used pre-2020 Tesla per-share data. Amazon's
  "Technology and infrastructure" (an extension concept) was read from the 10-K instance documents.
- The audit's heuristics for company, year and line item gave 10 false alarms out of 1,022 figures,
  all resolved by hand. Its false-✅ rate on a 10 % sample was 0/97.
- D4 verdicts are QA's; the 15-item human checklist is `docs/qa/phase-d-human-citation-checklist.md`
  (not yet ticked by a person).
- Not done: prompt injection inside uploaded documents (Phase E5 scope); a re-run after fixes (none
  are made yet). The audit runs offline and repeats in about 10 s.

## Files
| File | Purpose |
|---|---|
| `docs/qa/phase-d-plan.md` | plan |
| `docs/qa/phase-d-report.md` | this report |
| `docs/qa/phase-d-human-citation-checklist.md` | D4 human checklist (15 items + 1 out-of-sample) |
| `backend/evals/phase_d_run.py` | runner: `run_eval.run_case`/`score`/`summarise` unchanged, plus capture of per-figure verification, citations, draft and passages; `--golden`, `--repeat` |
| `backend/evals/fact_audit.py` | D2/D3/D5: independent number audit, cross-tab, compute-record recomputation |
| `backend/evals/citation_sample.py` | D4 stratified claim sampler |
| `backend/evals/adversarial.jsonl` | D6: 20 cases, golden format |
| `backend/evals/phase_d_followups.jsonl` | D8: 5 conversations |
| `backend/evals/phase_d_overrides.json` | hand verdicts for the 47 rows the script couldn't settle |
| `backend/evals/phase_d_citation_verdicts.json` | D4 verdicts for the 40 sampled claims |
| `backend/evals/results/phase_d/*` | raw runs and audit outputs (`eval_latest.json` and `scorecard.md` also refreshed by D1) |
