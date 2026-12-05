# QA defect log: fixes applied (5 December 2026)

Each defect from the phase reports, what changed, and the test that now guards it.
"Re-tested" means the fix was confirmed against real data or the original repro.

## Phase A: answer key (golden set)

| ID | Sev | Fix | Guard |
|---|---|---|---|
| PA-01 | S2 | `compare-rd-three` asks for "fiscal 2024" | `golden_audit.py`: 52/52 match |
| PA-02 | S3 | `run_eval.py` accepts a percentage at the precision the answer states (never looser than the case's tolerance; float epsilon) | `test_eval_scoring.py` |
| PA-03 | S3 | refusal case uses Costco (not in the seed list); demo recorder default changed to SBUX | n/a |
| PA-04 | S3 | `winner` / `others` fields: the first sentence must name the winner before the others | `run_eval.score_winner` |
| PA-05 | S4 | stricter keyword minimums for two narrative cases | n/a |

## Phase B: stored data

| ID | Sev | Fix | Guard |
|---|---|---|---|
| D-B1 | S1 | fiscal year = the period's calendar year + the company's labelling offset (majority over its own 10-Ks), never a comparative's `fy` | `TestFiscalYearRegressions`; **re-tested**: `data_audit.py` B1 0 unexplained, B2 2,505/2,505 |
| D-B2 | S1 | same fix (NVIDIA's wrong `fy` in old filings is outvoted) | as above |
| D-B3 | S1 | only full-year durations define fiscal year ends; balance-sheet values count only when dated at one | `test_quarter_end_balance_is_not_a_year_end_balance` |
| D-B4 | S2 | chunker treats year/date rows as headers, so every piece of a split table keeps them; all 27 filings re-indexed | `test_split_table_pieces_keep_the_year_header_row` (fails without the fix) |
| D-B5 | S4 | `evals/data_audit.py` is re-runnable (`--only b1,b2`) | n/a |

## Phase C: code

| ID | Sev | Fix | Guard |
|---|---|---|---|
| QA-C-01/02 | S1 | verifier reads source figures in their table's unit or stated scale; compute inputs are traced to sources to fix the result's scale | `test_verify_adversarial.py` (scale cases) |
| QA-C-03 | S1 | context checks: company, fiscal year (column) and line item must agree when the answer states them | wrong-year / swapped-company / coincidental cases + `CONTEXT_OK` legit wording |
| QA-C-04 | S1 | a source number is a percentage only when written as one (cell, column header or row label) | coincidental note/date/EPS cases |
| QA-C-05/08/09 | S1/S2 | "percentage points", "pp" and "bps" are their own kind; pp matches only a difference of percentages | pp cases |
| QA-C-06/07 | S1 | ASCII minus extracted; sign cues ("loss", "fell", "declined" …) must agree with the source sign | sign cases |
| QA-C-10 | S3 | amounts too coarse to check (tolerance > 5 %) are never verified | `over_rounded_0.4T` |
| QA-C-11 | S4 | calculator raises instead of returning `inf` | `test_overflow_raises_instead_of_returning_inf` |
| QA-C-12 | S3 | new `cagr` operation [start, end, years]; the years operand needs no source | `test_cagr`, `test_cagr_result_is_computed…` |
| QA-C-13 | S4 | a value without a label is a tool error | `test_run_compute_tool_reports_missing_label_as_error` |
| QA-C-14 | S3 | unit hints without brackets ("In thousands") detected | `test_unit_hint_without_parentheses` |
| QA-C-15 | S4 | open (cosmetic table title) | n/a |

## Phase E: product

| ID | Sev | Fix | Guard |
|---|---|---|---|
| D-01 | S2 | covered by the verifier rewrite (line item must match: "Automotive revenue" can't match capex) | QA-C-03 tests |
| D-02 / D-05 | S2 | per-share figures and share counts restated to today's share basis using the overlap between consecutive 10-Ks; labelled "(split-adjusted)" | `test_per_share_figures_restated_for_stock_splits`; **re-tested**: NVDA FY2024 $1.19, NFLX 2024 $1.98, AAPL 2015 $2.31; audit: 142 split-adjusted, 0 unexplained |
| D-03 | S2 | repair prompt: write afresh, never mention a previous draft or corrections | Phase D re-test |
| D-04 | S2 | copy corrected everywhere (landing scorecard, README, case study, terms): unchecked figures are flagged; only an answer with none checked is withheld. The over-strict "not found" comes from the old verifier | Phase D re-test |
| D-06 | S2 | composer keeps the question and shows "You're offline" | manual |
| D-07 | S2 | error boundary around routes and the page outlet: "couldn't load" + Reload, auto-reload when back online | manual |
| D-09 | S3 | uploads' section fallback is "Document", not "10-K" | n/a |
| D-12 | S3 | composer limited to 4,000 characters (the API limit), counter near the limit | n/a |
| D-14 | S3 | `--fg-subtle` darkened: light #646c7e (≥4.74:1), dark #878fa0 (≥4.65:1) | n/a |
| D-15 | S3 | dialogs return focus to the element that opened them | n/a |
| D-08, D-10, D-11, D-13, D-16…D-21 | S3/S4 | open, scheduled (see phase-e-report.md) | n/a |

## Phase F: non-functional and security

| ID | Sev | Fix | Guard |
|---|---|---|---|
| F-01 | S2 | when `ADMIN_EMAILS` is set, only listed emails become admins; the first-account rule applies only when it's empty. Production logs a warning when it's empty | `test_admin_emails_list_is_authoritative`, `test_weak_secret_and_missing_admins_in_production` |
| F-02 | S2 | image default `FORWARDED_ALLOW_IPS=127.0.0.1` (Render blueprint and Fly docs set `*`, since their proxy is the only way in); per-IP daily cap on anonymous questions (`IP_ANONYMOUS_QUESTIONS_PER_DAY`, default 60) | `test_anonymous_daily_cap_per_ip_survives_cookie_reset`, `test_accounts_are_not_bound_by_the_visitor_ip_cap` |
| F-03 | S3 | sign-in and register throttled per IP (`IP_LOGINS_PER_MINUTE`, default 10) | `test_login_attempts_are_throttled` |
| F-04 | S3 | questions accepted but not yet stored hold a quota slot (per process, released when the answer ends, expire after 5 min) | `test_in_flight_questions_count_against_the_quota` |
| F-05 | S3 | partly: the per-IP daily cap bounds a cleared cookie. Open: lazy visitor rows and a purge of empty visitors | as F-02 |
| F-06 | S3 | open: job heartbeat | n/a |
| F-07 | S3 | `SECRET_KEY` with fewer than 12 distinct characters is refused in production | `test_weak_secret_and_missing_admins_in_production` |
| F-08 | S3 | open: server-side session revocation | n/a |
| F-09 | S3 | open: short HTML uploads | n/a |
| F-10 | S3 | `react-router-dom` ^7.18.5; `npm audit --omit=dev`: 0 vulnerabilities | tsc, vitest, build |
| F-11 | S4 | `/ready` returns `database: "unavailable"` (details only in the log); a database outage is 503 `service_unavailable`, not 500; 5 s connect timeout | `test_ready_reports_database_down`, `test_database_outage_is_503_not_500` |
| F-12 | S4 | graceful shutdown 60 s | n/a |
| F-13 | S4 | "today's 1 question" | asserted in the F-04 test |

## Phase D: answers and per-number facts

| ID | Sev | Fix | Guard |
|---|---|---|---|
| QA-D-01 | S1 | XBRL passage keeps per-share precision ($0.385, not $0.39); a computation whose inputs were rounded from more precise source values is checked against the result from those values and loses `computed` if it moves; retrieval cache format bumped | `test_eps_keeps_sub_cent_precision`, `test_growth_computed_from_rounded_inputs_is_not_computed`; **re-tested**: "about 664%" |
| QA-D-02 | S2 | prompt: every amount carries its unit, no pasted rows. Verifier: a cell quoted as printed verifies when the answer states the table's unit nearby ("in millions", a caption, the same digits with a unit elsewhere); with no unit it stays unverified (QA-C-01 kept). Citation markers no longer split a number from its unit ("$96,995[2] million") | `test_cell_quoted_with_the_unit_stated_nearby` and the two negative tests; **re-tested**: fully verified 55 % → 88 % |
| QA-D-03 | S2 | "on revenue of" no longer sets the line item; a year or company attached to a figure no longer leaks into the next one; a year before "compared with" belongs to the earlier figure; "for 2024, 2023 and 2022" lists; company named after the figure; "per share" rows only when they hold per-share values. Source tables: "% of revenue" tables (100 % first row), "Percent of Net Sales:" sections, "(8)%" cells, "Year Ended December 31," header rows, spacer columns | `test_context_wording_that_used_to_be_rejected`, `test_context_checks_still_catch_wrong_figures` |
| QA-D-04 | S2 | repair never shows the model its draft (only the list of bad figures); self-correction wording ("correction", "I misstated", …) triggers a rewrite even when all figures check out | `test_self_correction_triggers_a_rewrite`, `test_repair_prompt_never_shows_the_draft`; **re-tested**: 0 leaks, NVDA case verified 3/3 |
| QA-D-05 | S2 | conversation history is for references only: never a source of figures or quotations, never "my earlier answer" | prompt; re-test D8 not re-run |
| QA-D-06 | S3 | grader accepts percentage points for a percentage expectation | `run_eval._figure_matches` |
| QA-D-07 | S3 | grader: no 0.05 % floor; a near-miss full-precision figure elsewhere in the answer fails the case | as above |
| QA-D-08 | S3 | `margin` with [profit, revenue] labels is a tool error that points to `percentage` | `test_margin_with_profit_and_revenue_is_a_tool_error` |
| QA-D-09 | S3 | improved by D-02/D-03 (D7 re-test 6/6 verified); not re-measured over all 10 questions | n/a |
| QA-D-10 | S3 | open: one Apple split table without its year row | n/a |
| QA-D-11 | S3 | a figure copied from the question neither earns nor costs the badge; only-given answers get no badge | `test_given_figures_do_not_earn_the_badge` |
| QA-D-12 | S4 | prompt: no pasted table rows or passage headers; losses written without a minus after "loss" | prompt |
| n/a | S4 | percentage points between two computed margins recognised as computed | `test_percentage_point_change_between_two_computed_margins` |
| n/a | S4 | calculator max/min return a numeric value (property test found a string input crash) | `test_run_compute_tool_never_raises_on_labelled_input` |

## Follow-up: the 18 open S3/S4 items

| ID | Sev | Fix | Guard |
|---|---|---|---|
| F-05 | S3 | a first request that fails (404, 422 …) leaves no visitor row; the worker deletes visitors that never saved anything after `VISITOR_RETENTION_DAYS` (30), hourly | `test_failed_first_request_creates_no_visitor`, `test_idle_visitors_are_purged` |
| F-06 | S3 | jobs carry a heartbeat (every 15 s while running, and on each progress report); a running job with no heartbeat for 2 minutes is reclaimed | `test_stale_job_is_reclaimed_after_missing_heartbeats` |
| F-08 | S3 | cookies carry a session version; signing out bumps it, so every cookie issued to that account before stops working (sign out everywhere). Visitor cookies keep their old form | `test_logout_revokes_earlier_cookies`, `test_visitor_cookie_from_before_versions_still_works` |
| F-09 | S3 | HTML uploads fall back to plain HTML text when the 10-K parser keeps nothing | `test_short_html_upload_is_indexed` |
| QA-C-15 | S4 | a unit line ("(Dollars in millions)") is never the table title | `test_unit_line_is_not_the_table_title` |
| D-08 | S3 | with documents attached, a planner "not a covered company" refusal becomes a search of those documents | planner rule |
| D-10 | S3 | evidence panel renders table passages as tables and XBRL sources as the facts table, with the cited cells highlighted | `sourceTable.test.ts` |
| D-11 | S3 | verified figures whose source isn't a citation link to that passage | frontend |
| D-13 | S3 | "Can't reach the server" states instead of Guest / sign-up / "0 companies" when the API is down | frontend |
| D-16 | S3 | prompt: "net income" is the attributable figure (as on the company page); a figure that includes noncontrolling interests must say so | prompt |
| D-17 | S4 | "Skip to content" and "Skip to answers" links | frontend |
| D-18 | S4 | titles cut at a word with "…" (80 characters); the full question is shown where it fits; "New thread" while answering | `test_first_turn_title_cut_at_a_word_with_ellipsis`, `threadTitle` |
| D-19 | S4 | a sentence repeated right after itself is dropped; prompt: causes only when a document states them, cited | `drop_repeated_sentences` |
| D-20 | S4 | the XBRL source links to the 10-K the latest figures come from | `filing_url` |
| D-21 | S4 | "Show trace" button's accessible name is its visible text | frontend |
| QA-D-09 | S3 | badge stability re-measured: same badge in all 3 runs for 9/10 questions (was 3/10), fully verified 26/30 (was 19/30); see phase-d-retest.md | `d7_retest2` |
| QA-D-10 | S3 | a table printed under another with the same columns and no year row inherits that year row; filings re-indexed | `test_continuation_table_inherits_the_year_header` |
| n/a | S4 | repair prompt: arithmetic the model did itself counts as unsupported, so it calls the calculator or drops it | prompt |
