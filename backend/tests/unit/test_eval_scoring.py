"""The eval harness's scorer must be right, or every reported number is wrong."""

from evals.run_eval import score, summarise

METRIC = {"id": "m", "type": "metric", "expected": [{"value": 391035000000, "unit": "usd"}],
          "alternatives": []}  # fmt: skip
CALC = {"id": "c", "type": "calc", "expected": [{"value": 2.02, "unit": "pct", "tol": 0.15}],
        "alternatives": []}  # fmt: skip


def gen(answer: str, source: str = "generated") -> dict:
    return {"final_answer": answer, "answer_source": source}


def test_amount_in_millions_matches():
    assert score(METRIC, gen("Net sales were $391,035 million[1]."))["passed"]


def test_rounded_billions_match():
    assert score(METRIC, gen("Net sales were $391.0 billion."))["passed"]
    assert score(METRIC, gen("Net sales were about $391 billion."))["passed"]


def test_wrong_amount_fails():
    r = score(METRIC, gen("Net sales were $383,285 million."))
    assert not r["passed"] and r["failure"] == "missing figure(s)"


def test_percent_tolerance():
    assert score(CALC, gen("Growth was 2.0%."))["passed"]
    assert not score(CALC, gen("Growth was 2.5%."))["passed"]


def test_alternative_accepted():
    case = {**METRIC, "expected": [{"value": 7091000000, "unit": "usd"}],
            "alternatives": [{"value": 7153000000, "unit": "usd"}]}  # fmt: skip
    r = score(case, gen("Net income attributable was $7,153 million."))
    assert r["passed"] and r["figures"][0]["via"] == "alternative"


def test_refusal_cases():
    must = {"id": "r", "type": "refusal", "must_refuse": True}
    assert score(must, gen("…", "refusal"))["passed"]
    assert not score(must, gen("Intel had $54B revenue."))["passed"]
    assert not score(METRIC, gen("…", "refusal"))["passed"]  # false refusal


def test_keywords():
    case = {"id": "k", "type": "narrative", "keywords": ["Digital Media", "Digital Experience"],
            "min_keywords": 2}  # fmt: skip
    assert score(case, gen("Segments: Digital Media, Digital Experience, Publishing."))["passed"]
    assert not score(case, gen("Segments: Digital Media."))["passed"]


def test_summary_counts():
    rows = [
        {"type": "metric", "passed": True, "route": "retrieve", "verification_status": "verified",
         "citations": 2, "latency_ms": 1000, "usage": {"cost_usd": 0.002, "llm_calls": 2}},
        {"type": "metric", "passed": False, "route": "retrieve", "refused": True,
         "latency_ms": 3000, "usage": {"cost_usd": 0.001, "llm_calls": 1}},
    ]  # fmt: skip
    s = summarise(rows)
    assert s["passed"] == 1 and s["false_refusals"] == 1
    assert s["grounded_answers"] == 1 and s["fully_verified"] == 1
    assert s["cost_total_usd"] == 0.003
