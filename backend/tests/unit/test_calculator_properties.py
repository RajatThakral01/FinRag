"""
QA Phase C4: property tests for the compute tool against an exact reference.

The reference uses `fractions.Fraction` (exact rational arithmetic) and rounds the exact result
half-to-even. The calculator works in binary floats, so the spec is:
  * integer inputs (how filings report figures): the result equals the correctly rounded exact
    value, except when the exact value sits on a rounding tie;
  * any finite inputs: the result is within half a unit of the last decimal of the exact value;
  * a zero base or denominator raises ValueError; it never returns a number.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction

import pytest
from hypothesis import assume, example, given, settings
from hypothesis import strategies as st

from app.retrieval.calculator import compute, run_compute_tool

settings.register_profile("qa", max_examples=2000, deadline=None)
settings.load_profile("qa")

# Figures as filings report them: integers in thousands/millions, either sign.
ints = st.integers(min_value=-(10**12), max_value=10**12)
nonzero_ints = ints.filter(lambda n: n != 0)
# Any finite float, including tiny (subnormal) and huge magnitudes, but kept below the
# range where intermediate results overflow (see test_overflow_*).
finite = st.floats(min_value=-1e150, max_value=1e150, allow_nan=False, allow_infinity=False)
nonzero_finite = finite.filter(lambda x: x != 0)

DP = {"percent_change": 2, "margin": 2, "percentage": 2, "ratio": 4, "difference": 2}
DP |= {"sum": 2, "average": 2}


def vals(*xs: float) -> list[dict]:
    return [{"label": f"v{i}", "value": x} for i, x in enumerate(xs)]


def reference(op: str, xs: list[float]) -> Fraction:
    f = [Fraction(x) for x in xs]
    if op == "percent_change":
        return (f[1] - f[0]) / abs(f[0]) * 100
    if op == "margin":
        return (f[0] - f[1]) / f[0] * 100
    if op == "percentage":
        return f[0] / f[1] * 100
    if op == "ratio":
        return f[0] / f[1]
    if op == "difference":
        return f[0] - f[1]
    if op == "sum":
        return sum(f, Fraction(0))
    if op == "average":
        return sum(f, Fraction(0)) / len(f)
    raise AssertionError(op)


def rounded(exact: Fraction, dp: int) -> float:
    d = Decimal(exact.numerator) / Decimal(exact.denominator)
    return float(d.quantize(Decimal(1).scaleb(-dp), rounding=ROUND_HALF_EVEN))


def near_tie(exact: Fraction, dp: int) -> bool:
    scaled = exact * 10**dp
    frac = scaled - math.floor(scaled)
    return abs(frac - Fraction(1, 2)) < Fraction(1, 10**6)


def assert_close(result: float, exact: Fraction, dp: int) -> None:
    assert math.isfinite(result)
    tol = 0.5 * 10**-dp + abs(float(exact)) * 1e-12
    assert abs(result - float(exact)) <= tol, (result, float(exact))


# ── exact match on integer inputs ───────────────────────────────────────────


@pytest.mark.parametrize("op", ["percent_change", "margin", "percentage", "ratio"])
@given(a=nonzero_ints, b=ints)
@example(a=383_285, b=391_035)  # Apple FY23 → FY24 net sales
@example(a=-2_722, b=30_425)  # loss → profit
@example(a=1, b=10**12)  # tiny base, huge value
def test_binary_ops_match_reference_on_integers(op, a, b):
    xs = [a, b] if op in ("percent_change", "margin") else [b, a]  # base never zero
    exact = reference(op, xs)
    result = compute(op, vals(*xs))
    if not near_tie(exact, DP[op]):
        assert result == rounded(exact, DP[op])
    assert_close(result, exact, DP[op])


@pytest.mark.parametrize("op", ["difference", "sum", "average"])
@given(xs=st.lists(st.integers(min_value=-(10**12), max_value=10**12), min_size=2, max_size=8))
def test_additive_ops_match_reference_on_integers(op, xs):
    if op == "difference":
        xs = xs[:2]
    exact = reference(op, xs)
    result = compute(op, vals(*xs))
    if not near_tie(exact, DP[op]):
        assert result == rounded(exact, DP[op])


# ── any finite inputs, incl. tiny and huge ─────────────────────────────────


@pytest.mark.parametrize("op", ["percent_change", "margin", "percentage", "ratio"])
@given(a=nonzero_finite, b=finite)
@example(a=1e-300, b=1.0)
@example(a=-1e-9, b=1e-9)
@example(a=5e-324, b=0.0)
def test_binary_ops_close_to_reference_on_floats(op, a, b):
    xs = [a, b] if op in ("percent_change", "margin") else [b, a]
    exact = reference(op, xs)
    assume(abs(exact) < Fraction(10**300))  # beyond float range: see test_overflow_*
    assert_close(compute(op, vals(*xs)), exact, DP[op])


@given(xs=st.lists(finite, min_size=1, max_size=8))
def test_sum_and_average_close_to_reference_on_floats(xs):
    for op in ("sum", "average"):
        assert_close(compute(op, vals(*xs)), reference(op, xs), DP[op])


@given(xs=st.lists(finite, min_size=1, max_size=8))
def test_max_min_return_an_input_with_its_label(xs):
    v = vals(*xs)
    hi, lo = compute("max", v), compute("min", v)
    assert hi["value"] == max(xs) and hi in v
    assert lo["value"] == min(xs) and lo in v


# ── signs and bases ─────────────────────────────────────────────────────────


@given(old=nonzero_ints, new=ints)
def test_percent_change_sign_follows_direction_even_for_negative_base(old, new):
    # Documented behaviour: the base is taken by magnitude, so a loss shrinking
    # (-100 → -50) is +50 %, and the sign always matches new − old.
    r = compute("percent_change", vals(old, new))
    if r != 0:
        assert (r > 0) == (new > old)


@pytest.mark.parametrize(
    ("op", "xs"),
    [
        ("percent_change", [0, 100]),
        ("percent_change", [-0.0, 100]),
        ("percent_change", [0, 0]),
        ("margin", [0, 10]),
        ("margin", [-0.0, 0]),
        ("percentage", [5, 0]),
        ("percentage", [0, 0]),
        ("ratio", [1, 0]),
        ("ratio", [0, -0.0]),
    ],
)
def test_zero_base_raises_never_returns_a_number(op, xs):
    with pytest.raises(ValueError):
        compute(op, vals(*xs))


@pytest.mark.parametrize("op", ["percent_change", "margin", "percentage", "ratio"])
def test_zero_base_is_reported_as_tool_error(op):
    xs = [0, 5] if op in ("percent_change", "margin") else [5, 0]
    text, record, is_error = run_compute_tool({"operation": op, "values": vals(*xs)})
    assert is_error and record is None and text.startswith("Error:")


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_inputs_rejected(bad):
    with pytest.raises(ValueError, match="finite"):
        compute("sum", vals(1, bad))


# ── overflow: a non-finite result must never be returned as an answer ───────

OVERFLOW = [
    ("percent_change", [1e-320, 1.0]),  # tiny (subnormal) base
    ("percentage", [1.0, 5e-324]),
    ("ratio", [1e308, 1e-10]),
    ("difference", [1e308, -1e308]),
    ("sum", [1e308, 1e308]),
    ("average", [1e308, 1e308]),  # true average 1e308 is finite
]


@pytest.mark.parametrize(("op", "xs"), OVERFLOW, ids=[o for o, _ in OVERFLOW])
def test_overflow_raises_instead_of_returning_inf(op, xs):
    try:
        result = compute(op, vals(*xs))
    except ValueError:
        return
    assert math.isfinite(result), result


# ── tool wrapper robustness ─────────────────────────────────────────────────


@given(
    payload=st.fixed_dictionaries(
        {
            "operation": st.sampled_from(["sum", "ratio", "percent_change", "max", "cagr", ""]),
            "values": st.one_of(
                st.none(),
                st.text(max_size=3),
                st.lists(
                    st.fixed_dictionaries(
                        {"label": st.text(max_size=5)},
                        optional={"value": st.one_of(st.none(), st.text(max_size=3), finite)},
                    ),
                    max_size=3,
                ),
            ),
        }
    )
)
def test_run_compute_tool_never_raises_on_labelled_input(payload):
    _, record, is_error = run_compute_tool(payload)
    assert is_error == (record is None)
    if not is_error:
        assert math.isfinite(record["result"])


def test_run_compute_tool_reports_missing_label_as_error():
    *_, is_error = run_compute_tool({"operation": "sum", "values": [{"value": 1}]})
    assert is_error


def test_cagr():
    # QA-C-12: multi-year growth is computed by the tool, not by the model.
    assert compute("cagr", vals(100, 200, 5)) == 14.87
    with pytest.raises(ValueError):
        compute("cagr", vals(0, 200, 5))
    with pytest.raises(ValueError):
        compute("cagr", vals(100, 200, 0))
