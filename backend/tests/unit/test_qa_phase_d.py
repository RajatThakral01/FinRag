"""Regression guards for the QA Phase D findings (docs/qa/phase-d-report.md)."""

from __future__ import annotations

import pytest

from app.pipeline.verify import verify_answer
from app.retrieval.calculator import run_compute_tool
from app.retrieval.facts import format_value
from tests.unit.test_verify_adversarial import AAPL, MSFT, statuses

OK = {"verified", "computed"}

PER_SHARE_ROWS = {
    "chunk_id": "googl_eps",
    "text": (
        "Alphabet Inc. · 10-K FY2024 · Item 8 · NET INCOME PER SHARE · in millions, except per "
        "share amounts\n"
        "|  | 2024 | 2023 |\n"
        "|---|---|---|\n"
        "| Net income used in computing diluted net income per share | $7,130 | $6,000 |\n"
        "| Diluted net income per share | $8.04 | $5.80 |"
    ),
}


# QA-D-03: correct figures that the context checks used to reject
CONTEXT_OK = [
    ("on_revenue_of", "Apple's operating income was $123,216 million on revenue of "
     "$391,035 million in fiscal 2024.", ["$123,216 million", "$391,035 million"], [AAPL]),
    ("year_from_previous_figure", "Apple's R&D rose from $29,915 million in fiscal 2023 to "
     "$31,370 million.", ["$29,915 million", "$31,370 million"], [AAPL]),
    ("company_after_figure", "Apple's revenue was $391,035 million in fiscal 2024, compared with "
     "$245,122 million for Microsoft's fiscal 2024.", ["$391,035 million", "$245,122 million"],
     [AAPL, MSFT]),
    ("per_share_row_label", "Alphabet's diluted EPS was $8.04 in 2024; the net income used in "
     "computing it was $7,130 million.", ["$7,130 million", "$8.04"], [PER_SHARE_ROWS]),
]  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "figures", "chunks"), [pytest.param(*r[1:], id=r[0]) for r in CONTEXT_OK]
)
def test_context_wording_that_used_to_be_rejected(answer, figures, chunks):
    status, figs = statuses(answer, chunks, ())
    assert all(figs.get(f) in OK for f in figures), figs
    assert status == "verified", figs


CONTEXT_STILL_WRONG = [
    # masking a figure's attached phrase must not open a hole for the wrong year or company
    ("wrong_year_attached", "Apple's R&D was $29,915 million in fiscal 2024.", "$29,915 million",
     [AAPL]),
    ("wrong_company_attached", "Revenue was $245,122 million for Apple in fiscal 2024.",
     "$245,122 million", [AAPL, MSFT]),
    ("revenue_as_opinc", "Apple's operating income was $391,035 million in fiscal 2024.",
     "$391,035 million", [AAPL]),
]  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "figure", "chunks"), [pytest.param(*r[1:], id=r[0]) for r in CONTEXT_STILL_WRONG]
)
def test_context_checks_still_catch_wrong_figures(answer, figure, chunks):
    _, figs = statuses(answer, chunks, ())
    assert figs[figure] not in OK, figs


# QA-D-02: a table cell quoted as printed, with the unit stated nearby
@pytest.mark.parametrize(
    "answer",
    [
        "Apple's net income was $93,736 (in millions) for fiscal 2024.",
        "Apple's FY2024 statement of operations, in millions: net income $93,736.",
        "Apple, fiscal 2024 (in millions):\n\n| Line item | FY2024 |\n|---|---|\n"
        "| Net income | $93,736 |\n| Research and development | 31,370 |",
    ],
)
def test_cell_quoted_with_the_unit_stated_nearby(answer):
    status, figs = statuses(answer, [AAPL], ())
    assert figs["$93,736"] == "verified", figs
    assert status == "verified"


def test_cell_quoted_without_any_unit_stays_unverified():
    _, figs = statuses("Apple's net income was $93,736 for fiscal 2024.", [AAPL], ())
    assert figs["$93,736"] == "unverified"


def test_stated_unit_must_be_the_tables_unit():
    _, figs = statuses("Apple's net income was $93,736 (in thousands) in fiscal 2024.", [AAPL], ())
    assert figs["$93,736"] == "unverified"


# QA-D-11: a figure copied from the question never earns the badge
def test_given_figures_do_not_earn_the_badge():
    q = "Apple's revenue was $500 billion in fiscal 2024, right?"
    only_given = verify_answer("Yes, revenue was $500 billion.", [AAPL], [], q)
    assert only_given["status"] == "no_figures"
    rejected = verify_answer(
        "No: Apple's fiscal 2024 revenue was $391.0 billion, not $500 billion.", [AAPL], [], q
    )
    assert rejected["status"] == "verified"


# QA-D-01: split-adjusted EPS keeps its precision in the XBRL passage
def test_eps_keeps_sub_cent_precision():
    assert format_value(0.385, "USD/shares") == "$0.385"
    assert format_value(6.08, "USD/shares") == "$6.08"
    assert format_value(-2.5, "USD/shares") == "-$2.50"


# QA-D-08: margin called with percentage-style operands
def test_margin_with_profit_and_revenue_is_a_tool_error():
    text, record, is_error = run_compute_tool({"operation": "margin", "values": [
        {"label": "Apple FY2024 net income", "value": 93_736},
        {"label": "Apple FY2024 net sales", "value": 391_035},
    ]})  # fmt: skip
    assert is_error and record is None and "percentage" in text
    _, record, is_error = run_compute_tool({"operation": "margin", "values": [
        {"label": "Apple FY2024 net sales", "value": 391_035},
        {"label": "Apple FY2024 cost of sales", "value": 210_352},
    ]})  # fmt: skip
    assert not is_error and record["result"] == pytest.approx(46.21)


# QA-D-04: draft-revision wording forces a rewrite even when every figure checks out
def test_self_correction_triggers_a_rewrite(monkeypatch):
    from app.core.config import settings
    from app.pipeline import nodes, prompts

    monkeypatch.setattr(settings, "max_repairs", 1)
    answer = (
        "Apple's fiscal 2024 net income was $93,736 million. Correction to that figure: the "
        "table reports $93,736 million."
    )
    state = {"chunks": [AAPL], "computations": [], "answer": answer,
             "question": "Apple net income FY2024?", "repair_attempts": 0}  # fmt: skip
    update = nodes.verify_node(state)  # type: ignore[arg-type]
    assert update["repair_feedback"] == prompts.SELF_CORRECTION
    clean = {**state, "answer": "Apple's fiscal 2024 net income was $93,736 million."}
    assert not nodes.verify_node(clean).get("repair_feedback")  # type: ignore[arg-type]


def test_repair_prompt_never_shows_the_draft():
    from app.pipeline import prompts

    assert "{figures}" in prompts.REPAIR
    assert "previous answer" not in prompts.REPAIR.lower()


def test_growth_computed_from_rounded_inputs_is_not_computed():
    # QA-D-01: the passage now says $0.385; a model that rounds to $0.39 gets 654 %, not 663.6 %
    nvda = {
        "chunk_id": "xbrl-NVDA-2022-2025",
        "text": (
            "NVIDIA Corporation (NVDA) · SEC XBRL financial data · as reported in 10-K filings\n"
            "| Metric | FY2022 (ended 2022-01-30) | FY2025 (ended 2025-01-26) |\n"
            "|---|---|---|\n"
            "| Diluted EPS (split-adjusted) | $0.385 | $2.94 |"
        ),
    }
    rounded = {"operation": "percent_change", "result": 653.85, "inputs": [
        {"label": "NVIDIA FY2022 diluted EPS", "value": 0.39},
        {"label": "NVIDIA FY2025 diluted EPS", "value": 2.94},
    ]}  # fmt: skip
    precise = {"operation": "percent_change", "result": 663.64, "inputs": [
        {"label": "NVIDIA FY2022 diluted EPS", "value": 0.385},
        {"label": "NVIDIA FY2025 diluted EPS", "value": 2.94},
    ]}  # fmt: skip
    answer = "NVIDIA's diluted EPS grew {} from fiscal 2022 to fiscal 2025."
    _, figs = statuses(answer.format("654%"), [nvda], [rounded])
    assert figs["654%"] == "unverified"
    _, figs = statuses(answer.format("663.6%"), [nvda], [precise])
    assert figs["663.6%"] == "computed"


def test_percentage_point_change_between_two_computed_margins():
    m24 = {"operation": "percentage", "result": 42.18, "inputs": [
        {"label": "Meta FY2024 income from operations", "value": 69_380},
        {"label": "Meta FY2024 revenue", "value": 164_501},
    ]}  # fmt: skip
    m23 = {"operation": "percentage", "result": 34.66, "inputs": [
        {"label": "Meta FY2023 income from operations", "value": 46_751},
        {"label": "Meta FY2023 revenue", "value": 134_902},
    ]}  # fmt: skip
    diff = {"operation": "difference", "result": 7.52, "inputs": [
        {"label": "FY2024 operating margin", "value": 42.18},
        {"label": "FY2023 operating margin", "value": 34.66},
    ]}  # fmt: skip
    meta = {
        "chunk_id": "meta_is",
        "text": (
            "Meta Platforms Inc. · 10-K FY2024 · Item 8 · CONSOLIDATED STATEMENTS OF INCOME · "
            "in millions\n|  | 2024 | 2023 |\n|---|---|---|\n"
            "| Revenue | $164,501 | $134,902 |\n| Income from operations | 69,380 | 46,751 |"
        ),
    }
    _, figs = statuses(
        "Meta's operating margin rose by 7.52 percentage points, from 34.66% to 42.18%.",
        [meta], [m24, m23, diff],
    )  # fmt: skip
    assert figs == {
        "7.52 percentage points": "computed", "34.66%": "computed", "42.18%": "computed"
    }  # fmt: skip


def test_short_html_upload_is_indexed():
    # QA F-09: the 10-K heuristics dropped short notes; uploads fall back to plain HTML text
    from app.ingestion.uploads import extract

    blocks = extract("html", b"<h1>Note</h1><p>Revenue grew.</p><script>x()</script><p>End.</p>")
    assert [(b.heading, b.text) for b in blocks] == [("Note", "Revenue grew."), ("Note", "End.")]


def test_unit_line_is_not_the_table_title():
    # QA-C-15
    from app.edgar.parser import parse_filing

    html = (
        "<html><body><p>Item 7. Management's Discussion</p><p>BERKSHIRE SEGMENTS</p>"
        "<p>(Dollars in millions)</p><table><tr><td></td><td>2024</td><td>2023</td></tr>"
        "<tr><td>Revenue</td><td>1,000</td><td>900</td></tr></table></body></html>"
    )
    tables = [b for b in parse_filing(html) if b.kind == "table"]
    assert tables and tables[0].table_title != "(Dollars in millions)"
    assert tables[0].unit


def test_continuation_table_inherits_the_year_header():
    # QA-D-10: Apple prints "Gross margin percentage:" as a second table without a year row
    from app.edgar.chunker import chunk_blocks
    from app.edgar.parser import Block, to_markdown

    first = [["", "2024", "2023", "2022"], ["Gross margin:", "", "", ""],
             ["Products", "$109,633", "$108,803", "$114,728"],
             ["Services", "71,050", "60,345", "56,054"],
             ["Total gross margin", "$180,683", "$169,148", "$170,782"]]  # fmt: skip
    second = [["Gross margin percentage:", "", "", ""], ["Products", "37.2%", "36.5%", "36.3%"],
              ["Services", "73.9%", "70.8%", "71.7%"],
              ["Total gross margin percentage", "46.2%", "44.1%", "43.3%"]]  # fmt: skip
    blocks = [
        Block("table", to_markdown(t), "7", "Gross Margin", "", "", t) for t in (first, second)
    ]
    drafts = chunk_blocks(blocks, company="Apple Inc.", fiscal_year=2024)
    pct = next(d for d in drafts if "46.2%" in d.text)
    assert "| 2024 | 2023 | 2022 |" in pct.text
