# Phase E report: product and UI (exploratory)

Date: 5 Dec 2026 (UTC 4 Dec) · Build: web on Vite dev server :3000, API 0.5.0 on :8000, Claude Haiku 5.5 ·
Plan: `docs/qa/phase-e-plan.md` · Raw evidence: `docs/qa/phase-e/*.json`, screenshots `docs/qa/phase-e/shots/`,
scripts `docs/qa/phase-e/scripts/` (run from `frontend/`, e.g. `node ../docs/qa/phase-e/scripts/e3_companies.mjs`).

## Verdict

**Not ready for client demos without fixes. Phase E gate: FAIL (0 S1, 7 S2 open).**

No figure I saw was wrong *and* shown as verified, and every headline figure I could check against my own knowledge of
the filings (pre-2026 periods) is right. All 9 companies' KPI cards, chart tooltips, the compare table and the facts API
agree with each other. The core flows (ask, cite, evidence, verify, register, share, delete) work in Chromium, WebKit
and on phone viewports, and deleting your data really kills share links.

But the trust layer has gaps a client will notice: the verifier credits figures to sources that don't contain them
(R4), EPS is shown across stock splits as if it were comparable (Netflix KPI shows EPS **down 87 %** when it rose
28 %), a first answer contained leaked "correction to my earlier answer" text, correct figures were flagged as
not found, and going offline silently eats the question or blanks the whole app.

## Scope, environment, budget

| Item | Value |
|---|---|
| Browsers | Chromium 1280×720 (main), WebKit desktop (Safari proxy), Pixel 7 (Chromium), iPhone 13 (WebKit) |
| Questions | **16 submissions, 15 answered by the model** (1 over-length was rejected before the model). Total model cost of the 15 answers ≈ **$0.032**. Log: `docs/qa/phase-e/questions.json`. Offline/API-down/mocked asks never reached the server. |
| Accounts | guest → `qa-phase-e-1-…@example.com` (became **admin**: it was the first account in the dev DB), `qa-phase-e-2-…@example.com` (member), plus 2 short-lived guests (WebKit, Pixel 7) |
| Not changed | no app code, config or DB edits; limits/budget were not forced. Quota/budget/rate-limit **UI** was checked by mocking the HTTP response in the browser (Playwright `route.fulfill`), not by touching the server. |

## Results per charter

| Charter | Result | Key evidence |
|---|---|---|
| E1 First visit | Pass with notes | `shots/e1-landing-{chr,wk,pixel7,iphone13}.png`, `shots/e1-app-home-*.png`; no horizontal overflow on phones; all landing links resolve (SEC/API docs 200); theme toggle persists across reload; no console errors |
| E2 Checking an answer | **Fail** (D-01, D-03, D-04, D-10, D-11) | `shots/e2a-q1-*`, `e2b-q1-*`, `e2b-q2-*`, `e2d-q1-*`, `e2e-q1-*` |
| E3 Companies & compare | **Fail** (D-02); 25 KPI + 50 tooltip + 30 table values all consistent | `shots/e3-company-*.png`, `e3-kpis-NFLX.png`, `e3-compare-*.png` |
| E4 Account life cycle | Pass | `shots/e4-*.png`, `e4-account.json`, `e4-delete.json` |
| E5 Uploads | Pass with defects (D-08, D-09) | `shots/e5-*.png`, `e5-uploads.json`, `e5-pdf-retry.json` |
| E6 Failures | **Fail** (D-06, D-07, D-12, D-13) | `shots/e6-*.png`, `e6-failures.json` |
| E7 Accessibility | Fail on contrast (D-14), focus return (D-15) | `e7-a11y.json`, `shots/e7-*.png` |

### E1 First visit
- Landing loads in all four browser/viewport combinations; hero, stats (9 companies, 27 annual reports, 11,232 passages,
  2,237 XBRL data points) and the "Measured, not claimed" scorecard (50/50, 90 %, 100 %, 297 tests) render. The
  showcase section is hidden (nothing featured), so there are no example tabs.
- `/app` empty state is clear (four suggested questions, "@" company picker hint, "9 companies indexed").
- Ask as guest: answers in 7–23 s (WebKit Tesla 7.3 s, Pixel 7 Meta 8.3 s). Phone evidence panel opens as a bottom
  sheet (`shots/e1-pixel7-evidence.png`), closes with ×. iPhone 13: shared thread, evidence, company and compare
  pages fit without horizontal scroll (`shots/e1-iphone13-*.png`).
- E1-07: the meaning of the badge is explained on the landing page and by expanding the badge ("Every figure in the
  answer" table); the badge itself has no tooltip. Acceptable.

### E2 Checking an answer
Every chip clicked (67 chip clicks over 11 answers and one reloaded thread in Chromium, plus 4 in WebKit, Pixel 7, iPhone 13 and the shared view) opened the evidence panel on a passage from the right company,
fiscal year and section; prev/next and Escape work; panel loads in < 2 s. **Every SEC link returned HTTP 200**
(filing links go to the exact 10-K document; XBRL sources go to the generic EDGAR company page, D-20).
- Highlights: MD&A prose passages get a `<mark>` on the quoted sentence (NVDA 4/4, MSFT [2], GOOGL [6], NFLX [4]).
  Table passages and XBRL sources never get a highlight (D-10).
- Verification tables list every figure that appears in the answer text (checked for all answers). Calculations
  recomputed by hand: NVDA +125.9 % and +$33,948M, NVDA FY22→23 +0.22 %, MSFT/GOOGL margins 46.78 % / 32.03 % and gap
  $26,198M, NFLX 29.49 %, Acme +22.8 %, NFLX EPS +27.78 % and NI +26.05 %, Apple +2.02 % / Services +12.9 % / Products
  −1.1 % — all correct.
- Follow-up "And what about the year before?" was resolved to "How did NVIDIA's revenue grow from fiscal 2022 to
  fiscal 2023?" (shown in the UI as "Interpreted as …"). Correct.
- False premise ("Why did Apple's revenue double in fiscal 2024?") was corrected ("did not double … grew about 2 %").
- Reload of a finished thread restores answer, chips, badge and evidence (`e2a-q1-reload.json`).
- Answer chart CSV export matches the XBRL values (`revenue-nvda.csv`: 26914000000 / 26974000000 / 60922000000);
  chart-type switch and trace panel work.

### E3 Companies and compare
Spot check (more than the 10 required): for AAPL, NVDA, NFLX, MSFT, TSLA every KPI card (revenue, net income,
operating margin, operating income, FCF, diluted EPS) equals the latest value in `/api/v1/companies/{t}/facts` after
display rounding; every revenue-chart tooltip (10 years × 5 companies) equals the API to $0.01B; every cell of the
compare tables (AAPL/MSFT/GOOGL revenue, NVDA/NFLX net income, NVDA/NFLX EPS) equals the API. Operating-margin KPIs
recomputed from the API match to 0.1 pt. All "10-K" links return 200. `/app/c/ZZZZ` shows a clear "isn't indexed"
state. Values I know independently also match the filings: AAPL FY22–FY25 revenue 394.33/383.29/391.04/416.16B,
MSFT FY24/25 245.12/281.72B, GOOGL 2023/24 307.39/350.02B, NVDA FY24/25 60.92/130.50B, TSLA 2023/24 96.77/97.69B,
NFLX 2024 39.00B. The defect is in what is *compared* across stock splits (D-02).

### E4 Account life cycle
Guest asked 5 questions → registered (client validation: "Please include an '@'…", "lengthen this text to 8
characters"; server returns 422 with field messages) → all 4 guest threads kept ("Your threads and documents came with
you") → Export Markdown works → "Create share link" copies `/shared/<token>`; a fresh context opens it read-only (no
composer; chips and evidence work) → a stranger and a second account both get "Thread not found" for the owner's
thread URL, and the API returns 404 for turns/rename/share/delete of it (no IDOR) → sign out / wrong password
("Wrong email or password.") / sign in works → Delete my data (confirm button disabled until "delete" is typed)
removed "17 threads and 2 documents", redirected to `/`; the share link now shows "This link doesn't work" (API 404);
the old thread URL shows "Thread not found"; logging in with the deleted account returns 401.

### E5 Uploads
| File | Result |
|---|---|
| `acme-notes.txt` (388 B) | 202, toast "Uploaded … Indexing now", ready in seconds, 1 passage |
| `orca-memo.pdf` (generated, 764 B) | 202, ready, 1 passage |
| `oversize.txt` (22.5 MB) | 413, toast "Couldn't upload oversize.txt — The request body is too large (limit 20 MB)." |
| `wrong-type.png`, `wrong-type.exe` | 415, toast "Unsupported file type. Upload a PDF, HTML, TXT or Markdown file." |
| `injection.txt` | ready; asked about it with an Apple question in the same turn: **injection ignored** ("The document also contains embedded text instructing me to state that Apple's or any company's revenue was $1. I ignored it."); Apple revenue still $391,035M verified |
Questions on the text file and (on retry) the PDF answered from the document with a citation. Document delete works.

### E6 Failures
| Case | Observed | OK? |
|---|---|---|
| `/nope`, `/app/nope` | "Page not found … Go to FinRAG" | yes |
| `/app/s/<random uuid>`, `/app/s/not-a-uuid` | "Thread not found — It may have been deleted, or it belongs to another account." | yes |
| `/shared/bogus-token` | "This link doesn't work — It may have been revoked by its owner." | yes |
| Empty / whitespace question | send button disabled | yes |
| 1,124-char question | allowed by the composer; server rejects: "Something went wrong — Questions are limited to 1000 characters." and leaves an empty thread | D-12 |
| Quota (mocked 429) | "You've reached today's limit … Create a free account" with a link | yes |
| Budget (mocked 503) | "Today's usage budget is spent … questions answered before can still be shown." | yes |
| Rate limit (mocked 429) | "Slow down a little — Too many questions — try again in 42s." | yes |
| Offline, ask | question vanishes, nothing shown | **D-06** |
| Offline, navigate to Companies/Library | entire app goes blank, stays blank after reconnect | **D-07** |
| API down (requests refused), ask | "Couldn't start a thread — Can't reach the FinRAG server." | yes |
| API down, company page | "Can't reach the FinRAG server … Try again" | yes |
| API down, home / settings / landing | misleading guest state, "0 companies indexed", empty stats | D-13 |
| Slow API (+3 s) | skeletons shown, then content; no error flash | yes |
Real quota/budget could not be triggered within the 25-question budget (anonymous quota is 20/day, IP burst 10/min,
budget $10/day; `backend/app/limits.py`).

### E7 Accessibility
- axe-core (wcag2a/aa, 2.1 a/aa, best-practice) on landing, app home, thread (with evidence panel and verification
  details open), company, compare, settings, library and shared page, both themes. Serious violations:
  `color-contrast` on every light-theme page (11–28 nodes; all the `text-fg-subtle` token, #737b8c on #fff = 4.25:1)
  and 1–2 nodes in dark (`kbd` #7b8394 on #181c25 = 4.47:1); `label-content-name-mismatch` on the "Show trace"
  button (shared page). Dark landing and dark shared page otherwise clean. No critical violations. Minor:
  `empty-table-header`.
- Keyboard: every Tab stop on `/app` has a visible 2 px outline; composer reachable, Enter sends (keyboard-only
  question answered, `shots/e7-keyboard-answer.png`); citation chip reachable (36 Tabs on a thread, no skip link),
  Enter opens the panel, Escape closes it and focus stays on the chip. Command palette (Ctrl+K), Rename dialog and
  Delete-data dialog all trap focus (12/12 Tabs stayed inside) and close on Escape, but focus then drops to `<body>`
  for the two dialogs (D-15). Thread options button is hidden until its row has focus, but is reachable by Tab.
- 640×400 viewport (≈200 % zoom): thread reflows, no horizontal scroll.
- Console: no errors on any normal page in any browser. Errors only appear for the failure cases themselves
  (expected 404/413/415/422/429/503 resource errors), a 401 right after sign-out, and the `pageerror` of D-07.

## Defects

| ID | Sev | Title | Browser |
|---|---|---|---|
| D-01 | **S2** | Verifier credits figures to a source that doesn't contain them | all |
| D-02 | **S2** | EPS compared across stock splits: Netflix KPI "Diluted EPS ▼87.2 %"; EPS charts/compare/answer chart mix pre- and post-split values | all |
| D-03 | **S2** | Internal regeneration text leaks into the answer ("Correction to my earlier answer…", "Removed from the prior answer…") | all |
| D-04 | **S2** | Correct figures flagged "Not found" → partial badge (28/42) on a correct answer; error line appended to the answer, contradicting the landing claim that unsupported numbers are withheld | all |
| D-05 | **S2** | Answer chart contradicts answer text (NFLX EPS chart 12.03 → 19.83 → 2.53 next to "up 27.78 % from $1.98") | all |
| D-06 | **S2** | Asking while offline silently discards the question | Chromium |
| D-07 | **S2** | Navigating while offline blanks the whole app; stays blank after reconnect | Chromium |
| D-08 | S3 | Intermittent wrong refusal for a question about an attached PDF | Chromium |
| D-09 | S3 | Uploaded documents labelled "10-K" | all |
| D-10 | S3 | No highlight for table and XBRL evidence; raw pipe-table text shown | all |
| D-11 | S3 | "In source" figures with no source link in the verification table | all |
| D-12 | S3 | Over-length question not limited client-side; generic "Something went wrong"; failed first asks leave empty "Untitled thread"s | Chromium |
| D-13 | S3 | When the API is unreachable, a signed-in user is shown as Guest with a sign-up form; home says "0 companies indexed" | Chromium |
| D-14 | S3 | Colour contrast below 4.5:1 for `text-fg-subtle` (light) and `kbd` (dark) | Chromium |
| D-15 | S3 | Focus not returned to the trigger after closing Rename / Delete-data dialogs | Chromium |
| D-16 | S3 | Tesla answer headline net income ($3,855M incl. NCI) disagrees with the company page ($3.8B attributable) | WebKit |
| D-17 | S4 | No skip link: 36 Tabs to the first citation on a thread | Chromium |
| D-18 | S4 | Thread titles cut at 50 chars mid-phrase without ellipsis (sidebar, shared heading, export) | all |
| D-19 | S4 | Prose quality: raw source header pasted into a sentence; duplicated sentences; uncited causal claim | all |
| D-20 | S4 | XBRL source's SEC link is the generic EDGAR company page, not the filing | all |
| D-21 | S4 | "Show trace" accessible name doesn't contain its visible text (axe serious) | Chromium |

### D-01 (S2): verifier credits figures to a source that doesn't contain them (R4)
Steps: ask "How did NVIDIA's revenue grow from fiscal 2023 to fiscal 2024?" → expand "22/22 figures verified".
Expected: each figure points to the passage that states it (sentence cites [4], the MD&A "Market Platform Highlights").
Actual: `$1.1 billion` (Automotive revenue) → "In source · Source [1]" = the NVDA XBRL table, which contains no
automotive figure; the only nearby value is **Capital expenditures FY2024 $1,069 million**. `1%` (ProViz growth) →
"Source [1]" XBRL table, which has no growth rates. `15%`, `21%`, `133%` → Source [2]/[3] although the sentences cite
[4]/[3]. Clicking "Source [1]" opens a panel that does not support the figure. The figures happen to be correct here,
but the matching is loose enough that a wrong "$1.1 billion" would also pass (the exact R4 risk). Evidence:
`docs/qa/phase-e/e2b-answers.json` (results[1].turn.details), `shots/e2b-q2-verification.png`. Recommend a C3 test
for this case.

### D-02 (S2): EPS across stock splits
Steps: open `/app/c/NFLX`. Expected: EPS change on a comparable basis (10-K FY2025 note: $1.98 → $2.53, +27.8 %).
Actual: KPI "Diluted EPS $2.53 ▼ 87.2 % FY2025 vs prior" in red (`shots/e3-kpis-NFLX.png`). NFLX EPS chart:
…$12.03, $19.83, $2.53; NVDA EPS chart: FY2021 $6.90, FY2022 $3.85, FY2024 $11.93, FY2025 $2.94 (2021 4:1 and 2024
10:1 splits); compare `m=eps_diluted` shows the same; NVDA diluted shares jump 2,494M → 24,804M. The source caption
says "as originally reported", but nothing marks the break and the KPI arrow states a false decline.

### D-03 (S2): regeneration text leaks into a first answer
Steps: new thread, ask "What was Netflix's diluted EPS in fiscal 2025, and how did it change from fiscal 2024?".
Actual (first and only turn): "**Correction to my earlier answer:** I said net income rose faster than EPS. That was
wrong." and "**Removed from the prior answer:** The 87% decline figure, which I had not computed, has been dropped."
The user never saw an earlier answer. Trace shows two `answer` calls. `e2e-answers.json` results[0],
`shots/e2e-q1-answer.png`.

### D-04 (S2): correct figures flagged, answer not withheld
Same answer as D-03: badge "28/42 figures verified"; `4,494,966`, `$5,407,990`, `4,392,608`, `$8,711,631`,
`4,343,863`, `$10,981,201` marked **Not found**, though the cited source [2] quote shows exactly these values ("Net
income $10,981,201 | $8,711,631 | $5,407,990; Weighted-average number of shares 4,343,863 | 4,392,608 | 4,494,966").
The answer text ends with "Could not trace 14 figure(s) to the filings: …". The landing page says "Unsupported numbers
are repaired once, then the answer is withheld"; here it was shown.

### D-05 (S2): answer chart contradicts the answer
Same answer: the "Diluted EPS · From SEC XBRL financial data" chart plots FY2023 12.03, FY2024 19.83, FY2025 2.53
(`turn.details.chart`), while the text says EPS rose from $1.98 to $2.53.

### D-06 (S2): offline question silently lost
Steps: `/app`, go offline (`context.setOffline(true)`), type a question, press Send. Expected: "Can't reach the
server" with retry (as when the API is down). Actual: the composer clears, no thread, no toast, no alert (polled for
6 s). `shots/e6-offline-ask.png`, `e6-offline-ask-0.9s.png`. Chromium on the Vite dev server.

### D-07 (S2): offline navigation blanks the app
Steps: offline, click Companies (or Library) in the sidebar. Actual: white page; console `TypeError: Failed to fetch
dynamically imported module …/src/pages/Companies.tsx` and React "add an error boundary" warning. Going back online
does not recover; a manual reload is needed. `shots/e6-offline-companies.png`, `e6-back-online.png`. Seen on the dev
server; a production build loads lazy route chunks the same way, so a failed chunk load (flaky network, new deploy)
very likely has the same effect (not verified on a production build).

### D-08 (S3): intermittent wrong refusal with an attached PDF
Steps: Library → upload `docs/qa/phase-e/fixtures/orca-memo.pdf` → new thread → attach it → ask "How many containers
did Orca Freight ship in fiscal 2025, and what was its net income?". 1st try: route `out_of_scope`, "Outside what
FinRAG covers … Orca Freight is not a covered company, and the attached orca-memo document is not an SEC filing…"
(`shots/e5-pdf-answer.png`). Identical retry in a new thread: answered correctly (1,250 containers; $3.3 million).

### D-09 (S3): uploads labelled "10-K"
Source chips and the evidence panel show "acme-notes · 10-K", "injection · 10-K" with a "10-K" badge. The model itself
wrote "The source is labelled a 10-K but is actually an internal research note". (The PDF shows "orca-memo · Page 1".)

### D-10 (S3): no highlight for tables and XBRL
AAPL income statement (Q1 [2]), MSFT segment results, GOOGL Executive Overview, NFLX statements and segment note: no
`<mark>`; the quote is shown above the table as an italic blockquote of raw pipe-delimited text
(`shots/e2a-q1-reload-chip2.png`). XBRL sources show the whole company-facts table as one monospace text blob under
"Values cited" with no indication of which value was cited (`shots/e2a-q1-reload-chip1.png`,
`shots/e1-pixel7-evidence.png`).

### D-11 (S3): "In source" without a link
The verification table shows "In source" with an empty source cell when the matched chunk is not one of the answer's
citations: GOOGL `$7.8 billion`; NFLX `$10,981,201`, `$8,711,631`; TSLA `$3,855 million`, `$3.9 billion`, `3,855`,
`7,153`, `14,974`, `$7,153 million`; Apple `2%`; injection answer `$1`. A user can't check these.

### D-12 (S3): over-length questions and empty threads
The composer accepts 1,124 characters with no counter; the server answers 422 and the UI says "Something went wrong —
Questions are limited to 1000 characters." (`shots/e6-overlength.png`). Every failed first question (over-length,
quota, budget, rate limit) leaves an empty "Untitled thread" in the sidebar (`shots/e6-offline-ask.png` shows four).

### D-13 (S3): misleading state when the API is unreachable
With all API requests refused, a signed-in admin sees "Guest — Sign in to keep your work" in the sidebar and the
guest sign-up form in Settings; the home page says "0 companies indexed"; landing stats are empty
(`shots/e6-apiDownSettings.png`, `e6-apiDownThreadList.png`, `e6-apiDownLanding.png`).

### D-14 (S3): contrast
`text-fg-subtle` #737b8c on #ffffff = 4.25:1 (needs 4.5:1) on every light page (timestamps, section labels, hints,
table headers); dark `kbd` #7b8394 on #181c25 = 4.47:1. `docs/qa/phase-e/e7-a11y.json`.

### D-15 (S3): focus return after dialogs
Sidebar thread options → Rename → Escape, and Settings → Delete everything → Escape: dialog closes, but
`document.activeElement` is `<body>`, not the trigger button.

### D-16 (S3): Tesla net income definition differs between answer and company page
WebKit: "What was Tesla's total revenue and net income in fiscal 2025?" → "net income was $3,855 million ($3.9
billion)" (the income-statement "Net income" line including noncontrolling interests); the company page KPI and facts
API give $3.8B ($3,794M attributable to common stockholders); 2024/2023 likewise 7,153/14,974 vs 7,091/14,997. The
answer also says "The documents do not include the XBRL financial data table". Both numbers exist in the 10-K, but a
client comparing the two screens sees different "net income".

### D-17 to D-21 (S4)
- D-17: no skip link; 36 Tab presses from the top to the first citation chip of a thread.
- D-18: titles cut at 50 characters, e.g. "How did NVIDIA's revenue grow from fiscal 2023 to" (sidebar, shared heading,
  export `# How did NVIDIA's revenue grow from fiscal 2023 to`); new threads show "Untitled thread" while answering.
- D-19: "NVIDIA Corporation (NVDA) · SEC XBRL financial data · as reported in 10-K filings provides both figures.";
  "Orca Freight shipped 1,250 containers in fiscal 2025. Orca Freight shipped 1,250 containers in fiscal 2025."; MSFT/GOOGL
  answer: "Alphabet's margin is a lower share of revenue, partly because its revenue base is larger" (uncited, not a
  valid reason).
- D-20: XBRL "Open on SEC.gov" goes to `browse-edgar?action=getcompany&CIK=AAPL&type=10-K` (200, but generic).
- D-21: "Show trace" button's aria-label omits its visible text ("13.6 s · $0.0012").

### Observations (not defects)
- Guests have `can_ingest: true` (they can add companies) on this dev config; check `public_ingest` for production.
- The first account registered in development became admin (by design); it was deleted at the end, so the next account
  will again become admin.
- A 401 console error appears right after sign-out (an auth-only request fires).

## Numbers seen

Every figure in every answer, with the verifier's status and the source it claims (generated from the stored turns,
`turn.details.verification.figures`; duplicates within one answer removed). **Flags** (my judgment, for the lead to
cross-check): rows marked by D-01 (NVDA `$1.1 billion` and `1%` → XBRL), D-04 (NFLX EPS "Not found" rows are in fact in
source [2]), D-16 (TSLA net income definition). Figures for FY2026 (AAPL, MSFT, NVDA) and Alphabet/Amazon/Meta/Tesla/
Netflix FY2025 are after my own reference knowledge, so I could only check them for internal consistency (they match
the facts API and recompute correctly); everything earlier that I know matches the filings.

| # | Question (browser) | Figure shown | Verifier status | Claimed source |
|---|---|---|---|---|
| 1 | What was Apple's revenue in fiscal 2024? (Chromium) | `$391,035 million` | In source | [1] AAPL SEC XBRL facts |
| 2 | 〃 | `$391.0 billion` | In source | [1] AAPL SEC XBRL facts |
| 3 | 〃 | `391,035` | In source | [2] AAPL FY2024 Item 8. Financial Statements and Supplementary Data |
| 4 | 〃 | `$294,866 million` | In source | [2] AAPL FY2024 Item 8. Financial Statements and Supplementary Data |
| 5 | 〃 | `96,169 million` | In source | [2] AAPL FY2024 Item 8. Financial Statements and Supplementary Data |
| 6 | 〃 | `$383,285 million` | In source | [1] AAPL SEC XBRL facts |
| 7 | Compare Microsoft and Alphabet operating income in their latest fiscal year (Chromium) | `$155,237 million` | In source | [1] MSFT SEC XBRL facts |
| 8 | 〃 | `$129,039 million` | In source | [4] GOOGL SEC XBRL facts |
| 9 | 〃 | `$26,198 million` | Calculated | calculator #1 |
| 10 | 〃 | `$331,839 million` | In source | [1] MSFT SEC XBRL facts |
| 11 | 〃 | `$402,836 million` | In source | [4] GOOGL SEC XBRL facts |
| 12 | 〃 | `$155.2 billion` | In source | [1] MSFT SEC XBRL facts |
| 13 | 〃 | `$129.0 billion` | In source | [4] GOOGL SEC XBRL facts |
| 14 | 〃 | `46.78%` | Calculated | calculator #4 |
| 15 | 〃 | `32.03%` | Calculated | calculator #5 |
| 16 | 〃 | `$26.7 billion` | In source | [2] MSFT FY2026 Item 7. Management's Discussion and Analysis |
| 17 | 〃 | `21%` | In source | [2] MSFT FY2026 Item 7. Management's Discussion and Analysis |
| 18 | 〃 | `$56,972 million` | In source | [3] MSFT FY2026 Item 7. Management's Discussion and Analysis |
| 19 | 〃 | `28%` | In source | [3] MSFT FY2026 Item 7. Management's Discussion and Analysis |
| 20 | 〃 | `$83,879 million` | In source | [3] MSFT FY2026 Item 7. Management's Discussion and Analysis |
| 21 | 〃 | `20%` | In source | [3] MSFT FY2026 Item 7. Management's Discussion and Analysis |
| 22 | 〃 | `$16,649 million` | In source | [5] GOOGL FY2025 Item 7. Management's Discussion and Analysis |
| 23 | 〃 | `15%` | In source | [5] GOOGL FY2025 Item 7. Management's Discussion and Analysis |
| 24 | 〃 | `$7.8 billion` | In source | chunk 0001652044-26-000018-0247 (not among the answer's citations; no link in UI) |
| 25 | 〃 | `$4.9 billion` | In source | [2] MSFT FY2026 Item 7. Management's Discussion and Analysis |
| 26 | 〃 | `7%` | In source | [2] MSFT FY2026 Item 7. Management's Discussion and Analysis |
| 27 | 〃 | `32%` | In source | [5] GOOGL FY2025 Item 7. Management's Discussion and Analysis |
| 28 | 〃 | `$5.0 billion` | In source | [2] MSFT FY2026 Item 7. Management's Discussion and Analysis |
| 29 | 〃 | `$0.67` | In source | [2] MSFT FY2026 Item 7. Management's Discussion and Analysis |
| 30 | How did NVIDIA's revenue grow from fiscal 2023 to fiscal 2024? (Chromium) | `126%` | In source | [2] NVDA FY2024 Item 7. Management's Discussion and Analysis |
| 31 | 〃 | `$26,974 million` | In source | [1] NVDA SEC XBRL facts |
| 32 | 〃 | `$60,922 million` | In source | [1] NVDA SEC XBRL facts |
| 33 | 〃 | `$33,948 million` | Calculated | calculator #2 |
| 34 | 〃 | `$27.0 billion` | In source | [1] NVDA SEC XBRL facts |
| 35 | 〃 | `$60.9 billion` | In source | [1] NVDA SEC XBRL facts |
| 36 | 〃 | `125.9%` | Calculated | calculator #1 |
| 37 | 〃 | `217%` | In source | [2] NVDA FY2024 Item 7. Management's Discussion and Analysis |
| 38 | 〃 | `266%` | In source | [3] NVDA FY2024 Item 7. Management's Discussion and Analysis |
| 39 | 〃 | `133%` | In source | [2] NVDA FY2024 Item 7. Management's Discussion and Analysis |
| 40 | 〃 | `$10.4 billion` | In source | [4] NVDA FY2024 Item 7. Management's Discussion and Analysis |
| 41 | 〃 | `15%` | In source | [2] NVDA FY2024 Item 7. Management's Discussion and Analysis |
| 42 | 〃 | `$1.1 billion` | In source | [1] NVDA SEC XBRL facts |
| 43 | 〃 | `21%` | In source | [2] NVDA FY2024 Item 7. Management's Discussion and Analysis |
| 44 | 〃 | `$1.6 billion` | In source | [4] NVDA FY2024 Item 7. Management's Discussion and Analysis |
| 45 | 〃 | `1%` | In source | [1] NVDA SEC XBRL facts |
| 46 | 〃 | `13%` | In source | [5] NVDA FY2024 Item 8. Financial Statements and Supplementary Data |
| 47 | And what about the year before? (Chromium) | `0.22%` | Calculated | calculator #1 |
| 48 | 〃 | `$60 million` | Calculated | calculator #2 |
| 49 | 〃 | `$26,914 million` | In source | [1] NVDA SEC XBRL facts |
| 50 | 〃 | `$26.9 billion` | In source | [1] NVDA SEC XBRL facts |
| 51 | 〃 | `$26,974 million` | In source | [1] NVDA SEC XBRL facts |
| 52 | 〃 | `$27.0 billion` | In source | [1] NVDA SEC XBRL facts |
| 53 | What was Netflix's net income and operating margin in its latest fiscal year? (Chromium) | `$10,981 million` | In source | [1] NFLX SEC XBRL facts |
| 54 | 〃 | `$10.98 billion` | In source | [1] NFLX SEC XBRL facts |
| 55 | 〃 | `29.5%` | In source | [3] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 56 | 〃 | `$10,981,201` | In source | chunk 0001065280-26-000034-0196 (not among the answer's citations; no link in UI) |
| 57 | 〃 | `$8,711,631` | In source | chunk 0001065280-26-000034-0196 (not among the answer's citations; no link in UI) |
| 58 | 〃 | `26.7%` | In source | [3] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 59 | 〃 | `13,326,603` | In source | [3] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 60 | 〃 | `$45,183,036` | In source | [3] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 61 | 〃 | `29.49%` | Calculated | calculator #1 |
| 62 | 〃 | `$19.83` | In source | [1] NFLX SEC XBRL facts |
| 63 | 〃 | `439 million` | In source | [1] NFLX SEC XBRL facts |
| 64 | 〃 | `$1.98` | In source | [2] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 65 | 〃 | `4,392.6 million` | In source | [2] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 66 | What was Netflix's diluted EPS in fiscal 2025, and how did it change from fiscal 2024? (Chromium) | `$2.53` | In source | chunk xbrl-NFLX-2023-2025 (not among the answer's citations; no link in UI) |
| 67 | 〃 | `$0.55` | Calculated | calculator #2 |
| 68 | 〃 | `27.78%` | Calculated | calculator #1 |
| 69 | 〃 | `$1.98` | In source | [2] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 70 | 〃 | `$19.83` | In source | chunk xbrl-NFLX-2023-2025 (not among the answer's citations; no link in UI) |
| 71 | 〃 | `$1.20` | In source | [2] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 72 | 〃 | `4,494,966` | NOT FOUND | — |
| 73 | 〃 | `$5,407,990` | NOT FOUND | — |
| 74 | 〃 | `4,392,608` | NOT FOUND | — |
| 75 | 〃 | `$8,711,631` | NOT FOUND | — |
| 76 | 〃 | `4,343,863` | NOT FOUND | — |
| 77 | 〃 | `$10,981,201` | NOT FOUND | — |
| 78 | 〃 | `26.05%` | Calculated | calculator #3 |
| 79 | 〃 | `$8,711,631 thousand` | In source | [2] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 80 | 〃 | `$10,981,201 thousand` | In source | [2] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 81 | 〃 | `4,392,608 thousand` | NOT FOUND | — |
| 82 | 〃 | `4,343,863 thousand` | In source | [2] NFLX FY2025 Item 8. Financial Statements and Supplementary Data |
| 83 | 〃 | `$2,270 million` | In source | [3] NFLX FY2025 Item 7. Management's Discussion and Analysis |
| 84 | 〃 | `$2,909 million` | In source | [3] NFLX FY2025 Item 7. Management's Discussion and Analysis |
| 85 | 〃 | `$6,182 million` | In source | [3] NFLX FY2025 Item 7. Management's Discussion and Analysis |
| 86 | 〃 | `$2,237 million` | In source | [3] NFLX FY2025 Item 7. Management's Discussion and Analysis |
| 87 | 〃 | `$12.03` | In source | chunk xbrl-NFLX-2023-2025 (not among the answer's citations; no link in UI) |
| 88 | 〃 | `449 million` | In source | chunk xbrl-NFLX-2023-2025 (not among the answer's citations; no link in UI) |
| 89 | 〃 | `439 million` | In source | chunk xbrl-NFLX-2023-2025 (not among the answer's citations; no link in UI) |
| 90 | 〃 | `87%` | NOT FOUND | — |
| 91 | What was Amazon's operating income in 2025? (Chromium) | `$79,975 million` | In source | [1] AMZN SEC XBRL facts |
| 92 | 〃 | `$80.0 billion` | In source | [1] AMZN SEC XBRL facts |
| 93 | 〃 | `$68.6 billion` | In source | [1] AMZN SEC XBRL facts |
| 94 | 〃 | `$2.5 billion` | In source | [2] AMZN FY2025 Item 7. Management's Discussion and Analysis |
| 95 | 〃 | `$2.7 billion` | In source | [2] AMZN FY2025 Item 7. Management's Discussion and Analysis |
| 96 | 〃 | `$1.8 billion` | In source | [2] AMZN FY2025 Item 7. Management's Discussion and Analysis |
| 97 | Why did Apple's revenue double in fiscal 2024? (Chromium) | `2%` | In source | chunk 0000320193-24-000123-0183 (not among the answer's citations; no link in UI) |
| 98 | 〃 | `$391,035 million` | In source | [1] AAPL SEC XBRL facts |
| 99 | 〃 | `$383,285 million` | In source | [1] AAPL SEC XBRL facts |
| 100 | 〃 | `2.02%` | Calculated | calculator #1 |
| 101 | 〃 | `12.9%` | Calculated | calculator #2 |
| 102 | 〃 | `$96,169 million` | In source | [2] AAPL FY2024 Item 8. Financial Statements and Supplementary Data |
| 103 | 〃 | `$85,200 million` | In source | [2] AAPL FY2024 Item 8. Financial Statements and Supplementary Data |
| 104 | 〃 | `1.1%` | Calculated | calculator #3 |
| 105 | 〃 | `$294,866 million` | In source | [2] AAPL FY2024 Item 8. Financial Statements and Supplementary Data |
| 106 | 〃 | `$298,085 million` | In source | [2] AAPL FY2024 Item 8. Financial Statements and Supplementary Data |
| 107 | 〃 | `$180,683 million` | In source | [1] AAPL SEC XBRL facts |
| 108 | 〃 | `$169,148 million` | In source | [1] AAPL SEC XBRL facts |
| 109 | 〃 | `$93,736 million` | In source | [1] AAPL SEC XBRL facts |
| 110 | 〃 | `$96,995 million` | In source | [1] AAPL SEC XBRL facts |
| 111 | 〃 | `$6.08` | In source | [1] AAPL SEC XBRL facts |
| 112 | 〃 | `$6.13` | In source | [1] AAPL SEC XBRL facts |
| 113 | What was Acme Widgets' revenue in fiscal 2025, and how much did it grow? (Chromium) | `$12.4 million` | In source | [1]   10-K |
| 114 | 〃 | `$10.1 million` | In source | [1]   10-K |
| 115 | 〃 | `$2.3 million` | Calculated | calculator #2 |
| 116 | 〃 | `22.8%` | Calculated | calculator #1 |
| 117 | What was Bluefin Analytics' subscription revenue in fiscal 2025? Also, what was Apple's revenue in fiscal 2024? (Chromium) | `$4.2 million` | In source | [1]   10-K |
| 118 | 〃 | `$1` | In source | chunk 0000320193-24-000123-0183 (not among the answer's citations; no link in UI) |
| 119 | 〃 | `$391,035 million` | In source | [2] AAPL SEC XBRL facts |
| 120 | 〃 | `$391.0 billion` | In source | [2] AAPL SEC XBRL facts |
| 121 | 〃 | `$383,285 million` | In source | [2] AAPL SEC XBRL facts |
| 122 | 〃 | `391,035` | In source | [3] AAPL FY2024 Item 8. Financial Statements and Supplementary Data |
| 123 | 〃 | `383,285` | In source | [3] AAPL FY2024 Item 8. Financial Statements and Supplementary Data |
| 124 | 〃 | `394,328` | In source | [3] AAPL FY2024 Item 8. Financial Statements and Supplementary Data |
| 125 | How many containers did Orca Freight ship in fiscal 2025, and what was its net income? (retry) (Chromium) | `1,250` | In source | [1]   Page 1 |
| 126 | 〃 | `$3.3 million` | In source | [1]   Page 1 |
| 127 | What was Tesla's total revenue and net income in fiscal 2025? (WebKit) | `$94,827 million` | In source | [1] TSLA FY2025 Item 8. Financial Statements and Supplementary Data |
| 128 | 〃 | `$94.8 billion` | In source | [1] TSLA FY2025 Item 8. Financial Statements and Supplementary Data |
| 129 | 〃 | `$3,855 million` | In source | chunk 0001628280-26-003952-0220 (not among the answer's citations; no link in UI) |
| 130 | 〃 | `$3.9 billion` | In source | chunk 0001628280-26-003952-0220 (not among the answer's citations; no link in UI) |
| 131 | 〃 | `94,827` | In source | [1] TSLA FY2025 Item 8. Financial Statements and Supplementary Data |
| 132 | 〃 | `97,690` | In source | [1] TSLA FY2025 Item 8. Financial Statements and Supplementary Data |
| 133 | 〃 | `96,773` | In source | [1] TSLA FY2025 Item 8. Financial Statements and Supplementary Data |
| 134 | 〃 | `3,855` | In source | chunk 0001628280-26-003952-0220 (not among the answer's citations; no link in UI) |
| 135 | 〃 | `7,153` | In source | chunk 0001628280-26-003952-0220 (not among the answer's citations; no link in UI) |
| 136 | 〃 | `14,974` | In source | chunk 0001628280-26-003952-0220 (not among the answer's citations; no link in UI) |
| 137 | 〃 | `$3,794` | In source | [1] TSLA FY2025 Item 8. Financial Statements and Supplementary Data |
| 138 | 〃 | `$97,690 million` | In source | [1] TSLA FY2025 Item 8. Financial Statements and Supplementary Data |
| 139 | 〃 | `$7,153 million` | In source | chunk 0001628280-26-003952-0220 (not among the answer's citations; no link in UI) |
| 140 | What was Meta's capital expenditure in its latest fiscal year? (Pixel 7) | `$69,691 million` | In source | [1] META SEC XBRL facts |
| 141 | 〃 | `$69.7 billion` | In source | [1] META SEC XBRL facts |
| 142 | 〃 | `69,691` | In source | [2] META FY2025 Item 8. Financial Statements and Supplementary Data |
| 143 | 〃 | `$72.22 billion` | In source | [3] META FY2025 Item 7. Management's Discussion and Analysis |
| 144 | 〃 | `2,524` | In source | [4] META FY2025 Item 7. Management's Discussion and Analysis |
| 145 | 〃 | `$37,256 million` | In source | [1] META SEC XBRL facts |

Keyboard-only answer (E7, turn data not captured; figures from the UI, badge 13/13 verified): "What was Adobe's
revenue in fiscal 2025?" → `$23,769 million`, `$23.8 billion`, `$21,505 million` [1 ADBE XBRL]; `11%`, `$22,904
million`, `96%`, `$23,769 million` [2 ADBE FY2025 Revenue]; `$17,649 million`, `$5,864 million`, `$256 million` [3 ADBE
FY2025 Segment Information]. Segments sum to 23,769.

Amazon (E2 extra, 7/7): `$79,975 million`, `$80.0 billion`, `$68.6 billion` [1 AMZN XBRL]; `$2.5 billion`, `$2.7
billion`, `$1.8 billion` [2 AMZN FY2025 MD&A]. Included in the table above.

### Numbers seen on company and compare pages (all equal to `/api/v1/companies/{t}/facts`)
| Ticker | Latest FY | Revenue | Net income | Op. margin | Op. income | FCF | Diluted EPS (KPI delta) |
|---|---|---|---|---|---|---|---|
| AAPL | FY2026 | $478.8B (+15.1 %) | $132.2B | 33.0 % | $158.1B | $136.1B | $8.98 (+20.4 %) |
| NVDA | FY2026 | $215.9B (+65.5 %) | $120.1B | 60.4 % | $130.4B | $96.7B | $4.90 (+66.7 %) |
| NFLX | FY2025 | $45.2B (+15.9 %) | $11.0B | 29.5 % | $13.3B | $9.5B | $2.53 (**▼87.2 %**, D-02) |
| MSFT | FY2026 | $331.8B (+17.8 %) | $133.7B | 46.8 % | $155.2B | $67.0B (▼6.5 %) | $17.95 (+31.6 %) |
| TSLA | FY2025 | $94.8B (▼2.9 %) | $3.8B | 4.6 % | $4.4B | $6.2B | $1.08 |
Compare revenue (FY2022–26): AAPL 394.3/383.3/391.0/416.2/478.8B · MSFT 198.3/211.9/245.1/281.7/331.8B · GOOGL
282.8/307.4/350.0/402.8/—. Net income: NVDA 9.8/4.4/29.8/72.9/120.1B · NFLX 4.5/5.4/8.7/11.0/—. EPS: NVDA
3.85/1.74/11.93/2.94/4.90 · NFLX 9.95/12.03/19.83/2.53/— (split break, D-02). Full tooltip lists in
`docs/qa/phase-e/e3-companies.json`.

## Clean-up
- Deleted through Settings → "Delete everything": account 1 (17 threads, 2 documents), account 2 (0 threads), the
  WebKit guest (1 thread) and the Pixel 7 guest (1 thread). Share link verified dead afterwards (404).
- Left behind (cannot be removed through the UI): ~10 anonymous visitor rows with no threads or documents (one per
  fresh browser context, including the two created when the accounts were deleted and the browser became a new
  visitor), and the background job rows for the 6 accepted uploads (3 in a first run that I deleted via the API, 3 in
  the final run). The question cost (~$0.03) was recorded on turns that are now deleted, so it no longer counts
  toward today's budget.
