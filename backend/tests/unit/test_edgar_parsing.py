"""10-K HTML parsing, chunking and XBRL fact normalisation on small fixtures (no network)."""

import pytest

from app.edgar import facts as xbrl
from app.edgar.chunker import chunk_blocks, n_tokens
from app.edgar.parser import parse_filing, table_rows

FILLER = "The Company designs, manufactures and markets smartphones and personal computers. " * 6

HTML = f"""<html><body>
<div style="display:none"><ix:header>hidden xbrl header 123</ix:header></div>
<div>APPLE INC.</div>
<table>
 <tr><td>Item 1.</td><td>Business</td><td>1</td></tr>
 <tr><td>Item 1A.</td><td>Risk Factors</td><td>5</td></tr>
 <tr><td>Item 7.</td><td>Management's Discussion</td><td>20</td></tr>
 <tr><td>Item 8.</td><td>Financial Statements</td><td>30</td></tr>
</table>
<div><span style="font-weight:700">Item 1.</span><span>&#160;&#160;&#160;Business</span></div>
<div>Company <span>Background</span></div>
<p>{FILLER}</p>
<div>Apple Inc. | 2024 Form 10-K | 1</div>
<div><span>Item 1A.&#160;&#160;&#160;&#160;Risk Factors</span></div>
<p>{FILLER}</p>
<div>Apple Inc. | 2024 Form 10-K | 2</div>
<div>Item 7.    Management's Discussion and Analysis</div>
<p>See Item 8 of this Form 10-K for the financial statements and related notes in full.</p>
<p>{FILLER}</p>
<div>Apple Inc. | 2024 Form 10-K | 3</div>
<div>Item 8.    Financial Statements and Supplementary Data</div>
<div>CONSOLIDATED STATEMENTS OF OPERATIONS</div>
<div>(In millions, except number of shares)</div>
<table>
 <tr><td></td><td colspan="3">Years ended</td></tr>
 <tr><td></td><td>September 28,<br/>2024</td><td></td><td>September 30,<br/>2023</td></tr>
 <tr><td>Total net sales</td><td>$</td><td>391,035</td><td></td><td>$</td><td>383,285</td></tr>
 <tr><td>Other income/(expense), net</td><td></td><td>269</td><td></td><td></td><td>(565</td><td>)</td></tr>
 <tr><td>Gross margin percentage</td><td></td><td>46.2</td><td>%</td><td></td><td>44.1</td><td>%</td></tr>
</table>
<div>Apple Inc. | 2024 Form 10-K | 4</div>
<div>17</div>
<table><tr><td>•</td><td>A bullet laid out with a table.</td></tr></table>
</body></html>"""


def blocks():
    return parse_filing(HTML.encode())


class TestParser:
    def test_items_assigned_and_toc_ignored(self):
        b = blocks()
        items = list(dict.fromkeys(x.item for x in b))
        assert items == ["1", "1A", "7", "8"]

    def test_hidden_header_page_numbers_and_running_footer_dropped(self):
        text = " ".join(x.text for x in blocks())
        assert "hidden xbrl header" not in text
        assert "Form 10-K | 1" not in text
        assert " 17 " not in f" {text} "

    def test_cross_reference_is_not_a_heading(self):
        b = [x for x in blocks() if x.item == "7"]
        assert any(x.text.startswith("See Item 8 of this Form 10-K") for x in b)

    def test_inline_spans_joined_without_breaking_words(self):
        assert any(x.heading == "Company Background" for x in blocks())

    def test_financial_table_cleaned(self):
        table = next(x for x in blocks() if x.kind == "table")
        assert table.item == "8"
        assert table.table_title == "CONSOLIDATED STATEMENTS OF OPERATIONS"
        assert table.unit == "in millions"
        assert "| Total net sales | $391,035 | $383,285 |" in table.text
        assert "| Other income/(expense), net | 269 | (565) |" in table.text
        assert "| Gross margin percentage | 46.2% | 44.1% |" in table.text
        assert "|  | September 28, 2024 | September 30, 2023 |" in table.text

    def test_layout_table_becomes_text(self):
        assert any(x.kind == "text" and "A bullet laid out" in x.text for x in blocks())

    def test_header_rows_right_aligned(self):
        from lxml import html

        t = html.fromstring(
            "<table><tr><td>2024</td><td>2023</td></tr><tr><td>Revenue</td><td>5</td><td>4</td></tr></table>"
        )
        assert table_rows(t) == [["", "2024", "2023"], ["Revenue", "5", "4"]]


class TestChunker:
    def test_context_header_and_item_boundaries(self):
        chunks = chunk_blocks(blocks(), company="Apple Inc.", fiscal_year=2024)
        assert all(c.text.startswith("Apple Inc. · 10-K FY2024 · ") for c in chunks)
        table = next(c for c in chunks if c.chunk_type == "table")
        assert table.text.splitlines()[0] == (
            "Apple Inc. · 10-K FY2024 · Item 8. Financial Statements and Supplementary Data · "
            "CONSOLIDATED STATEMENTS OF OPERATIONS · in millions"
        )
        for c in chunks:  # no chunk spans two Items
            assert c.text.count("Item ") <= 3

    def test_long_prose_split_within_budget(self):
        from app.edgar.parser import Block

        long = [Block("text", FILLER * 8, "7", "Results")]
        chunks = chunk_blocks(long, company="X", fiscal_year=2024)
        assert len(chunks) > 1
        assert all(n_tokens(c.text) < 400 for c in chunks)


def fact(val, start, end, fy, form="10-K", fp="FY", accn="a"):
    return {"val": val, "start": start, "end": end, "fy": fy, "fp": fp, "form": form, "accn": accn}


FACTS = {
    "facts": {
        "us-gaap": {
            # NVIDIA-style: tag changes in FY2024; FY ends late January
            "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
                fact(26974e6, "2022-01-31", "2023-01-29", 2023, accn="acc23"),
                fact(26914e6, "2021-02-01", "2022-01-30", 2023, accn="acc23"),
                fact(7192e6, "2022-10-31", "2023-01-29", 2023, fp="Q4", accn="acc23"),
            ]}},
            "Revenues": {"units": {"USD": [
                fact(60922e6, "2023-01-30", "2024-01-28", 2024, accn="acc24"),
                fact(26974e6, "2022-01-31", "2023-01-29", 2024, accn="acc24"),
            ]}},
            "NetCashProvidedByUsedInOperatingActivities": {"units": {"USD": [
                fact(28090e6, "2023-01-30", "2024-01-28", 2024, accn="acc24"),
            ]}},
            "PaymentsToAcquireProductiveAssets": {"units": {"USD": [
                fact(1069e6, "2023-01-30", "2024-01-28", 2024, accn="acc24"),
            ]}},
            "Assets": {"units": {"USD": [
                {"val": 65728e6, "end": "2024-01-28", "fy": 2024, "fp": "FY", "form": "10-K", "accn": "acc24"},
            ]}},
        }
    }
}  # fmt: skip


class TestFacts:
    def test_fiscal_year_from_filings_not_calendar(self):
        fy = xbrl.fiscal_years_by_period_end(FACTS)
        from datetime import date

        assert fy[date(2024, 1, 28)] == 2024
        assert fy[date(2023, 1, 29)] == 2023  # first reported in the FY2023 10-K

    def test_concepts_merged_across_years_and_quarters_ignored(self):
        rows = {(r.metric, r.fiscal_year): r for r in xbrl.extract(FACTS)}
        assert rows[("revenue", 2024)].value == 60922e6
        assert rows[("revenue", 2024)].concept == "Revenues"
        assert rows[("revenue", 2023)].value == 26974e6
        assert rows[("revenue", 2023)].accession == "acc23"  # as originally reported
        assert all(r.value != 7192e6 for r in rows.values())

    def test_instant_and_derived_metrics(self):
        rows = {(r.metric, r.fiscal_year): r for r in xbrl.extract(FACTS)}
        assert rows[("total_assets", 2024)].value == 65728e6
        assert rows[("free_cash_flow", 2024)].value == 28090e6 - 1069e6

    def test_accession_fiscal_years(self):
        assert xbrl.accession_fiscal_years(FACTS) == {"acc23": 2023, "acc24": 2024}


def test_filing_without_item_headings_uses_its_own_headings():
    from app.edgar.parser import Block

    blocks = [Block("text", FILLER, "", "Fundamentals"), Block("text", FILLER, "", "Risk Factors")]
    chunks = chunk_blocks(blocks, company="Intel Corporation", fiscal_year=2025)
    assert [c.section_name for c in chunks] == ["Fundamentals", "Risk Factors"]
    assert chunks[1].text.startswith("Intel Corporation · 10-K FY2025 · Risk Factors\n")


# ── QA Phase C5: parser regression (unusual table layouts) ─────────────────

NFLX_HTML = """<html><body>
<div>Item 8. Financial Statements and Supplementary Data</div>
<div>CONSOLIDATED STATEMENTS OF OPERATIONS</div>
<div>(in thousands, except per share data)</div>
<table>
 <tr><td></td><td>2024</td><td></td><td>2023</td><td></td><td>2022</td></tr>
 <tr><td>Revenues</td><td>$</td><td>39,000,966</td><td></td><td>$</td><td>33,723,297</td>
     <td></td><td>$</td><td>31,615,550</td></tr>
 <tr><td>Interest and other income (expense)</td><td></td><td>(192,165</td><td>)</td>
     <td></td><td>(48,772</td><td>)</td><td></td><td>337,310</td></tr>
 <tr><td>Loss on extinguishment of debt</td><td></td><td>&#8212;</td><td></td>
     <td></td><td>&#8212;</td><td></td><td>$(</td><td>5,000</td><td>)</td></tr>
 <tr><td>Effective tax rate</td><td></td><td>13.3</td><td>%</td>
     <td></td><td>12.8</td><td>%</td><td></td><td>(4.5</td><td>)%</td></tr>
 <tr><td>Other</td><td></td><td>&#8211;</td><td></td><td></td><td>-</td><td></td><td></td><td>12</td></tr>
</table>
</body></html>"""


def nflx_table():
    return next(b for b in parse_filing(NFLX_HTML.encode()) if b.kind == "table")


class TestParserRegression:
    def test_thousands_unit_detected(self):
        t = nflx_table()
        assert t.unit == "in thousands"
        assert t.table_title == "CONSOLIDATED STATEMENTS OF OPERATIONS"
        assert "| Revenues | $39,000,966 | $33,723,297 | $31,615,550 |" in t.text

    def test_thousands_unit_in_chunk_header(self):
        chunk = chunk_blocks(parse_filing(NFLX_HTML.encode()), company="Netflix", fiscal_year=2024)
        table = next(c for c in chunk if c.chunk_type == "table")
        assert table.text.splitlines()[0].endswith("· in thousands")

    def test_parenthesised_negatives_split_across_cells(self):
        t = nflx_table()
        assert "| Interest and other income (expense) | (192,165) | (48,772) | 337,310 |" in t.text
        assert "| Effective tax rate | 13.3% | 12.8% | (4.5)% |" in t.text

    def test_dollar_paren_prefix_merged(self):
        assert "| Loss on extinguishment of debt | — | — | $(5,000) |" in nflx_table().text

    def test_dash_zero_cells_keep_their_column(self):
        rows = nflx_table().rows
        assert ["Other", "–", "-", "12"] in rows
        assert all(len(r) == len(rows[0]) for r in rows)

    @pytest.mark.parametrize(
        ("hint", "unit"),
        [
            ("(Dollars in millions)", "in millions"),
            ("(dollars in millions, except per share amounts)", "in millions"),
            ("($ in thousands)", "in thousands"),
            ("(In Millions)", "in millions"),
            ("(in billions)", "in billions"),
            ("(Amounts in thousands)", "in thousands"),
        ],
    )
    def test_unit_hint_variants(self, hint, unit):
        html_ = (
            f"<html><body><div>BALANCE SHEET DATA</div><div>{hint}</div><table>"
            "<tr><td></td><td>2024</td><td>2023</td></tr>"
            "<tr><td>Deposits</td><td>2,406</td><td>2,400</td></tr></table></body></html>"
        )
        assert next(b for b in parse_filing(html_) if b.kind == "table").unit == unit

    def test_unit_hint_inside_table_header(self):
        html_ = (
            "<html><body><table><tr><td>(In millions)</td><td>2024</td><td>2023</td></tr>"
            "<tr><td>Revenue</td><td>5,000</td><td>4,000</td></tr></table></body></html>"
        )
        assert next(b for b in parse_filing(html_) if b.kind == "table").unit == "in millions"

    def test_unit_hint_without_parentheses(self):
        html_ = (
            "<html><body><table><tr><td>In thousands</td><td>2024</td><td>2023</td></tr>"
            "<tr><td>Revenue</td><td>5,000</td><td>4,000</td></tr></table></body></html>"
        )
        assert next(b for b in parse_filing(html_) if b.kind == "table").unit == "in thousands"


def test_big_table_split_by_rows_repeats_header_and_keeps_every_row():
    from app.edgar.parser import Block, to_markdown

    rows = [["", "2024", "2023", "2022"]] + [
        [f"Segment line item number {i}", f"{i},{i:03d}", f"({i:03d})", "—"] for i in range(1, 120)
    ]
    block = Block("table", to_markdown(rows), "8", "Notes", "SEGMENT DATA", "in millions", rows)
    chunks = chunk_blocks([block], company="Netflix", fiscal_year=2024)
    assert len(chunks) > 1
    seen = []
    for c in chunks:
        assert c.chunk_type == "table"
        lines = c.text.splitlines()
        assert lines[0].endswith("SEGMENT DATA · in millions")
        assert lines[1] == "|  | 2024 | 2023 | 2022 |"  # header repeated in every piece
        seen += [ln for ln in lines[3:] if ln.startswith("| Segment")]
    assert seen == [ln for ln in to_markdown(rows).splitlines() if ln.startswith("| Segment")]


class TestFiscalYearRegressions:
    """QA Phase B: D-B1 (comparative shifted a year), D-B2 (wrong `fy` in SEC data),
    D-B3 (quarter-end balance taken as the year-end balance)."""

    @staticmethod
    def _facts(revenue: list[dict], assets: list[dict] | None = None) -> dict:
        concepts = {"Revenues": {"units": {"USD": revenue}}}
        if assets:
            concepts["Assets"] = {"units": {"USD": assets}}
        return {"facts": {"us-gaap": concepts}}

    def test_first_stored_year_is_not_the_previous_years_figure(self):
        # The oldest 10-K's comparative (FY2008) must stay FY2008, not become FY2009.
        facts = self._facts([
            fact(42.9e9, "2008-09-28", "2009-09-26", 2009, accn="a09"),
            fact(32.5e9, "2007-09-30", "2008-09-27", 2009, accn="a09"),
            fact(65.2e9, "2009-09-27", "2010-09-25", 2010, accn="a10"),
            fact(42.9e9, "2008-09-28", "2009-09-26", 2010, accn="a10"),
        ])  # fmt: skip
        rows = {(r.metric, r.fiscal_year): r.value for r in xbrl.extract(facts)}
        assert rows[("revenue", 2009)] == 42.9e9
        assert rows[("revenue", 2008)] == 32.5e9
        assert rows[("revenue", 2010)] == 65.2e9

    def test_wrong_fy_in_old_filings_follows_the_companys_convention(self):
        # NVIDIA-style: years end late January; two old filings state fy one too low.
        facts = self._facts([
            fact(3.5e9, "2010-02-01", "2011-01-30", 2010, accn="old11"),  # wrong fy
            fact(4.0e9, "2011-01-31", "2012-01-29", 2011, accn="old12"),  # wrong fy
            fact(27.0e9, "2022-01-31", "2023-01-29", 2023, accn="n23"),
            fact(60.9e9, "2023-01-30", "2024-01-28", 2024, accn="n24"),
            fact(130.5e9, "2024-01-29", "2025-01-26", 2025, accn="n25"),
        ])  # fmt: skip
        rows = {(r.metric, r.fiscal_year): r.value for r in xbrl.extract(facts)}
        assert rows[("revenue", 2011)] == 3.5e9
        assert rows[("revenue", 2012)] == 4.0e9
        assert rows[("revenue", 2024)] == 60.9e9
        assert xbrl.accession_fiscal_years(facts)["old11"] == 2011

    def test_retailer_convention_is_kept(self):
        # A "fiscal 2024" that ends 1 February 2025 keeps the company's own label.
        facts = self._facts([
            fact(106.6e9, "2024-02-04", "2025-02-01", 2024, accn="t24"),
            fact(107.4e9, "2023-01-29", "2024-02-03", 2023, accn="t23"),
        ])  # fmt: skip
        rows = {(r.metric, r.fiscal_year): r.value for r in xbrl.extract(facts)}
        assert rows[("revenue", 2024)] == 106.6e9

    def test_52_53_week_year_ending_in_early_january(self):
        facts = self._facts([
            fact(23.6e9, "2022-01-02", "2023-01-01", 2022, accn="x22"),
            fact(22.7e9, "2023-01-02", "2023-12-30", 2023, accn="x23"),
        ])  # fmt: skip
        rows = {(r.metric, r.fiscal_year): r.value for r in xbrl.extract(facts)}
        assert rows[("revenue", 2022)] == 23.6e9
        assert rows[("revenue", 2023)] == 22.7e9

    def test_quarter_end_balance_is_not_a_year_end_balance(self):
        facts = self._facts(
            [fact(27.6e9, "2016-01-01", "2016-12-31", 2016, accn="m16")],
            [
                {"val": 52.3e9, "end": "2016-03-31", "fy": 2016, "fp": "FY", "form": "10-K", "accn": "m16"},
                {"val": 65.0e9, "end": "2016-12-31", "fy": 2016, "fp": "FY", "form": "10-K", "accn": "m16"},
            ],
        )  # fmt: skip
        rows = {(r.metric, r.fiscal_year): r.value for r in xbrl.extract(facts)}
        assert rows[("total_assets", 2016)] == 65.0e9


def test_split_table_pieces_keep_the_year_header_row():
    """QA D-B4: a title row and a year row above the data; every piece needs the years."""
    from app.edgar.parser import Block, to_markdown

    rows = [["", "Year Ended", "", ""], ["", "2025", "2024", "2023"]]
    rows += [[f"Cash flow line {i} with a long descriptive label", f"{i},111", f"{i},222", f"{i},333"]
             for i in range(1, 160)]  # fmt: skip
    block = Block("table", to_markdown(rows), "8", "Cash flows", "CASH FLOWS", "in millions", rows)
    chunks = [
        c for c in chunk_blocks([block], company="Amazon.com, Inc.") if c.chunk_type == "table"
    ]
    assert len(chunks) > 1
    for c in chunks:
        assert "| 2025 | 2024 | 2023 |" in c.text.replace("  ", " ")


def test_per_share_figures_restated_for_stock_splits():
    """QA Phase E D-02: a 10-for-1 split between filings must not show as a 90 % EPS drop."""

    def eps(val, start, end, fy, accn):
        e = fact(val, start, end, fy, accn=accn)
        return e

    facts = {"facts": {"us-gaap": {
        "Revenues": {"units": {"USD": [
            fact(33.7e9, "2023-01-01", "2023-12-31", 2023, accn="f23"),
            fact(39.0e9, "2024-01-01", "2024-12-31", 2024, accn="f24"),
            fact(45.2e9, "2025-01-01", "2025-12-31", 2025, accn="f25"),
        ]}},
        "EarningsPerShareDiluted": {"units": {"USD/shares": [
            eps(12.03, "2023-01-01", "2023-12-31", 2023, "f23"),
            eps(19.83, "2024-01-01", "2024-12-31", 2024, "f24"),
            eps(12.03, "2023-01-01", "2023-12-31", 2024, "f24"),
            eps(2.53, "2025-01-01", "2025-12-31", 2025, "f25"),
            eps(1.983, "2024-01-01", "2024-12-31", 2025, "f25"),  # restated after the split
        ]}},
    }}}  # fmt: skip
    rows = {(r.metric, r.fiscal_year): r.value for r in xbrl.extract(facts)}
    assert rows[("eps_diluted", 2025)] == 2.53
    assert rows[("eps_diluted", 2024)] == pytest.approx(1.983)
    assert rows[("eps_diluted", 2023)] == pytest.approx(1.203)  # two filings back
    assert rows[("revenue", 2024)] == 39.0e9  # amounts are never adjusted


def test_split_table_keeps_header_when_title_row_has_a_day_number():
    """QA D-B4 (Amazon): "Year Ended December 31," has a digit but is still a header row."""
    from app.edgar.parser import Block, to_markdown

    rows = [["", "", "", "Year Ended December 31,"], ["", "2023", "2024", "2025"]]
    rows += [[f"Cash flow line {i} with a long descriptive label", f"({i},111)", f"{i},222", "—"]
             for i in range(1, 160)]  # fmt: skip
    block = Block("table", to_markdown(rows), "8", "Cash flows", "CASH FLOWS", "in millions", rows)
    chunks = [
        c for c in chunk_blocks([block], company="Amazon.com, Inc.") if c.chunk_type == "table"
    ]
    assert len(chunks) > 1
    assert all("| 2023 | 2024 | 2025 |" in c.text for c in chunks)
