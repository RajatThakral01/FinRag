"""
QA Phase C3: adversarial tests for the deterministic figure verifier.

Every answer below contains one deliberately wrong figure and one correct figure. The wrong
figure must come out `unverified` (and the answer must not be "verified" overall); the correct
figure must still pass. Known verifier misses are kept as strict xfails tagged QA-C-NN so the
suite stays green while the defect stays visible (see docs/qa/phase-c-report.md).
"""

from __future__ import annotations

import pytest

from app.pipeline.verify import verify_answer, verify_computations

OK = {"verified", "computed", "given"}

# ── sources ─────────────────────────────────────────────────────────────────

AAPL = {  # a 10-K table chunk, as the chunker writes it
    "chunk_id": "aapl_is",
    "text": (
        "Apple Inc. · 10-K FY2024 · Item 8. Financial Statements and Supplementary Data · "
        "CONSOLIDATED STATEMENTS OF OPERATIONS · in millions\n"
        "|  | September 28, 2024 | September 30, 2023 | September 24, 2022 |\n"
        "|---|---|---|---|\n"
        "| Total net sales | $391,035 | $383,285 | $394,328 |\n"
        "| Research and development | 31,370 | 29,915 | 26,251 |\n"
        "| Operating income | 123,216 | 114,301 | 119,437 |\n"
        "| Net income | $93,736 | $96,995 | $99,803 |\n"
        "| Gross margin percentage | 46.2% | 44.1% | 43.3% |"
    ),
}
MSFT = {
    "chunk_id": "msft_is",
    "text": (
        "Microsoft Corporation · 10-K FY2024 · Item 8 · INCOME STATEMENTS · in millions\n"
        "|  | 2024 | 2023 |\n"
        "| Total revenue | $245,122 | $211,915 |\n"
        "| Net income | $88,136 | $72,361 |"
    ),
}
NFLX = {  # Netflix reports in thousands
    "chunk_id": "nflx_is",
    "text": (
        "Netflix, Inc. · 10-K FY2024 · Item 8 · CONSOLIDATED STATEMENTS OF OPERATIONS · "
        "in thousands\n"
        "|  | 2024 | 2023 |\n"
        "| Revenues | $39,000,966 | $33,723,297 |"
    ),
}
XBRL = {  # shape produced by app.retrieval.facts.facts_document
    "chunk_id": "xbrl-AAPL-2023-2024",
    "text": (
        "Apple Inc. (AAPL) · SEC XBRL financial data · as reported in 10-K filings\n"
        "| Metric | FY2023 (ended 2023-09-30) | FY2024 (ended 2024-09-28) |\n"
        "|---|---|---|\n"
        "| Revenue | $383,285 million | $391,035 million |\n"
        "| Net income | $96,995 million | $93,736 million |\n"
        "| Diluted EPS | $6.13 | $6.08 |"
    ),
}
NOTE = {
    "chunk_id": "aapl_tax",
    "text": "See Note 12 for details. The effective tax rate was 21.5% in 2024.",
}
AMZN = {"chunk_id": "amzn_is", "text": "in millions\n| Net income (loss) | 30,425 | (2,722) |"}

ALL = [AAPL, MSFT, NFLX, XBRL, NOTE, AMZN]


def comp(operation: str, inputs: list[float], result: float) -> dict:
    return {
        "operation": operation,
        "inputs": [{"label": f"v{i}", "value": v} for i, v in enumerate(inputs)],
        "result": result,
    }


PCT_CHANGE_SALES = comp("percent_change", [383_285, 391_035], 2.02)
PCT_CHANGE_MARGIN = comp("percent_change", [44.1, 46.2], 4.76)  # relative change, not pp
DIFF_MARGIN = comp("difference", [46.2, 44.1], 2.1)  # the pp change
DIFF_SALES = comp("difference", [391_035, 383_285], 7_750)


def statuses(answer: str, chunks=None, comps=()) -> tuple[str, dict[str, str]]:
    r = verify_answer(answer, ALL if chunks is None else chunks, list(comps))
    return r["status"], {f["text"]: f["status"] for f in r["figures"]}


def xfail(defect: str, why: str):
    return pytest.mark.xfail(strict=True, reason=f"{defect}: {why}")


# ── wrong figures ───────────────────────────────────────────────────────────
# (id, answer, wrong figure as extracted, correct figure, chunks, computations, marks)

# Defects QA-C-01…10 were fixed in the verifier rewrite (they were strict xfails here).
S1_SCALE = S1_SCALE_COMP = S1_CONTEXT = S1_PCT_ANY = S1_PP_DROPPED = ()
S1_MINUS_DROPPED = S1_SIGN = S1_PP_VS_PCT = S3_COARSE = ()

WRONG = [
    # C3-01 off by 1 %
    ("off_1pct_billions", "Net sales were $387.1 billion; R&D was $31.4 billion.",
     "$387.1 billion", "$31.4 billion", None, (), ()),
    ("off_1pct_millions", "Net sales were $394,945 million and net income $93,736 million.",
     "$394,945 million", "$93,736 million", None, (), ()),
    # C3-02 off by 0.1 % when the source is precise
    ("off_0.1pct_millions", "Net sales were $391,426 million; R&D was $31,370 million.",
     "$391,426 million", "$31,370 million", None, (), ()),
    ("off_0.1pct_billions_2dp", "Net sales were $391.43 billion; net income $93.74 billion.",
     "$391.43 billion", "$93.74 billion", None, (), ()),
    ("off_0.1pct_net_income", "Net income was $93.83 billion on sales of $391.0 billion.",
     "$93.83 billion", "$391.0 billion", None, (), ()),
    # C3-03 ×1,000 scale
    ("scale_x1000_down", "Net sales were $391.0 million; R&D was $31.4 billion.",
     "$391.0 million", "$31.4 billion", None, (), S1_SCALE),
    ("scale_x1000_up", "Net sales were $391,035 billion; R&D was $31.4 billion.",
     "$391,035 billion", "$31.4 billion", None, (), S1_SCALE),
    ("scale_dropped_unit", "Net sales were $391,035; R&D was $31.4 billion.",
     "$391,035", "$31.4 billion", None, (), S1_SCALE),
    ("scale_eps_as_billions", "Diluted EPS was $6.08 billion; revenue $391.0 billion.",
     "$6.08 billion", "$391.0 billion", [XBRL], (), S1_SCALE),
    # C3-04 ×1,000,000 scale
    ("scale_x1e6_down", "Net sales were $391.0 thousand; R&D was $31.4 billion.",
     "$391.0 thousand", "$31.4 billion", None, (), S1_SCALE),
    ("scale_x1e6_up", "Net sales were $391.0 trillion; R&D was $31.4 billion.",
     "$391.0 trillion", "$31.4 billion", None, (), S1_SCALE),
    ("scale_computed", "Net sales rose $7.75 million to $391.0 billion.",
     "$7.75 million", "$391.0 billion", [AAPL], [DIFF_SALES], S1_SCALE_COMP),
    # C3-11 units mixup: Netflix reports in thousands
    ("nflx_thousands_as_millions_t", "Netflix revenue was $39.0 trillion, up from $33.7 billion.",
     "$39.0 trillion", "$33.7 billion", [NFLX], (), S1_SCALE),
    ("nflx_thousands_as_millions_m", "Netflix revenue was $39,000,966 million (2023: $33.7 billion).",
     "$39,000,966 million", "$33.7 billion", [NFLX], (), S1_SCALE),
    ("nflx_thousands_as_dollars", "Netflix revenue was $39,000,966 (2023: $33.7 billion).",
     "$39,000,966", "$33.7 billion", [NFLX], (), S1_SCALE),
    # C3-05 a different fiscal year's value
    ("wrong_year_table", "Apple's FY2024 net sales were $383.3 billion and net income $93.7 billion.",
     "$383.3 billion", "$93.7 billion", [AAPL], (), S1_CONTEXT),
    ("wrong_year_xbrl", "FY2024 net income was $96,995 million on revenue of $391,035 million.",
     "$96,995 million", "$391,035 million", [XBRL], (), S1_CONTEXT),
    # C3-06 the other company's value in a comparison
    ("swapped_company",
     "Microsoft's FY2024 revenue was $391.0 billion; Apple's net income was $93.7 billion.",
     "$391.0 billion", "$93.7 billion", [AAPL, MSFT], (), S1_CONTEXT),
    # C3-10 coincidental match in an unrelated context
    ("coincidental_amount", "Apple held $29.9 billion in cash; net sales were $391.0 billion.",
     "$29.9 billion", "$391.0 billion", [AAPL], (), S1_CONTEXT),
    ("coincidental_note_number", "Operating margin was 12% and the tax rate 21.5%.",
     "12%", "21.5%", [NOTE], (), S1_PCT_ANY),
    ("coincidental_date_digits", "Net margin was 28% on revenue of $391,035 million.",
     "28%", "$391,035 million", [XBRL], (), S1_PCT_ANY),
    ("coincidental_eps_as_percent", "Revenue grew 6.08% to $391,035 million.",
     "6.08%", "$391,035 million", [XBRL], (), S1_PCT_ANY),
    # C3-07 wrong sign
    ("wrong_sign_loss", "Apple had an operating loss of $123.2 billion on sales of $391.0 billion.",
     "$123.2 billion", "$391.0 billion", [AAPL], (), S1_SIGN),
    ("wrong_sign_decline", "Net sales fell 2.02% to $391.0 billion.",
     "2.02%", "$391.0 billion", [AAPL], [PCT_CHANGE_SALES], S1_SIGN),
    ("ascii_minus_dropped", "Net sales changed by -12.4% to $391.0 billion.",
     "-12.4%", "$391.0 billion", [AAPL], (), S1_MINUS_DROPPED),
    # C3-08 % vs percentage points
    ("pp_spelled_out_dropped", "Gross margin rose 9.9 percentage points to 46.2%.",
     "9.9 percentage points", "46.2%", [AAPL], (), S1_PP_DROPPED),
    ("relative_change_as_pp", "Gross margin rose 4.8 pp to 46.2%.",
     "4.8 pp", "46.2%", [AAPL], [PCT_CHANGE_MARGIN], S1_PP_VS_PCT),
    ("pp_change_as_percent", "Gross margin rose 2.1% to 46.2%.",
     "2.1%", "46.2%", [AAPL], [DIFF_MARGIN], ()),
    # C3-09 over-rounding
    ("over_rounded_400", "Net sales were $400 billion; net income $93.7 billion.",
     "$400 billion", "$93.7 billion", [AAPL], (), ()),
    ("over_rounded_390", "Net sales were $390 billion; net income $93.7 billion.",
     "$390 billion", "$93.7 billion", [AAPL], (), ()),
    ("over_rounded_0.4T", "Net sales were $0.4 trillion; net income $93.7 billion.",
     "$0.4 trillion", "$93.7 billion", [AAPL], (), S3_COARSE),
    # C3-12 a number split across text
    ("split_number", "Net sales were $391 .0 billion; net income $93.7 billion.",
     "$391", "$93.7 billion", [AAPL], (), ()),
]  # fmt: skip


def _params(rows):
    return [pytest.param(*r[1:6], marks=r[6], id=r[0]) for r in rows]


@pytest.mark.parametrize(("answer", "wrong", "right", "chunks", "comps"), _params(WRONG))
def test_wrong_figure_is_flagged(answer, wrong, right, chunks, comps):
    status, figs = statuses(answer, chunks, comps)
    assert wrong in figs, f"wrong figure {wrong!r} was not extracted at all: {figs}"
    assert figs[wrong] == "unverified", figs
    assert status != "verified"


@pytest.mark.parametrize(
    ("answer", "wrong", "right", "chunks", "comps"),
    [pytest.param(*r[1:6], id=r[0]) for r in WRONG],  # no xfail: must hold for every case
)
def test_correct_figure_in_same_answer_still_passes(answer, wrong, right, chunks, comps):
    _, figs = statuses(answer, chunks, comps)
    assert figs.get(right) in OK, figs


# ── legitimate formats must pass ────────────────────────────────────────────

LEGIT = [
    ("billions_1dp", "Net sales were $391.0 billion.", "$391.0 billion", [AAPL], (), ()),
    ("millions_exact", "Net sales were $391,035 million.", "$391,035 million", [AAPL], (), ()),
    ("millions_no_dollar", "Net sales were 391,035 million.", "391,035 million", [AAPL], (), ()),
    ("approx_sign", "Net sales were ≈$391B.", "$391B", [AAPL], (), ()),
    ("tilde", "Net sales were ~$391 billion.", "$391 billion", [AAPL], (), ()),
    ("suffix_B", "Net sales were $391.0B.", "$391.0B", [AAPL], (), ()),
    ("suffix_bn", "Net sales were $391.0bn.", "$391.0bn", [AAPL], (), ()),
    ("space_after_dollar", "Net sales were $ 391.0 billion.", "$ 391.0 billion", [AAPL], (), ()),
    ("billions_2dp", "Net sales were $391.04 billion.", "$391.04 billion", [AAPL], (), ()),
    ("trillions_2dp", "Net sales were $0.39 trillion.", "$0.39 trillion", [AAPL], (), ()),
    ("citation_marker", "Net sales were $391.0 billion[1][2].", "$391.0 billion", [AAPL], (), ()),
    ("percent", "The effective tax rate was 21.5%.", "21.5%", [NOTE], (), ()),
    ("percent_word", "The effective tax rate was 21.5 percent.", "21.5 percent", [NOTE], (), ()),
    ("table_percent", "Gross margin was 46.2%.", "46.2%", [AAPL], (), ()),
    ("parenthesised_loss", "Amazon lost $2.7 billion in 2022.", "$2.7 billion", [AMZN], (), ()),
    ("netflix_thousands", "Netflix revenue was $39.0 billion.", "$39.0 billion", [NFLX], (), ()),
    ("netflix_thousands_m", "Netflix revenue was $39,001 million.", "$39,001 million", [NFLX], (), ()),
    ("xbrl_millions", "Revenue was $391,035 million.", "$391,035 million", [XBRL], (), ()),
    ("xbrl_billions", "Revenue was $391.0 billion.", "$391.0 billion", [XBRL], (), ()),
    ("eps", "Diluted EPS was $6.08.", "$6.08", [XBRL], (), ()),
    ("computed_growth", "Net sales grew 2.02%.", "2.02%", [AAPL], [PCT_CHANGE_SALES], ()),
    ("computed_growth_1dp", "Net sales grew 2.0%.", "2.0%", [AAPL], [PCT_CHANGE_SALES], ()),
    ("computed_difference", "Net sales rose $7.75 billion.", "$7.75 billion", [AAPL], [DIFF_SALES], ()),
    ("pp_from_difference", "Gross margin rose 2.1 pp.", "2.1 pp", [AAPL], [DIFF_MARGIN], ()),
]  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "figure", "chunks", "comps"),
    [pytest.param(*r[1:5], marks=r[5], id=r[0]) for r in LEGIT],
)
def test_legitimate_format_passes(answer, figure, chunks, comps):
    status, figs = statuses(answer, chunks, comps)
    assert figs.get(figure) in OK, figs
    assert status == "verified"


def test_mixed_answer_reports_partial_not_verified():
    status, figs = statuses(
        "Net sales were $391.0 billion, net income $93.7 billion and R&D $35.0 billion.", [AAPL]
    )
    assert status == "partial"
    assert figs["$35.0 billion"] == "unverified"
    assert figs["$391.0 billion"] == figs["$93.7 billion"] == "verified"


# ── computations ────────────────────────────────────────────────────────────


class TestComputationOperands:
    def test_invented_operand_flagged(self):
        comps = verify_computations([comp("percent_change", [383_285, 395_000], 3.06)], [AAPL])
        assert comps[0]["inputs"][0]["source"] == "aapl_is"
        assert comps[0]["inputs"][1]["source"] is None
        assert comps[0]["inputs_verified"] is False

    def test_operand_off_by_one_unit_flagged(self):
        comps = verify_computations([comp("difference", [391_036, 383_285], 7_751)], [AAPL])
        assert comps[0]["inputs_verified"] is False

    def test_operands_from_two_companies_traced_separately(self):
        comps = verify_computations([comp("ratio", [391_035, 245_122], 1.5953)], [AAPL, MSFT])
        assert [i["source"] for i in comps[0]["inputs"]] == ["aapl_is", "msft_is"]
        assert comps[0]["inputs_verified"] is True

    def test_percent_result_does_not_verify_an_amount(self):
        _, figs = statuses("That is $2.02 billion.", [AAPL], [PCT_CHANGE_SALES])
        assert figs["$2.02 billion"] == "unverified"


# ── legitimate wording that context checks must not reject ──────────────────

CASHFLOW = {
    "chunk_id": "aapl_cf",
    "text": (
        "Apple Inc. · 10-K FY2024 · Item 8 · CONSOLIDATED STATEMENTS OF CASH FLOWS · in millions\n"
        "|  | September 28, 2024 | September 30, 2023 |\n"
        "|---|---|---|\n"
        "| Payments for acquisition of property, plant and equipment | (9,447) | (10,959) |"
    ),
}
PCT_CHANGE_DOWN = comp("percent_change", [394_328, 383_285], -2.8)

CONTEXT_OK = [
    ("respectively", "Apple and Microsoft reported revenue of $391.0 billion and $245.1 billion, "
     "respectively, in fiscal 2024.", ["$391.0 billion", "$245.1 billion"], [AAPL, MSFT], ()),
    ("up_from_prior_year", "Apple's FY2024 net sales were $391.0 billion, up 2.0% from "
     "$383.3 billion.", ["$391.0 billion", "$383.3 billion"], [AAPL], [PCT_CHANGE_SALES]),
    ("years_attached", "Net sales rose from $383.3 billion in fiscal 2023 to $391.0 billion in "
     "fiscal 2024.", ["$383.3 billion", "$391.0 billion"], [AAPL], ()),
    ("pronoun_next_sentence", "Apple's FY2024 net sales were $391.0 billion. Its net income was "
     "$93.7 billion.", ["$391.0 billion", "$93.7 billion"], [AAPL, MSFT], ()),
    ("capex_outflow", "Apple's capital expenditures were $9.4 billion in fiscal 2024.",
     ["$9.4 billion"], [CASHFLOW], ()),
    ("decline_after", "Net sales fell 2.8% in fiscal 2023 to $383.3 billion.",
     ["2.8%", "$383.3 billion"], [AAPL], [PCT_CHANGE_DOWN]),
    ("decline_noun_after", "That was a 2.8% decline.", ["2.8%"], [AAPL], [PCT_CHANGE_DOWN]),
    ("fy_short", "FY24 net income was $93.7 billion.", ["$93.7 billion"], [AAPL], ()),
    ("both_companies_compare", "Microsoft's revenue of $245.1 billion trailed Apple's "
     "$391.0 billion.", ["$245.1 billion", "$391.0 billion"], [AAPL, MSFT], ()),
]  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "figures", "chunks", "comps"),
    [pytest.param(*r[1:], id=r[0]) for r in CONTEXT_OK],
)
def test_context_checks_accept_legitimate_wording(answer, figures, chunks, comps):
    status, figs = statuses(answer, chunks, comps)
    assert all(figs.get(f) in OK for f in figures), figs
    assert status == "verified", figs


def test_cagr_result_is_computed_and_years_operand_needs_no_source():
    cagr = comp("cagr", [394_328, 391_035, 2], -0.42)
    comps = verify_computations([cagr], [AAPL])
    assert comps[0]["inputs_verified"] is True
    _, figs = statuses("Net sales declined at a 0.42% compound annual rate.", [AAPL], [cagr])
    assert figs["0.42%"] == "computed"
