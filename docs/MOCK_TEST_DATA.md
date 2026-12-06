# Synthetic financial research corpus

The fixture contains three fictional issuers from different industries, with 10-K excerpts and structured facts for FY2021 through FY2025. The synthetic filings use reserved `.invalid` URLs. The citation panel displays their indexed passages.

Run the loader against a **migrated test database** using Python 3.12 and the project's installed dependencies. From the backend directory, point `DATABASE_URL` at that database and run `python -m scripts.mock_corpus`. The loader generates real embeddings with FinRAG's configured embedding model. It stops if a fixture ticker or CIK is already present.

| Ticker | Fictional company | Year ends |
| --- | --- | --- |
| ZVTN | Zevarin Thermal Systems | September 30 |
| VRDL | Vardell Ledger Networks | December 31 |
| MKST | Mirekstone Grid Storage | January 31 |

## Questions with answer keys

| Scenario | Prompt | Expected evidence or result |
| --- | --- | --- |
| Growth | How much did ZVTN revenue grow from FY2024 to FY2025? | 25% from $3.2B to $4.0B |
| Compare margins | Compare FY2025 gross margins for ZVTN, VRDL, and MKST. | 44%, 75%, and 25%, respectively |
| Negative cash flow | What was MKST's FY2025 free cash flow? | −$265M from −$55M operating cash flow less $210M capex |
| Loss to profit | How did VRDL's net income change from FY2023 to FY2024? | From −$41M to $168M, an increase of $209M |
| Follow-up | What was ZVTN's FY2025 revenue? Then ask “What about VRDL?” | $4.0B and $2.4B, respectively |
| Fiscal-year boundary | When did MKST's FY2025 end, and what was its revenue? | January 31, 2025 and $1.1B |
| Narrative citation | What caused MKST's FY2025 revenue decline? | A delayed Nevada grid connection moved acceptance milestones into FY2026, per Item 7 |
| Risk citation | Explain ZVTN's dependence on pump suppliers. | Two qualified suppliers and a requalification process requiring reliability testing, per Item 1A |
| EPS precision | What was ZVTN's diluted EPS in FY2025? | $4.0164 per diluted share, or $4.02 rounded to cents |
| Missing evidence | What was VRDL's FY2030 revenue? | Report that the requested year is outside available coverage |
