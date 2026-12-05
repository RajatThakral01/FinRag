"""
Deterministic arithmetic, exposed to Claude as the `compute` tool.

The model chooses the operation and supplies labelled figures taken from the
filings; the math always happens here, never in the model.
"""

from __future__ import annotations

import math
import re
from typing import Any

# Operand order for binary operations (the tool description repeats this):
#   percent_change : [old, new]          → (new − old) / old × 100
#   difference     : [a, b]              → a − b
#   ratio          : [numerator, denominator] → numerator / denominator
#   percentage     : [part, whole]       → part / whole × 100
#   margin         : [revenue, cost]     → (revenue − cost) / revenue × 100
#   cagr           : [start, end, years] → ((end / start)^(1/years) − 1) × 100
#   sum / average / max / min : any number of values
BINARY_OPS = {"percent_change", "difference", "ratio", "percentage", "margin"}
NARY_OPS = {"sum", "average", "max", "min"}
TERNARY_OPS = {"cagr"}
OPERATIONS = sorted(BINARY_OPS | NARY_OPS | TERNARY_OPS)


def compute(operation: str, values: list[dict]) -> float | dict:
    """
    Returns a float, except max/min which return the winning {"label", "value"}.
    Raises ValueError on bad input (unknown op, wrong arity, divide by zero) and when the
    result overflows (never returns inf; QA-C-11).
    """
    result = _compute(operation, values)
    if isinstance(result, float) and not math.isfinite(result):
        raise ValueError("Result is too large to compute")
    return result


def _compute(operation: str, values: list[dict]) -> float | dict:
    """
    Returns a float, except max/min which return the winning {"label", "value"}.
    Raises ValueError on bad input (unknown op, wrong arity, divide by zero).
    """
    if operation not in BINARY_OPS | NARY_OPS | TERNARY_OPS:
        raise ValueError(f"Unsupported operation: {operation}")
    if not values:
        raise ValueError("No values supplied")
    nums = [float(v["value"]) for v in values]
    if any(math.isnan(n) or math.isinf(n) for n in nums):
        raise ValueError("Values must be finite numbers")
    if operation in BINARY_OPS and len(nums) != 2:
        raise ValueError(f"{operation} needs exactly 2 values, got {len(nums)}")

    if operation == "cagr":
        if len(nums) != 3:
            raise ValueError("cagr needs [start, end, years]")
        start, end, years = nums
        if start <= 0 or end <= 0:
            raise ValueError("CAGR needs positive start and end values")
        if years <= 0:
            raise ValueError("CAGR needs a positive number of years")
        return round(((end / start) ** (1 / years) - 1) * 100, 2)
    if operation == "percent_change":
        old, new = nums
        if old == 0:
            raise ValueError("Cannot compute percent change from a base of 0")
        return round((new - old) / abs(old) * 100, 2)
    if operation == "difference":
        return round(nums[0] - nums[1], 2)
    if operation == "ratio":
        if nums[1] == 0:
            raise ValueError("Cannot compute ratio with a denominator of 0")
        return round(nums[0] / nums[1], 4)
    if operation == "percentage":
        if nums[1] == 0:
            raise ValueError("Cannot compute a percentage of 0")
        return round(nums[0] / nums[1] * 100, 2)
    if operation == "margin":
        base, subtract = nums
        if base == 0:
            raise ValueError("Cannot compute margin with a base of 0")
        return round((base - subtract) / base * 100, 2)
    if operation == "sum":
        return round(sum(nums), 2)
    if operation == "average":
        return round(sum(nums) / len(nums), 2)
    picker = max if operation == "max" else min
    best = picker(values, key=lambda v: float(v["value"]))
    return {"label": best.get("label"), "value": float(best["value"])}


def format_result(operation: str, result: float | dict) -> str:
    """Human-readable result string returned to the model as the tool result."""
    if isinstance(result, dict):
        return f"{operation}: {result['label']} = {result['value']:,}"
    if operation in {"percent_change", "percentage", "margin", "cagr"}:
        return f"{operation} = {result:,.2f}%"
    if operation == "ratio":
        return f"ratio = {result:,.4f}"
    return f"{operation} = {result:,}"


COMPUTE_TOOL: dict[str, Any] = {
    "name": "compute",
    "description": (
        "Deterministic calculator. Use it for EVERY arithmetic step (growth rates, margins, "
        "ratios, differences, sums, averages, rankings) instead of doing math yourself. "
        "Pass figures exactly as reported in the documents, in the same unit for all values. "
        "Operand order: percent_change [old, new]; difference [a, b] → a−b; ratio "
        "[numerator, denominator]; percentage [part, whole] → part/whole×100 (e.g. net margin = "
        "[net income, revenue]); margin [revenue, cost] → (revenue−cost)/revenue×100; "
        "cagr [start, end, years] → compound annual growth rate in % over that many years "
        "(FY2021→FY2024 is 3 years); sum/average/max/min take any number of values."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {
            "operation": {"type": "string", "enum": OPERATIONS},
            "values": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "label": {
                            "type": "string",
                            "description": "What the figure is, e.g. 'Apple FY2024 net sales ($M)'",
                        },
                        "value": {"type": "number"},
                    },
                    "required": ["label", "value"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["operation", "values"],
        "additionalProperties": False,
    },
}


_REVENUE = re.compile(r"\b(revenue|revenues|net sales|total sales|sales)\b", re.I)
_PROFIT = re.compile(r"\b(income|profit|earnings|loss)\b", re.I)


def _misused_margin(values: list[dict]) -> bool:
    """[net income, revenue] passed to margin, which expects [revenue, cost] (QA-D-08)."""
    first, second = str(values[0]["label"]), str(values[1]["label"])
    return bool(
        _REVENUE.search(second)
        and not _REVENUE.search(first)
        and (_PROFIT.search(first) or _PROFIT.search(second) is None)
    )


def run_compute_tool(tool_input: dict) -> tuple[str, dict | None, bool]:
    """
    Execute a compute tool call.
    Returns (result_text, computation_record | None, is_error).
    """
    operation = tool_input.get("operation", "")
    values = tool_input.get("values") or []
    try:
        if any(not isinstance(v, dict) or not v.get("label") for v in values):
            raise ValueError("Every value needs a label")
        if operation == "margin" and len(values) == 2 and _misused_margin(values):
            raise ValueError(
                "margin takes [revenue, cost]. For a profit margin (net income or operating "
                "income as a share of revenue) use percentage [profit, revenue]"
            )
        result = compute(operation, values)
    except (ValueError, KeyError, TypeError) as e:
        return f"Error: {e}", None, True
    text = format_result(operation, result)
    record = {
        "operation": operation,
        "inputs": [{"label": v["label"], "value": v["value"]} for v in values],
        "result": result["value"] if isinstance(result, dict) else result,
        "result_label": result["label"] if isinstance(result, dict) else None,
        "display": text,
    }
    return text, record, False
