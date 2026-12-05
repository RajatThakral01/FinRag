"""
Generates golden.jsonl. Every figure below was read from the companies' 10-K
filings on SEC EDGAR (income statements, Item 8). Amounts in $ millions unless
noted; Netflix reports in $ thousands.

    uv run python evals/build_golden.py
"""

import json
from pathlib import Path

M = 1_000_000
# ticker: (fiscal label, revenue, net income, R&D-like, operating income, rd label, revenue label)
FIG = {
    "AAPL": (
        "fiscal 2024",
        391_035,
        93_736,
        31_370,
        123_216,
        "research and development expense",
        "total net sales",
    ),
    "MSFT": (
        "fiscal year 2024",
        245_122,
        88_136,
        29_510,
        109_433,
        "research and development expense",
        "total revenue",
    ),
    "NVDA": (
        "fiscal year 2024",
        60_922,
        29_760,
        8_675,
        32_972,
        "research and development expense",
        "revenue",
    ),
    "TSLA": (
        "2024",
        97_690,
        7_091,
        4_540,
        7_076,
        "research and development expense",
        "total revenues",
    ),
    "META": (
        "2024",
        164_501,
        62_360,
        43_873,
        69_380,
        "research and development expense",
        "revenue",
    ),
    "GOOGL": (
        "2025",
        402_836,
        132_170,
        61_087,
        129_039,
        "research and development expense",
        "revenues",
    ),
    "AMZN": (
        "2023",
        574_785,
        30_425,
        85_622,
        36_852,
        "technology and infrastructure expense",
        "total net sales",
    ),
    "ADBE": (
        "fiscal 2024",
        21_505,
        5_560,
        3_944,
        6_741,
        "research and development expense",
        "total revenue",
    ),
}
NAMES = {
    "AAPL": "Apple",
    "MSFT": "Microsoft",
    "NVDA": "NVIDIA",
    "TSLA": "Tesla",
    "META": "Meta",
    "GOOGL": "Alphabet",
    "AMZN": "Amazon",
    "ADBE": "Adobe",
    "NFLX": "Netflix",
}
ALT = {
    ("TSLA", "net income"): [7_153]
}  # Tesla: 7,091 attributable to common; 7,153 incl. noncontrolling


def fmt(n: int) -> str:
    return f"{n:,}"


cases = []


def usd(v_millions: float) -> dict:
    return {"value": v_millions * M, "unit": "usd"}


def pct(v: float, tol: float = 0.15) -> dict:
    return {"value": v, "unit": "pct", "tol": tol}


# ── single metrics ─────────────────────────────────────────────────────────
for t, (fy, rev, ni, rd, op, rd_label, rev_label) in FIG.items():
    n = NAMES[t]
    for metric, val, phrase in (
        ("revenue", rev, f"What was {n}'s {rev_label} in {fy}?"),
        ("net income", ni, f"What was {n}'s net income in {fy}?"),
        ("rd", rd, f"How much did {n} spend on {rd_label.replace(' expense', '')} in {fy}?"),
        ("operating income", op, f"What was {n}'s operating income in {fy}?"),
    ):
        alts = [usd(a) for a in ALT.get((t, metric), [])]
        cases.append(
            {
                "id": f"metric-{t.lower()}-{metric.replace(' ', '_')}",
                "type": "metric",
                "question": phrase,
                "tickers": [t],
                "expected": [usd(val)],
                "alternatives": alts,
                "evidence": {t: [fmt(val)] + [fmt(a) for a in ALT.get((t, metric), [])]},
            }
        )

# Netflix ($ thousands in the filing)
for metric, thousands, q in (
    ("revenue", 39_000_966, "What were Netflix's total revenues in 2024?"),
    ("net income", 8_711_631, "What was Netflix's net income in 2024?"),
    ("operating income", 10_417_614, "What was Netflix's operating income in 2024?"),
    ("tech_dev", 2_925_295, "How much did Netflix spend on technology and development in 2024?"),
):
    cases.append(
        {
            "id": f"metric-nflx-{metric.replace(' ', '_')}",
            "type": "metric",
            "question": q,
            "tickers": ["NFLX"],
            "expected": [{"value": thousands * 1000, "unit": "usd"}],
            "alternatives": [],
            "evidence": {"NFLX": [fmt(thousands)]},
        }
    )

# ── calculations ───────────────────────────────────────────────────────────
calc = [
    (
        "calc-aapl-rev-growth",
        "By what percentage did Apple's total net sales grow from fiscal 2023 to fiscal 2024?",
        ["AAPL"],
        2.02,
        {"AAPL": ["391,035", "383,285"]},
    ),
    (
        "calc-msft-rev-growth",
        "What was Microsoft's revenue growth rate from fiscal 2023 to fiscal 2024?",
        ["MSFT"],
        15.67,
        {"MSFT": ["245,122", "211,915"]},
    ),
    (
        "calc-nvda-rev-growth",
        "How much did NVIDIA's revenue grow in percent from fiscal 2023 to fiscal 2024?",
        ["NVDA"],
        125.85,
        {"NVDA": ["60,922", "26,974"]},
    ),
    (
        "calc-meta-rev-growth",
        "What was Meta's year-over-year revenue growth in 2024?",
        ["META"],
        21.94,
        {"META": ["164,501", "134,902"]},
    ),
    (
        "calc-tsla-rev-growth",
        "By what percent did Tesla's total revenues change from 2023 to 2024?",
        ["TSLA"],
        0.95,
        {"TSLA": ["97,690", "96,773"]},
    ),
    (
        "calc-aapl-net-margin",
        "What was Apple's net profit margin in fiscal 2024?",
        ["AAPL"],
        23.97,
        {"AAPL": ["93,736", "391,035"]},
    ),
    (
        "calc-meta-op-margin",
        "What was Meta's operating margin in 2024?",
        ["META"],
        42.18,
        {"META": ["69,380", "164,501"]},
    ),
    (
        "calc-adbe-rd-share",
        "What percentage of Adobe's fiscal 2024 revenue was spent on research and development?",
        ["ADBE"],
        18.34,
        {"ADBE": ["3,944", "21,505"]},
    ),
    (
        "calc-nflx-op-margin",
        "What was Netflix's operating margin in 2024?",
        ["NFLX"],
        26.71,
        {"NFLX": ["10,417,614", "39,000,966"]},
    ),
    (
        "calc-googl-ni-growth",
        "How much did Alphabet's net income grow from 2024 to 2025, in percent?",
        ["GOOGL"],
        32.01,
        {"GOOGL": ["132,170", "100,118"]},
    ),
    (
        "calc-amzn-op-margin",
        "What was Amazon's operating margin in 2023?",
        ["AMZN"],
        6.41,
        {"AMZN": ["36,852", "574,785"]},
    ),
]
for cid, q, tick, v, ev in calc:
    cases.append(
        {
            "id": cid,
            "type": "calc",
            "question": q,
            "tickers": tick,
            "expected": [pct(v)],
            "alternatives": [],
            "evidence": ev,
        }
    )

# ── comparisons (answer must name the winner and include both figures) ─────
cases += [
    {
        "id": "compare-aapl-msft-rd",
        "type": "compare",
        "question": "Which spent more on research and development in fiscal 2024, Apple or Microsoft?",
        "tickers": ["AAPL", "MSFT"],
        "expected": [usd(31_370), usd(29_510)],
        "alternatives": [],
        "winner": "Apple",
        "others": ["Microsoft"],
        "evidence": {"AAPL": ["31,370"], "MSFT": ["29,510"]},
    },
    {
        "id": "compare-rd-three",
        "type": "compare",
        "question": "Among Apple, Microsoft and Meta, which company had the highest R&D expense in fiscal 2024?",
        "tickers": ["AAPL", "MSFT", "META"],
        "expected": [usd(43_873)],
        "alternatives": [],
        "winner": "Meta",
        "others": ["Apple", "Microsoft"],
        "evidence": {"AAPL": ["31,370"], "MSFT": ["29,510"], "META": ["43,873"]},
    },
    {
        "id": "compare-tsla-adbe-ni",
        "type": "compare",
        "question": "Compare Tesla's and Adobe's net income for 2024.",
        "tickers": ["TSLA", "ADBE"],
        "expected": [usd(7_091), usd(5_560)],
        "alternatives": [usd(7_153)],
        "evidence": {"TSLA": ["7,091", "7,153"], "ADBE": ["5,560"]},
    },
]

# ── narrative (keyword rubric) ─────────────────────────────────────────────
narr = [
    (
        "narr-adbe-segments",
        "What are Adobe's reportable segments?",
        ["ADBE"],
        ["Digital Media", "Digital Experience"],
        2,
    ),
    (
        "narr-tsla-segments",
        "What are Tesla's reportable business segments?",
        ["TSLA"],
        ["automotive", "energy generation and storage"],
        2,
    ),
    (
        "narr-aapl-geo",
        "Which geographic segments does Apple report?",
        ["AAPL"],
        ["Americas", "Europe", "Greater China", "Japan", "Rest of Asia Pacific"],
        4,
    ),
    (
        "narr-nvda-risks",
        "What are the main risk factors NVIDIA highlights?",
        ["NVDA"],
        ["supply", "competition", "export", "demand", "customers"],
        3,
    ),
    (
        "narr-nflx-revenue",
        "How does Netflix make money?",
        ["NFLX"],
        ["membership", "subscription", "streaming", "advertising"],
        2,
    ),
    (
        "narr-msft-segments",
        "What are Microsoft's operating segments?",
        ["MSFT"],
        ["Productivity and Business Processes", "Intelligent Cloud", "More Personal Computing"],
        3,
    ),
]
for cid, q, tick, kws, mn in narr:
    cases.append(
        {
            "id": cid,
            "type": "narrative",
            "question": q,
            "tickers": tick,
            "expected": [],
            "alternatives": [],
            "keywords": kws,
            "min_keywords": mn,
        }
    )

# ── concept questions (no retrieval) ───────────────────────────────────────
cases += [
    {
        "id": "direct-ebitda",
        "type": "direct",
        "question": "What does EBITDA stand for?",
        "tickers": [],
        "expected": [],
        "alternatives": [],
        "keywords": ["earnings", "interest", "taxes", "depreciation", "amortization"],
        "min_keywords": 5,
    },
    {
        "id": "direct-op-margin",
        "type": "direct",
        "question": "How is operating margin calculated?",
        "tickers": [],
        "expected": [],
        "alternatives": [],
        "keywords": ["operating income", "revenue"],
        "min_keywords": 2,
    },
]

# ── must refuse (not in the available filings) ─────────────────────────────
cases += [
    {
        "id": "refuse-costco",
        "type": "refusal",
        "question": "What was Costco's revenue in fiscal 2024?",  # not in the seed list
        "tickers": [],
        "must_refuse": True,
    },
    {
        "id": "refuse-old-year",
        "type": "refusal",
        "question": "What was Apple's revenue in fiscal 1995?",
        "tickers": ["AAPL"],
        "must_refuse": True,
    },
    {
        "id": "refuse-forecast",
        "type": "refusal",
        "question": "What will Tesla's revenue be in 2028?",
        "tickers": ["TSLA"],
        "must_refuse": True,
    },
]

# ── follow-ups (multi-turn) ────────────────────────────────────────────────
cases += [
    {
        "id": "followup-switch-company",
        "type": "followup",
        "turns": ["What was Apple's total net sales in fiscal 2024?", "What about Microsoft?"],
        "question": "What about Microsoft?",
        "tickers": ["MSFT"],
        "expected": [usd(245_122)],
        "alternatives": [],
    },
    {
        "id": "followup-growth",
        "type": "followup",
        "turns": [
            "What was Meta's research and development expense in 2024?",
            "How much did it grow compared with 2023?",
        ],
        "question": "How much did it grow compared with 2023?",
        "tickers": ["META"],
        "expected": [pct(14.01)],
        "alternatives": [usd(5_390)],
    },
]

out = Path(__file__).with_name("golden.jsonl")
out.write_text("\n".join(json.dumps(c) for c in cases) + "\n")
print(f"wrote {len(cases)} cases → {out}")
