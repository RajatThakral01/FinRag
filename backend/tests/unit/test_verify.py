"""Deterministic figure verification."""

import pytest

from app.pipeline.verify import extract_figures, verify_answer, verify_computations

INCOME_TABLE = {
    "chunk_id": "aapl_is",
    "text": (
        "Apple Inc. | 2024 | CONSOLIDATED STATEMENTS OF OPERATIONS (In millions)\n"
        "| Total net sales | 391,035 | 383,285 | 394,328 |\n"
        "| Research and development | 31,370 | 29,915 | 26,251 |\n"
        "| Net income | $ 93,736 | $ 96,995 | $ 99,803 |\n"
        "| Gross margin percentage | 46.2 % | 44.1 % | 43.3 % |"
    ),
}
NETFLIX_THOUSANDS = {"chunk_id": "nflx", "text": "| Revenues | $ 39,000,966 | $ 33,723,297 |"}
PROSE = {"chunk_id": "prose", "text": "Total net sales increased 2% or $7.8 billion during 2024."}


def status_of(result: dict) -> dict[str, str]:
    return {f["text"]: f["status"] for f in result["figures"]}


class TestExtract:
    @pytest.mark.parametrize(
        ("text", "value"),
        [
            ("$391,035 million", 391_035e6),
            ("$391.0 billion", 391.0e9),
            ("$7.8B", 7.8e9),
            ("391,035", 391_035),
            ("$2.9 thousand", 2.9e3),
        ],
    )
    def test_amounts(self, text, value):
        figs = extract_figures(f"It was {text} that year.")
        assert len(figs) == 1
        assert figs[0].kind == "amount"
        assert figs[0].value == pytest.approx(value)

    @pytest.mark.parametrize(
        ("text", "value", "kind"),
        [("2.02%", 2.02, "percent"), ("14 percent", 14, "percent"), ("50 bps", 0.5, "pp"),
         ("2.1 percentage points", 2.1, "pp"), ("1.5 pp", 1.5, "pp")],
    )  # fmt: skip
    def test_percents(self, text, value, kind):
        figs = extract_figures(f"Growth was {text}.")
        assert figs[0].kind == kind
        assert figs[0].value == pytest.approx(value)

    @pytest.mark.parametrize(
        "text",
        [
            "In fiscal 2024 the company",
            "see FY2024 results",
            "per Item 7 and Note 12",
            "the 10-K filing",
            "it has 3 segments",
            "in Q4 sales rose",
            "as cited [1][2] above",
        ],
    )
    def test_non_figures_skipped(self, text):
        assert extract_figures(text) == []

    def test_precision_sets_tolerance(self):
        coarse, fine = extract_figures("$391 billion and $391,035 million")
        assert coarse.tolerance > fine.tolerance


class TestVerify:
    def test_table_in_millions_matches_billions_prose(self):
        r = verify_answer("Net sales were $391.0 billion ($391,035 million).", [INCOME_TABLE], [])
        assert r["status"] == "verified"
        assert r["verified"] == 2

    def test_thousands_table(self):
        r = verify_answer("Netflix revenue was $39.0 billion in 2024.", [NETFLIX_THOUSANDS], [])
        assert r["status"] == "verified"

    def test_prose_with_scale_word(self):
        r = verify_answer("Sales grew by $7.8 billion.", [PROSE], [])
        assert r["status"] == "verified"

    def test_percent_from_table(self):
        r = verify_answer("Gross margin was 46.2%.", [INCOME_TABLE], [])
        assert r["status"] == "verified"

    def test_hallucinated_amount_is_unverified(self):
        r = verify_answer("Net income was $412.5 billion.", [INCOME_TABLE], [])
        assert r["status"] == "unverified"

    def test_wrong_rounding_is_unverified(self):
        r = verify_answer("Net sales were $395.0 billion.", [INCOME_TABLE], [])
        assert r["status"] == "unverified"

    def test_partial(self):
        r = verify_answer(
            "R&D was $31,370 million and SG&A was $27,601 million.", [INCOME_TABLE], []
        )
        assert r["status"] == "partial"
        assert status_of(r)["$27,601 million"] == "unverified"

    def test_computed_percent(self):
        comp = {
            "operation": "percent_change",
            "inputs": [{"label": "FY23", "value": 383_285}, {"label": "FY24", "value": 391_035}],
            "result": 2.02,
        }
        r = verify_answer("Net sales grew 2.02%.", [INCOME_TABLE], [comp])
        assert status_of(r)["2.02%"] == "computed"

    def test_percent_result_never_verifies_an_amount(self):
        comp = {"operation": "percent_change", "inputs": [], "result": 2.02}
        r = verify_answer("That added $2.0 billion.", [INCOME_TABLE], [comp])
        assert status_of(r)["$2.0 billion"] == "unverified"

    def test_year_in_source_does_not_verify_amount(self):
        # "2024" × 1e6 must not verify a made-up "$2.0 billion"
        r = verify_answer(
            "Revenue was $2.0 billion.", [{"chunk_id": "y", "text": "Fiscal 2024 2023"}], []
        )
        assert r["status"] == "unverified"

    def test_small_integers_in_source_not_scaled(self):
        r = verify_answer(
            "Revenue was $5.0 billion.", [{"chunk_id": "n", "text": "See Note 5."}], []
        )
        assert r["status"] == "unverified"

    def test_negative_parenthesised_source(self):
        src = {"chunk_id": "amzn", "text": "| Net income (loss) | 33,364 | (2,722) | 30,425 |"}
        r = verify_answer("Amazon had a net loss of $2,722 million in 2022.", [src], [])
        assert r["status"] == "verified"

    def test_figure_given_in_question(self):
        r = verify_answer(
            "Yes, it exceeded $250 billion.",
            [INCOME_TABLE],
            [],
            question="Did sales exceed $250 billion?",
        )
        assert status_of(r)["$250 billion"] == "given"

    def test_coarse_rounding_matches_nearby_source(self):
        # "$100 billion" is a fair rounding of 99,803 million
        r = verify_answer("Net income was about $100 billion in 2022.", [INCOME_TABLE], [])
        assert r["status"] == "verified"

    def test_no_figures(self):
        r = verify_answer("Apple reports five geographic segments.", [INCOME_TABLE], [])
        assert r["status"] == "no_figures"


class TestComputationInputs:
    def test_inputs_traced_to_sources(self):
        comps = verify_computations(
            [
                {
                    "operation": "ratio",
                    "inputs": [{"label": "ni", "value": 93_736}, {"label": "x", "value": 12_345}],
                    "result": 7.6,
                }
            ],
            [INCOME_TABLE],
        )
        assert comps[0]["inputs"][0]["source"] == "aapl_is"
        assert comps[0]["inputs"][1]["source"] is None
        assert comps[0]["inputs_verified"] is False
