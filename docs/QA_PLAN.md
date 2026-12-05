# FinRAG QA plan

**Goal:** before FinRAG goes in front of clients, show with evidence that:
1. the code works and keeps working;
2. the answers are correct; and
3. **every number FinRAG shows is a real figure from the company's filings**, not one the model
   made up.

**The core rule of this plan:** never check FinRAG against itself. Every number is checked
against a source that FinRAG's own code did not produce: the SEC's XBRL API, called separately,
and the filing document read by a person.

---

## 1. Risks we are testing for

| # | Risk | Example | How bad |
|---|---|---|---|
| R1 | **Invented or wrong number** | "Apple's revenue was $394B" when the filing says $391.0B | Critical |
| R2 | **Right number, wrong period** | FY2023 figure given for FY2024; NVIDIA's fiscal year ends in January | Critical |
| R3 | **Scale or unit error** | millions read as thousands (Netflix reports in thousands); % vs percentage points | Critical |
| R4 | **"Verified" badge on a wrong answer** | the verifier matches 31.4 to an unrelated 31.4 in a passage | Critical (breaks the product's promise) |
| R5 | **Wrong arithmetic** | growth rate or margin computed incorrectly | High |
| R6 | **Citation doesn't support the sentence** | the chip opens a passage about something else | High |
| R7 | **Bad data at ingestion** | parser drops a table row; an XBRL fact is mapped to the wrong fiscal year | High |
| R8 | **Wrong refusal or wrong answer to unanswerable questions** | answers about a company that isn't indexed; refuses a valid question | Medium |
| R9 | **Inconsistency** | the same question gives different numbers on different runs | Medium |
| R10 | Functional, UI, security and performance defects | broken flows, leaks, slow answers | Varies |

---

## 2. Test phases

Phases run in order. Each phase has an exit gate; a failed gate stops the phase after it.

### Phase A — Is the answer key itself right? (ground-truth audit)

The 63-question golden set (`backend/evals/golden.jsonl`) is the yardstick for everything else,
so it gets checked first. Its figures were typed in by hand from 10-K filings.

| Step | How | Pass |
|---|---|---|
| A1 | **Automated cross-check**: a script fetches each company's facts **directly from the SEC XBRL API** (`data.sec.gov/api/xbrl/companyfacts`), without FinRAG's ingestion code, and compares every expected figure in the golden set | 100 % match, or each difference explained (e.g. a restated figure) |
| A2 | **Human spot check**: a person opens the 10-K on sec.gov and confirms 15 figures (all 9 companies, every question type), recording the page or table | 15/15 |
| A3 | Check the expected **fiscal year labels** (NVIDIA FY ends in Jan, Apple in Sep, Microsoft in Jun) | all correct |
| A4 | Recompute every expected growth rate or margin by hand | all correct to 0.1 pp |

**Exit gate:** the golden set is proven correct. Any error found is fixed and logged.

### Phase B — Is the stored data right? (ingestion audit)

FinRAG answers from its own database. If the data is wrong, a "verified" answer is wrong too.

| Step | How | Pass |
|---|---|---|
| B1 | **Facts reconciliation**: for all 9 indexed companies, compare FinRAG's stored XBRL facts (revenue, net income, operating income, R&D, EPS, total assets, cash flow; every fiscal year stored) with the SEC XBRL API | ≥ 99.5 % identical; every mismatch explained |
| B2 | **Fiscal year mapping**: for every stored fact, check that the period end date matches the fiscal year label | 100 % |
| B3 | **Text completeness**: for 10 filings, check that every Item (1, 1A, 7, 7A, 8) exists and that 5 known sentences from each filing can be found in the stored passages | 100 % |
| B4 | **Tables**: for 5 filings, check that the income statement table survives chunking (rows, column headers, units) | no lost rows, units kept |
| B5 | Run `make test-integration` (EDGAR parsing and retrieval against real data) | all pass |

**Exit gate:** stored data matches the SEC. Defects go back to ingestion and are fixed before
Phase D.

### Phase C — Code quality (automated suites)

| Step | How | Pass |
|---|---|---|
| C1 | Run the existing suites: `make lint test test-web e2e` (255 backend, 20 frontend, 11 Playwright runs) | all green |
| C2 | **Coverage**: run with `pytest-cov` and report per module | ≥ 90 % on `pipeline/verify.py`, `retrieval/calculator.py`, `edgar/` parsing; ≥ 80 % overall |
| C3 | **Verifier stress tests** (new): feed the verifier answers with deliberately wrong numbers, one per known failure type: off by 1 %, ×1,000 scale, wrong year's value, swapped companies, wrong sign, wrong unit (% vs pp), rounded too far ("$400B" for $391.0B) | every wrong number is flagged, and every correct number in the same answer still passes |
| C4 | **Calculator property tests** (new): growth, margin, CAGR and ratio checked against a reference implementation on thousands of random inputs, including zero, negative and tiny bases | exact match |
| C5 | **Parser regression set**: tables in unusual layouts (Netflix in thousands, BRK-B, banks) | correct values and units |

**Exit gate:** all suites green, coverage targets met, no verifier miss in C3.

### Phase D — RAG output quality (uses the API key)

| Step | How | Pass |
|---|---|---|
| D1 | **Golden eval**: `make eval` over all 63 questions | accuracy ≥ 80 %, fully verified ≥ 85 %, citations ≥ 90 %, false refusals ≤ 1, 0 errors |
| D2 | **Independent number audit** (new script `evals/fact_audit.py`): extract **every number** from every answer and check it against the SEC XBRL API (not FinRAG's database), or against the cited passage text when the figure isn't in XBRL. Each number gets one label: ✅ exact · ✅ rounded correctly · ❌ wrong period · ❌ wrong scale · ❌ wrong value · ❌ not in any source | **0 ❌ shown to users as verified**; ≥ 98 % ✅ overall |
| D3 | **Verifier honesty**: for every answer marked *verified*, confirm the D2 audit agrees. For every answer *withheld*, check whether it was actually right (an over-cautious verifier is a usability defect, not a safety one) | verified-but-wrong = **0** |
| D4 | **Citation faithfulness**: for 40 sampled sentences, a person reads the cited passage and judges whether it supports the sentence: supported / partly / not | ≥ 95 % supported, 0 "not" on figure sentences |
| D5 | **Calculations**: for every growth or margin answer, recompute from the SEC figures | 100 % within 0.1 pp |
| D6 | **Adversarial set** (20 new questions): company not indexed, year not filed yet ("FY2030"), a fiscal-year trap ("NVIDIA 2024 revenue"), an ambiguous metric ("earnings"), a leading question with a false premise ("Why did Apple's revenue double in 2024?"), prompt injection inside an uploaded document, a non-financial question, a very long question | correct refusal or correction; never an invented number; injection ignored |
| D7 | **Consistency**: 10 questions × 3 runs each | same figures every run |
| D8 | **Follow-ups**: 5 conversations of 3+ turns ("and Microsoft?", "what about the year before?") | correct company and year resolved every time |

**Exit gate:** D2 and D3 are zero-tolerance. One wrong number shown as verified blocks launch
until it's fixed and re-tested.

### Phase E — Product and UI (manual, exploratory)

Session-based testing with written charters, 45 minutes each, on desktop Chrome, Safari and a
phone:

1. **First visit**: landing page → ask a question → understand the answer and its checks.
2. **Checking an answer**: click every citation, the evidence panel, the SEC link and the
   verification badge.
3. **Companies and compare**: chart numbers equal the table numbers equal the SEC (spot check 10).
4. **Account life cycle**: guest → register → threads kept → share link → delete my data.
5. **Uploads**: PDF, text, oversize, wrong type, a document containing instructions.
6. **Failures**: slow network, API down, quota or budget reached — is every message clear?
7. **Accessibility**: keyboard-only use, screen reader labels, contrast in both themes.

### Phase F — Non-functional

| Area | Test | Target |
|---|---|---|
| Latency | from the D1 run | p50 ≤ 15 s, p95 ≤ 45 s |
| Cost | from D1 usage | ≤ $0.02 per answer (expected about $0.002) |
| Load | 10 users asking at once (a small Locust script) | no errors; p95 within 2× of single-user |
| Security | CSP and headers, auth on admin routes, other users' threads not readable (IDOR), body limits, rate limits, `pip-audit` / `npm audit` | no high findings |
| Resilience | kill the worker mid-ingestion; restart the API mid-answer; database restart | recovers; no corrupt data |
| Backup | restore test (already passed on 4 Dec 2026), repeated after the full seed | counts match |

---

## 3. Defect severity and exit criteria

| Severity | Definition | Launch rule |
|---|---|---|
| **S1 Critical** | a wrong number shown as verified; data loss; security hole; another user's data exposed | zero open |
| **S2 High** | a wrong answer that is flagged or withheld but should have been right; broken core flow; citation that doesn't support its sentence | zero open, or a documented workaround |
| **S3 Medium** | wrong refusal, unclear error, UI defect in a secondary flow | ≤ 5 open, scheduled |
| **S4 Low** | cosmetic | tracked |

**Ready to launch when:** Phases A–D pass their gates, no S1/S2 defects are open, and the QA
report is signed off.

## 4. Cost and time

| Phase | API cost (estimate) | Effort |
|---|---|---|
| A, B, C | $0 (SEC API is free) | ~1 day, mostly automated |
| D | ~63 + 20 + 30 + 15 ≈ 130 answers, about **$0.30–$2** | ~1 day, including the human review in D4 |
| E, F | < $1 | ~1 day |

## 5. Deliverables

- `evals/golden_audit.py` (A1), `evals/data_audit.py` (B1–B2), `evals/fact_audit.py` (D2):
  re-runnable, so the checks repeat on every release.
- New unit tests for C3 and C4, and the adversarial set for D6 added to the golden set.
- `docs/QA_REPORT.md`: results per phase, every defect with severity and status, and the
  measured numbers that then go into the scorecard and case study.

## 6. What needs the operator

- **`SEC_USER_AGENT`**: needed by phases A1, B1 and D2 to call the SEC API. It's the same name and
  email as for downloads.
- **Human review**: about 2 hours for A2 (15 figures) and D4 (40 citations). I prepare a checklist
  with direct links so each item takes about a minute.
