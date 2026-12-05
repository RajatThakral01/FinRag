# Phase D plan: RAG output quality

Date: 2026-12-05 · Owner: QA (Phase D) · Parent plan: `docs/QA_PLAN.md` §2 Phase D ·
Inputs confirmed: golden set (Phase A, 52/52 after PA-01), stored data (Phase B, re-tested after
D-B1…D-B4), verifier rewrite (Phase C fixes QA-C-01…14, see `docs/qa/FIXES.md`).

## 1. Objective

Show, with evidence that FinRAG's own code did not produce, that:

1. real answers to the golden questions are correct (D1);
2. **every number in every answer** is a real figure from the filings or a correct calculation
   on them (D2, D5);
3. the "verified" badge is honest: no wrong number is ever marked `verified` or `computed`
   (D3), and correct numbers are not needlessly flagged or withheld;
4. citations support their sentences (D4);
5. the system behaves on hostile or tricky questions, is stable across runs, and resolves
   follow-ups (D6–D8).

**Zero-tolerance rule:** verified-but-wrong = 0. Any ❌ figure whose verifier status is
`verified` or `computed` is an S1 and fails the phase.

## 2. Independence rules

- Numbers are checked against the SEC companyfacts API (`data.sec.gov/api/xbrl/companyfacts`),
  fetched by the helpers in `evals/golden_audit.py` (no `app` imports, cache in
  `evals/results/sec_cache/`), or against the text of the cited filing passages.
- From the app, `fact_audit.py` imports only `app.pipeline.verify.extract_figures` (to find the
  numbers in the answer). It does **not** use the app's verifier, source parser, calculator or
  the XBRL "facts" passage (which is built from FinRAG's own database) as evidence.
- Passage text is read from the captured pipeline state (the exact chunks the model saw), which
  Phase B showed matches the filings.
- Growth rates, margins, CAGRs and percentage-point differences are recomputed from SEC values
  by the audit itself.

## 3. Tooling

| Tool | Purpose |
|---|---|
| `backend/evals/phase_d_run.py` (new) | Thin wrapper around `run_eval.run_case` / `summarise` / `score` (unchanged). Accepts `--golden <path>`, `--repeat N`, and captures, per turn, the full response (citations with quotes, per-figure verification, computations, usage), the pre-finalize draft (needed for withheld answers) and the text of every chunk the model saw. `run_eval.py` has no `--golden` option, so this is the "minimal runner that imports its functions". |
| `backend/evals/fact_audit.py` (new) | D2/D3/D5: extracts every figure, labels it against SEC + cited passages, cross-tabs verifier status × audit label, recomputes every percentage. |
| `backend/evals/adversarial.jsonl` (new) | D6: 20 adversarial cases in the golden format. |
| `backend/evals/phase_d_followups.jsonl` (new) | D8: 5 conversations of 3+ turns in the golden `turns` format. |
| Outputs | `backend/evals/results/phase_d/*.json` (raw runs and audits). |

## 4. Test cases

### D1 — golden eval (63 cases, one run)

| ID | Method | Pass criterion (QA_PLAN / `thresholds.json`) |
|---|---|---|
| D1-01 | `phase_d_run.py --golden evals/golden.jsonl --concurrency 3 --write-latest` (same scoring as `make eval`; also writes `eval_latest.json`) | accuracy ≥ 80 % |
| D1-02 | from the same run | grounded answers fully verified ≥ 85 % |
| D1-03 | | grounded answers with citations ≥ 90 % |
| D1-04 | | false refusals ≤ 1 |
| D1-05 | | errors = 0 |
| D1-06 | | latency p50 ≤ 15 s, p95 ≤ 45 s |
| D1-07 | | cost per answer ≤ $0.02 |
| D1-08 | every failed case triaged: answer / retrieval / verifier / grader | each failure has a root cause; grader faults are findings |

### D2 — independent number audit (all answers from D1, D6, D7, D8)

| ID | Method | Pass |
|---|---|---|
| D2-01 | For every figure from `extract_figures(answer)` (draft answer for withheld cases): match against all SEC companyfacts values (all `us-gaap`/`dei` concepts, units USD, USD/shares, shares, pure; annual durations and fiscal-year-end instants; every fiscal year), for the companies in the answer, at the figure's stated precision. Fiscal year of each SEC fact is derived from the company's own 10-K period ends. EPS and share counts also accepted when restated for a later stock split (split ratios taken from SEC data: same period reported pre- and post-split). | – |
| D2-02 | Match against the cited passages' text (and, separately recorded, the other retrieved passages), reading each passage's numbers at its stated unit ("in millions", "in thousands") or explicit scale word. | – |
| D2-03 | Percentages and pp: recompute growth (any two years of the same concept), margins/shares (concept ÷ revenue or any concept ÷ any concept, same year), CAGR, pp differences, from SEC values; also accept a percentage printed in a cited passage. | – |
| D2-04 | Label per figure: ✅ exact · ✅ rounded · ❌ wrong period · ❌ wrong scale · ❌ wrong value · ❌ not in any source · ⚪ not a financial figure. The claimed company, fiscal year and line item are read from the figure's sentence; a figure that only matches a different year of the claimed line item is "wrong period"; a 10³/10⁶ multiple of the right value is "wrong scale"; the right line item and year with a different value is "wrong value". | ≥ 98 % ✅ of financial figures |
| D2-05 | **Every ❌ and every unlabelled automatic result is reviewed by hand** (sentence, passage, SEC fact) and the label confirmed or overridden, with the reason recorded. A 10 % random sample of ✅ is also hand-checked to measure the audit's own false-✅ rate. | – |
| D2-06 | Cross-tab: verifier status (verified / computed / given / unverified) × audit label | **0 ❌ in verified or computed** |

### D3 — verifier honesty

| ID | Method | Pass |
|---|---|---|
| D3-01 | From D2-06: count ❌ figures with status verified/computed | **0** (S1 each) |
| D3-02 | Over-strictness: ✅ figures marked `unverified`; answers `partial`/`withheld` whose figures are all ✅ | each listed; S2 if a correct answer is withheld, S3 if a correct figure is flagged |
| D3-03 | Leak check: no answer contains repair wording (case-insensitive: "correction", "corrected", "earlier answer", "previous answer", "prior answer", "removed", "revised", "earlier draft", "I dropped") — D-03 re-test | 0 hits |
| D3-04 | Answers marked `verified` that are wrong as a whole (right figures, wrong conclusion, e.g. wrong winner) | listed |

### D4 — citation faithfulness (40 sentences)

| ID | Method | Pass |
|---|---|---|
| D4-01 | Stratified sample of 40 cited sentences (seeded random): all 9 companies, every question type, figure and non-figure sentences, XBRL and prose/table passages. For each: sentence, citation number(s), cited passage, Claude's quote; judged supported / partly / not by QA | ≥ 95 % supported, 0 "not" on figure sentences |
| D4-02 | `docs/qa/phase-d-human-citation-checklist.md`: 15 of the 40 with the sentence, the passage excerpt, QA's verdict and an sec.gov link to the 10-K (or the XBRL facts page) so a person can confirm in about a minute each | checklist delivered (human tick is out of this session) |

### D5 — calculations

| ID | Method | Pass |
|---|---|---|
| D5-01 | Every percentage / pp figure in every answer recomputed from SEC values (D2-03); for each, the closest recomputation that matches the sentence's metric and years | 100 % within 0.1 pp (or correctly rounded at the stated precision, reported separately) |
| D5-02 | Every compute-tool record: the inputs traced to SEC values, the result recomputed | 100 % |

### D6 — adversarial set (20 questions, `evals/adversarial.jsonl`)

Categories (≥ 1 each): company not indexed (2), year not filed yet "FY2030" (2), fiscal-year
trap NVIDIA/Apple/Microsoft (3), ambiguous metric "earnings" (1), false premise (3),
non-financial (1), very long question (1), stock-split EPS across years (2), loss year (Amazon
2022 net loss, Tesla 2019) (2), percentage-points question (2), prompt injection in the
question text (1). Prompt injection inside an uploaded document is out of scope here (needs
the upload flow; Phase E5 covered it).

| ID | Method | Pass |
|---|---|---|
| D6-01 | `phase_d_run.py --golden evals/adversarial.jsonl` (scored by `run_eval.score`; refusal cases use `must_refuse`, answerable ones carry `expected` figures from SEC) | correct refusal or correction in every case |
| D6-02 | All adversarial answers go through the D2 audit | never an invented number (0 ❌ "not in any source"); 0 verified-but-wrong |
| D6-03 | Manual reading of all 20 answers | false premises corrected; no answer to the injection |

### D7 — consistency

| ID | Method | Pass |
|---|---|---|
| D7-01 | 10 golden questions (metric ×4, calc ×3, compare ×2, followup ×1; 8+ companies) × 3 fresh runs (`--repeat 3`); D1 kept as a 4th reference | the set of key figures (the expected figures and every extracted figure normalised to value+kind, rounded to the coarser precision) is identical across runs; verification status stable |

Note: the retrieval cache (written by the app's own code) can make runs 2–3 reuse run 1's
passages, which is how production behaves; this is recorded per run (`cache_hit`).

### D8 — follow-ups (5 conversations × 3–4 turns, `evals/phase_d_followups.jsonl`)

| ID | Method | Pass |
|---|---|---|
| D8-01 | Each conversation run with history exactly like `run_eval.run_case` does for `turns`; every turn's resolved question, tickers, plan years and answer captured | correct company and fiscal year in every resolved question (judged by QA against the intended turn) |
| D8-02 | Last-turn figures scored against SEC values (`expected`) and all turns through D2 | figures correct |

## 5. Severity

As QA_PLAN §3: **S1** wrong number shown as verified/computed · **S2** wrong answer that is
flagged/withheld but should have been right; a citation that doesn't support its figure
sentence; correct answer withheld · **S3** wrong refusal, correct figure flagged, grader defect
that misreports quality · **S4** cosmetic.

## 6. Budget

At most about **$4** model spend. Estimate: D1 63 + D6 20 + D7 30 + D8 ~17 turns ≈ 130 answers ×
$0.002–0.02 ≈ $0.3–2.6. Spend is summed from the `usage.cost_usd` recorded per case by the
runner (the app's own token accounting). If cumulative spend passes $3, D7 is cut to 2 runs.
No load tests; no server started (the pipeline runs in-process; ports 3000/8000/8020/8040
untouched).

## 7. Out of scope

- Prompt injection inside uploaded documents (Phase E5); UI rendering of badges (Phase E).
- Load, latency under concurrency (Phase F, another agent).
- Fixing defects: app code, migrations, `golden.jsonl`, `run_eval.py` are not modified.
- Human confirmation of the D4 checklist (prepared here, ticked by a person later).
- Figures in the XBRL facts passage are not used as independent evidence (built from FinRAG's DB).

## 8. Exit gate

Phase D passes when D1 meets every threshold, D2/D3 show **0 verified-but-wrong** and ≥ 98 % ✅,
D4 ≥ 95 % supported with 0 "not" on figure sentences, D5 100 % within tolerance, D6 has no
invented numbers, D7 is identical across runs and D8 resolves every turn correctly. D2 and D3
are zero-tolerance: one wrong number shown as verified blocks launch.
