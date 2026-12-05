"""Calculator: deterministic arithmetic behind the compute tool."""

import pytest

# ============================================================
# 1A — calculator.compute()
# ============================================================
from app.retrieval.calculator import compute


class TestCalculator:
    def test_percent_change_positive(self):
        vals = [{"label": "old", "value": 100}, {"label": "new", "value": 150}]
        assert compute("percent_change", vals) == 50.0

    def test_percent_change_negative(self):
        vals = [{"label": "old", "value": 150}, {"label": "new", "value": 100}]
        assert compute("percent_change", vals) == -33.33

    def test_percent_change_zero_base(self):
        vals = [{"label": "old", "value": 0}, {"label": "new", "value": 100}]
        with pytest.raises(ValueError, match="base of 0"):
            compute("percent_change", vals)

    def test_difference(self):
        vals = [{"label": "a", "value": 391}, {"label": "b", "value": 383}]
        assert compute("difference", vals) == 8

    def test_sum(self):
        vals = [
            {"label": "a", "value": 10},
            {"label": "b", "value": 20},
            {"label": "c", "value": 30},
        ]
        assert compute("sum", vals) == 60.0

    def test_average(self):
        vals = [
            {"label": "a", "value": 10},
            {"label": "b", "value": 20},
            {"label": "c", "value": 30},
        ]
        assert compute("average", vals) == 20.0

    def test_ratio(self):
        vals = [{"label": "num", "value": 391}, {"label": "den", "value": 2}]
        assert compute("ratio", vals) == 195.5

    def test_ratio_zero_denominator(self):
        vals = [{"label": "num", "value": 100}, {"label": "den", "value": 0}]
        with pytest.raises(ValueError, match="denominator of 0"):
            compute("ratio", vals)

    def test_margin(self):
        vals = [{"label": "revenue", "value": 100}, {"label": "cogs", "value": 70}]
        assert compute("margin", vals) == 30.0

    def test_margin_zero_base(self):
        vals = [{"label": "revenue", "value": 0}, {"label": "cogs", "value": 10}]
        with pytest.raises(ValueError, match="base of 0"):
            compute("margin", vals)

    def test_max_returns_dict_with_highest(self):
        vals = [
            {"label": "A", "value": 100},
            {"label": "B", "value": 500},
            {"label": "C", "value": 250},
        ]
        result = compute("max", vals)
        assert isinstance(result, dict)
        assert result["label"] == "B"
        assert result["value"] == 500

    def test_min_returns_dict_with_lowest(self):
        vals = [
            {"label": "A", "value": 100},
            {"label": "B", "value": 500},
            {"label": "C", "value": 250},
        ]
        result = compute("min", vals)
        assert isinstance(result, dict)
        assert result["label"] == "A"
        assert result["value"] == 100

    def test_unsupported_operation(self):
        vals = [{"label": "a", "value": 5}, {"label": "b", "value": 3}]
        with pytest.raises(ValueError, match="Unsupported operation"):
            compute("multiply", vals)

    def test_percentage_part_of_whole(self):
        vals = [{"label": "net income", "value": 93_736}, {"label": "revenue", "value": 391_035}]
        assert compute("percentage", vals) == 23.97

    def test_binary_op_rejects_wrong_arity(self):
        vals = [{"label": "a", "value": 1}, {"label": "b", "value": 2}, {"label": "c", "value": 3}]
        with pytest.raises(ValueError, match="exactly 2 values"):
            compute("percent_change", vals)

    def test_empty_values_rejected(self):
        with pytest.raises(ValueError, match="No values"):
            compute("sum", [])

    def test_percent_change_negative_base_uses_magnitude(self):
        # Amazon 2022 operating loss (2,722) → 2023 income 30,425: growth is positive
        vals = [{"label": "2022", "value": -2722}, {"label": "2023", "value": 30425}]
        assert compute("percent_change", vals) > 0


class TestComputeTool:
    def test_success_returns_record(self):
        from app.retrieval.calculator import run_compute_tool

        text, record, is_error = run_compute_tool(
            {"operation": "percent_change", "values": [
                {"label": "FY23", "value": 383_285}, {"label": "FY24", "value": 391_035}]}
        )  # fmt: skip
        assert not is_error
        assert "2.02%" in text
        assert record["result"] == 2.02
        assert record["inputs"][0]["value"] == 383_285

    def test_error_is_reported_not_raised(self):
        from app.retrieval.calculator import run_compute_tool

        text, record, is_error = run_compute_tool({"operation": "ratio", "values": [
            {"label": "a", "value": 1}, {"label": "b", "value": 0}]})  # fmt: skip
        assert is_error and record is None
        assert text.startswith("Error:")

    def test_max_record_has_winner_label(self):
        from app.retrieval.calculator import run_compute_tool

        _, record, _ = run_compute_tool({"operation": "max", "values": [
            {"label": "Apple R&D", "value": 31_370}, {"label": "Meta R&D", "value": 43_873}]})  # fmt: skip
        assert record["result_label"] == "Meta R&D"

    def test_tool_schema_is_strict(self):
        from app.retrieval.calculator import COMPUTE_TOOL, OPERATIONS

        assert COMPUTE_TOOL["strict"] is True
        assert COMPUTE_TOOL["input_schema"]["additionalProperties"] is False
        assert set(COMPUTE_TOOL["input_schema"]["properties"]["operation"]["enum"]) == set(
            OPERATIONS
        )
