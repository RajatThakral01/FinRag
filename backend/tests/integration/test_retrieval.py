"""
Retrieval against the real, seeded store (DATABASE_URL — run `make seed` first).
No LLM calls. Run with: uv run pytest -m integration
"""

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def seeded():
    from app.retrieval import companies

    try:
        companies.registry.invalidate()
        if not companies.get("AAPL"):
            pytest.skip("dev database not seeded (make seed)")
    except Exception as e:
        pytest.skip(f"dev database unavailable: {e}")


def _search(question, ticker, years, k=5, **kw):
    from app.retrieval.hybrid import search

    return search(question, [], ticker, years, k, **kw)


class TestHybridSearch:
    def test_returns_k_chunks_scoped_to_company_and_year(self):
        chunks = _search("What was Apple's total net sales?", "AAPL", [2024])
        assert len(chunks) == 5
        assert all(c.ticker == "AAPL" and c.fiscal_year == 2024 for c in chunks)
        assert all(c.source_url.startswith("https://www.sec.gov/Archives/") for c in chunks)

    def test_rerank_votes_but_does_not_override_fusion(self):
        chunks = _search("NVIDIA research and development expense", "NVDA", None, k=8)
        assert all(c.rerank_score is not None for c in chunks)
        assert max(c.rerank_score for c in chunks) == max(  # the reranker's favourite survives
            c.rerank_score
            for c in _search("NVIDIA research and development expense", "NVDA", None, k=60)
        )

    def test_without_rerank_returns_fused(self):
        chunks = _search("Meta advertising revenue", "META", None, rerank=False)
        assert len(chunks) == 5 and all(c.rrf_score > 0 and c.rerank_score is None for c in chunks)

    def test_risk_factor_question_hits_item_1a(self):
        chunks = _search("What risks does Tesla describe about competition?", "TSLA", None)
        assert any("Item 1A" in c.section_name for c in chunks[:3])


class TestGroundTruth:
    @pytest.mark.parametrize(
        ("question", "ticker", "year", "needle"),
        [
            ("What was Apple's total net sales in fiscal 2024?", "AAPL", 2024, "391,035"),
            ("What was NVIDIA's revenue in fiscal 2024?", "NVDA", 2024, "60,922"),
            ("What was Tesla's net income in 2024?", "TSLA", 2024, "7,091"),
            ("What was Microsoft's total revenue in fiscal 2024?", "MSFT", 2024, "245,122"),
            ("What were Amazon's total net sales in 2023?", "AMZN", 2023, "574,785"),
        ],
    )
    def test_answer_figure_in_top_8(self, question, ticker, year, needle):
        chunks = _search(question, ticker, [year], k=8)
        assert any(needle in c.text for c in chunks), f"{needle} not in top 8 for {ticker}"

    def test_xbrl_facts_match_filings(self):
        from app.retrieval.facts import get_facts

        rev = {f["fiscal_year"]: f["value"] for f in get_facts("AAPL", metrics=["revenue"])}
        assert rev[2024] == 391_035e6 and rev[2023] == 383_285e6
        nvda = {f["fiscal_year"]: f["value"] for f in get_facts("NVDA", metrics=["revenue"])}
        assert nvda[2024] == 60_922e6  # NVIDIA's FY2024 ended January 2024
