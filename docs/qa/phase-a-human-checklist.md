# Phase A2: human spot check of the golden set (15 figures)

**What this is.** FinRAG's test answers (`backend/evals/golden.jsonl`) were typed by hand from
annual reports (10-K filings). A script has already compared them with the SEC's data feed. This
checklist asks a person to confirm 15 of them by looking at the actual filing on sec.gov, so the
check doesn't depend on any software at all.

**Time:** about 1 minute per item, 15-20 minutes in total.

## How to check one item

1. Click the **10-K link**. It opens the company's annual report on sec.gov (a long web page).
2. Press **Ctrl+F** (Cmd+F on a Mac) and type the **search text** given in the item, for example
   `Total net sales 391,035`. If the browser finds nothing, search just for the number
   (e.g. `391,035`) and pick the hit in the statement named under "Where".
3. Make sure you are in the statement named under **Where** (its title is just above the table),
   in the **column** named (each table has one column per year; the column order is noted, because
   some companies put the newest year first and others last).
4. If the number on the page equals **Figure**, tick the box and write the page number printed at
   the bottom of that page (or "n/a" if there is none). If it is different, write what you see.

Amounts are in **millions of dollars** except Netflix, which reports in **thousands** (item 15).
If a link doesn't open, use the backup link in the same item: it lists all of the company's 10-K
filings; open the one whose "Filing date" is given.

---

## Checklist

### 1. Apple: total net sales, fiscal 2024 (golden type: metric)
- Question: *What was Apple's total net sales in fiscal 2024?* (`metric-aapl-revenue`)
- Figure: **391,035** ($ millions)
- 10-K: <https://www.sec.gov/Archives/edgar/data/320193/000032019324000123/aapl-20240928.htm> (filed 1 Nov 2024)
- Backup: <https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000320193&type=10-K>
- Where: Item 8, **CONSOLIDATED STATEMENTS OF OPERATIONS**, row "Total net sales", column
  "September 28, 2024" (first column; newest year first). Search text: `Total net sales 391,035`
- [ ] Confirmed · Page: ____ · Notes: ____________

### 2. Apple: total net sales, fiscal 2023 (golden type: calc input)
- Question: *By what percentage did Apple's total net sales grow from fiscal 2023 to fiscal 2024?*
  (`calc-aapl-rev-growth`; expected 2.02 % = 391,035 / 383,285 − 1)
- Figure: **383,285**
- 10-K: same as item 1
- Where: same table and row as item 1, column "September 30, 2023" (second column).
- [ ] Confirmed · Page: ____ · Notes: ____________

### 3. Microsoft: research and development, fiscal 2024 (golden type: compare)
- Question: *Which spent more on research and development in fiscal 2024, Apple or Microsoft?*
  (`compare-aapl-msft-rd`; Apple 31,370 vs Microsoft 29,510)
- Figure: **29,510**
- 10-K: <https://www.sec.gov/Archives/edgar/data/789019/000095017024087843/msft-20240630.htm> (filed 30 Jul 2024)
- Backup: <https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000789019&type=10-K>
- Where: Item 8, **INCOME STATEMENTS**, row "Research and development", column "2024" under
  "Year Ended June 30" (first column). Search text: `Research and development 29,510`
- [ ] Confirmed · Page: ____ · Notes: ____________

### 4. Microsoft: total revenue, fiscal 2024 (golden type: follow-up)
- Question: turn 1 *What was Apple's total net sales in fiscal 2024?* → turn 2 *What about
  Microsoft?* (`followup-switch-company`)
- Figure: **245,122**
- 10-K: same as item 3
- Where: same **INCOME STATEMENTS** table, row "Total revenue", column 2024.
  Search text: `Total revenue 245,122`
- [ ] Confirmed · Page: ____ · Notes: ____________

### 5. NVIDIA: revenue, fiscal year 2024 (golden type: metric; fiscal-year trap)
- Question: *What was NVIDIA's revenue in fiscal year 2024?* (`metric-nvda-revenue`)
- Figure: **60,922**
- 10-K: <https://www.sec.gov/Archives/edgar/data/1045810/000104581024000029/nvda-20240128.htm> (filed 21 Feb 2024)
- Backup: <https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001045810&type=10-K>
- Where: Item 8, **Consolidated Statements of Income**, row "Revenue", column "Jan 28, 2024"
  (first column). Also confirm that this year is called *fiscal year 2024* in the report (it
  ended in January 2024). Search text: `Revenue $ 60,922`
- [ ] Confirmed · Page: ____ · Notes: ____________

### 6. NVIDIA: revenue, fiscal year 2023 (golden type: calc input)
- Question: *How much did NVIDIA's revenue grow in percent from fiscal 2023 to fiscal 2024?*
  (`calc-nvda-rev-growth`; expected 125.85 %; the filing itself says "Up 126%")
- Figure: **26,974**
- 10-K: same as item 5
- Where: same table as item 5, column "Jan 29, 2023" (second column).
- [ ] Confirmed · Page: ____ · Notes: ____________

### 7. Tesla: net income attributable to common stockholders, 2024 (golden type: metric)
- Question: *What was Tesla's net income in 2024?* (`metric-tsla-net_income`; 7,153 incl.
  noncontrolling interests is also accepted)
- Figure: **7,091** (and the row "Net income" just above should read 7,153)
- 10-K: <https://www.sec.gov/Archives/edgar/data/1318605/000162828025003063/tsla-20241231.htm> (filed 30 Jan 2025)
- Backup: <https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001318605&type=10-K>
- Where: Item 8, **Consolidated Statements of Operations**, row "Net income attributable to
  common stockholders", column 2024 (first column). Search text: `common stockholders $ 7,091`
- [ ] Confirmed · Page: ____ · Notes: ____________

### 8. Meta: research and development, 2024 (golden type: metric and compare)
- Question: *How much did Meta spend on research and development in 2024?* (`metric-meta-rd`)
- Figure: **43,873**
- 10-K: <https://www.sec.gov/Archives/edgar/data/1326801/000132680125000017/meta-20241231.htm> (filed 30 Jan 2025)
- Backup: <https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001326801&type=10-K>
- Where: Item 8, **CONSOLIDATED STATEMENTS OF INCOME**, row "Research and development",
  column 2024 (first column). Search text: `Research and development 43,873`
- [ ] Confirmed · Page: ____ · Notes: ____________

### 9. Meta: research and development, 2023 (golden type: follow-up, growth)
- Question: turn 1 *What was Meta's research and development expense in 2024?* → turn 2 *How
  much did it grow compared with 2023?* (`followup-growth`; expected 14.01 % or $5,390M)
- Figure: **38,483**
- 10-K: same as item 8
- Where: same row as item 8, column 2023 (second column).
- [ ] Confirmed · Page: ____ · Notes: ____________

### 10. Alphabet: net income, 2025 (golden type: metric)
- Question: *What was Alphabet's net income in 2025?* (`metric-googl-net_income`)
- Figure: **132,170**
- 10-K: <https://www.sec.gov/Archives/edgar/data/1652044/000165204426000018/goog-20251231.htm> (filed 5 Feb 2026)
- Backup: <https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001652044&type=10-K>
- Where: Item 8, **CONSOLIDATED STATEMENTS OF INCOME**, row "Net income". **Careful: Alphabet
  puts the oldest year first**, so 2025 is the **last (third)** column. Search text: `$ 132,170`
- [ ] Confirmed · Page: ____ · Notes: ____________

### 11. Alphabet: net income, 2024 (golden type: calc input)
- Question: *How much did Alphabet's net income grow from 2024 to 2025, in percent?*
  (`calc-googl-ni-growth`; expected 32.01 %)
- Figure: **100,118**
- 10-K: same as item 10
- Where: same row as item 10, **middle** column (2024).
- [ ] Confirmed · Page: ____ · Notes: ____________

### 12. Amazon: technology and infrastructure, 2023 (golden type: metric)
- Question: *How much did Amazon spend on technology and infrastructure in 2023?*
  (`metric-amzn-rd`)
- Figure: **85,622**
- 10-K: <https://www.sec.gov/Archives/edgar/data/1018724/000101872424000008/amzn-20231231.htm> (filed 2 Feb 2024)
- Backup: <https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001018724&type=10-K>
- Where: Item 8, **CONSOLIDATED STATEMENTS OF OPERATIONS**, row "Technology and
  infrastructure". **Careful: Amazon puts the oldest year first**, so 2023 is the **last
  (third)** column. Search text: `85,622`
- [ ] Confirmed · Page: ____ · Notes: ____________

### 13. Amazon: operating income, 2023 (golden type: calc input)
- Question: *What was Amazon's operating margin in 2023?* (`calc-amzn-op-margin`; expected
  6.41 % = 36,852 / 574,785)
- Figure: **36,852** (and "Total net sales" in the same column: 574,785)
- 10-K: same as item 12
- Where: same statement, row "Operating income", third column (2023).
- [ ] Confirmed · Page: ____ · Notes: ____________

### 14. Adobe: net income, fiscal 2024 (golden type: compare)
- Question: *Compare Tesla's and Adobe's net income for 2024.* (`compare-tsla-adbe-ni`)
- Figure: **5,560**
- 10-K: <https://www.sec.gov/Archives/edgar/data/796343/000079634325000004/adbe-20241129.htm> (filed 13 Jan 2025)
- Backup: <https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0000796343&type=10-K>
- Where: Item 8, **CONSOLIDATED STATEMENTS OF INCOME**, row "Net income", column "November 29,
  2024" (first column). Search text: `Net income $ 5,560`
- [ ] Confirmed · Page: ____ · Notes: ____________

### 15. Netflix: operating income, 2024, in thousands (golden type: metric and calc)
- Question: *What was Netflix's operating income in 2024?* (`metric-nflx-operating_income`;
  also the numerator of `calc-nflx-op-margin`, 26.71 %)
- Figure: **10,417,614** ($ **thousands**, i.e. $10.4 billion)
- 10-K: <https://www.sec.gov/Archives/edgar/data/1065280/000106528025000044/nflx-20241231.htm> (filed 27 Jan 2025)
- Backup: <https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=0001065280&type=10-K>
- Where: Item 8, **CONSOLIDATED STATEMENTS OF OPERATIONS** ("in thousands" under the title), row
  "Operating income", column 2024 (first column). Search text: `Operating income 10,417,614`.
  Also confirm the heading says the amounts are in thousands.
- [ ] Confirmed · Page: ____ · Notes: ____________

---

## Sign-off

Coverage: all 9 companies (AAPL 1-2, MSFT 3-4, NVDA 5-6, TSLA 7, META 8-9, GOOGL 10-11,
AMZN 12-13, ADBE 14, NFLX 15) and every numeric question type (metric, calc input, compare,
follow-up). Narrative, concept and refusal questions contain no figures and are covered in the
Phase A report.

| | |
|---|---|
| Reviewer | ____________________ |
| Date | ____________________ |
| Result | ____ / 15 confirmed |
| Differences found | ____________________ |

A2 passes at 15/15. Any difference is a finding: note it above and tell the QA lead.
