"""Postgres data layer: search, cache, jobs, registry, facts. Synthetic embeddings, no models."""

from datetime import date

import pytest

from app import jobs
from app.db.engine import session_scope
from app.db.models import Chunk, Company, Document, FinancialFact
from app.retrieval import companies, store
from app.retrieval.facts import facts_document, time_series
from app.sessions.cache import clear_cache, get_cache, put_cache

DIM = 768


def onehot(i: int, j: int | None = None) -> list[float]:
    v = [0.0] * DIM
    v[i] = 1.0
    if j is not None:
        v[j] = 1.0
    norm = sum(x * x for x in v) ** 0.5
    return [x / norm for x in v]


@pytest.fixture
def corpus(temp_db):
    """AAPL with FY2023 + FY2024 10-Ks (3 chunks each) and revenue facts."""
    with session_scope() as s:
        s.add(
            Company(
                ticker="AAPL",
                cik=320193,
                name="Apple Inc.",
                aliases=["apple"],
                fiscal_year_end="0928",
            )
        )
        s.flush()
        for fy, acc in ((2023, "0000320193-23-000106"), (2024, "0000320193-24-000123")):
            doc = Document(ticker="AAPL", kind="10-K", accession=acc, fiscal_year=fy,
                           period_end=date(fy, 9, 28), filed_at=date(fy, 11, 1),
                           source_url=f"https://sec.gov/{acc}", title=f"Apple 10-K FY{fy}",
                           status="ready", chunk_count=3)  # fmt: skip
            s.add(doc)
            s.flush()
            texts = [
                f"Apple Inc. · 10-K FY{fy} · Item 8 · CONSOLIDATED STATEMENTS OF OPERATIONS\n| Total net sales | 391,035 |",
                f"Apple Inc. · 10-K FY{fy} · Item 1A · Risk Factors\nSupply chain concentration in China.",
                f"Apple Inc. · 10-K FY{fy} · Item 7 · Research and development expense grew.",
            ]
            for i, t in enumerate(texts):
                s.add(Chunk(id=f"{acc}-{i:04d}", document_id=doc.id, ticker="AAPL", fiscal_year=fy,
                            position=i, item="8", section_name="Item 8", chunk_type="table" if i == 0 else "prose",
                            table_name="", text=t, embedding=onehot(i)))  # fmt: skip
        for fy, val in ((2022, 394328e6), (2023, 383285e6), (2024, 391035e6)):
            s.add(FinancialFact(ticker="AAPL", metric="revenue", concept="Revenues", label="Revenue",
                                fiscal_year=fy, period_end=date(fy, 9, 28), value=val, unit="USD",
                                accession="x", form="10-K"))  # fmt: skip
    companies.registry.invalidate()
    return "AAPL"


class TestSearch:
    def test_vector_search_scoped_by_year(self, corpus):
        rows = store.vector_search(onehot(1), "AAPL", [2024], 3)
        assert [r["fiscal_year"] for r in rows] == [2024, 2024, 2024]
        assert "Risk Factors" in rows[0]["text"]
        assert rows[0]["company"] == "Apple Inc." and rows[0]["source_url"].endswith("24-000123")

    def test_vector_search_all_years(self, corpus):
        assert len(store.vector_search(onehot(0), "AAPL", None, 10)) == 6

    def test_keyword_search_ranks_matching_chunk(self, corpus):
        rows = store.keyword_search("What was Apple's total net sales?", "AAPL", [2023], 5)
        assert rows and rows[0]["id"].startswith("0000320193-23") and "net sales" in rows[0]["text"]

    def test_keyword_search_other_company_empty(self, corpus):
        assert store.keyword_search("net sales", "MSFT", None, 5) == []

    def test_fts_query_builder(self):
        assert (
            store.fts_query("What was Apple's total net sales in fiscal 2024?")
            == "apple | total | net | sales | 2024"
        )
        assert store.fts_query("what is the") is None

    def test_get_chunk(self, corpus):
        row = store.get_chunk("0000320193-24-000123-0000")
        assert row and row["document_title"] == "Apple 10-K FY2024"
        assert store.get_chunk("nope") is None


class TestRegistry:
    def test_loads_years_and_coverage(self, corpus):
        c = companies.get("AAPL")
        assert c is not None
        assert c.filing_years == (2023, 2024)
        assert c.fact_years == (2022, 2023, 2024)
        assert c.figures_years == (2021, 2022, 2023, 2024)
        assert "10-K text FY2023–FY2024" in c.coverage and "Sep 28" in c.coverage
        assert companies.resolve("apple") is c
        assert companies.mentioned_in("How did Apple do?") == [c]

    def test_company_without_documents_or_facts_hidden(self, temp_db):
        with session_scope() as s:
            s.add(Company(ticker="INTC", cik=50863, name="Intel Corporation", aliases=["intel"]))
        companies.registry.invalidate()
        assert companies.get("INTC") is None

    def test_scope_years(self, corpus):
        from app.pipeline.nodes import scope_years

        c = companies.get("AAPL")
        assert scope_years(c, []) == [2024]
        assert scope_years(c, [2023]) == [2023]
        assert scope_years(c, [2022]) == [2023]  # comparatives live in the next 10-K
        assert scope_years(c, [2015]) == []


class TestFacts:
    def test_facts_document_is_citable_table(self, corpus):
        doc = facts_document(companies.get("AAPL"), [2023, 2024])
        assert doc["chunk_type"] == "xbrl"
        assert "| Revenue | $394,328 million | $383,285 million | $391,035 million |" in doc["text"]
        assert "FY2024 (ended 2024-09-28)" in doc["text"]

    def test_facts_document_defaults_to_last_three_years(self, corpus):
        doc = facts_document(companies.get("AAPL"), [])
        assert "FY2022" in doc["text"] and "FY2024" in doc["text"]

    def test_time_series(self, corpus):
        series = time_series("AAPL", ["revenue"])
        assert [p["fiscal_year"] for p in series["revenue"]] == [2022, 2023, 2024]


class TestCache:
    def test_hit_requires_same_key_and_similar_question(self, temp_db):
        chunks = [{"chunk_id": "c1", "text": "t"}]
        put_cache("retrieve", ["MSFT", "AAPL"], "revenue|2024", onehot(5), "q", chunks)
        assert get_cache("retrieve", ["AAPL", "MSFT"], "revenue|2024", onehot(5)) == chunks
        assert get_cache("retrieve", ["AAPL", "MSFT"], "revenue|2023", onehot(5)) is None
        assert get_cache("retrieve", ["AAPL"], "revenue|2024", onehot(5)) is None
        assert (
            get_cache("retrieve", ["AAPL", "MSFT"], "revenue|2024", onehot(6)) is None
        )  # dissimilar

    def test_clear_by_ticker(self, temp_db):
        put_cache("retrieve", ["AAPL"], "k", onehot(1), "q", [])
        put_cache("retrieve", ["MSFT"], "k", onehot(1), "q", [{"x": 1}])
        clear_cache("AAPL")
        assert get_cache("retrieve", ["AAPL"], "k", onehot(1)) is None
        assert get_cache("retrieve", ["MSFT"], "k", onehot(1)) == [{"x": 1}]


class TestJobs:
    def test_enqueue_dedupes_active_job(self, temp_db):
        a = jobs.enqueue("ingest_company", {"ticker": "NVDA"}, dedupe_key="ticker")
        b = jobs.enqueue("ingest_company", {"ticker": "NVDA"}, dedupe_key="ticker")
        c = jobs.enqueue("ingest_company", {"ticker": "INTC"}, dedupe_key="ticker")
        assert a["id"] == b["id"] != c["id"]
        assert len(jobs.list_jobs(active_only=True)) == 2

    def test_run_one_success_reports_progress(self, temp_db):
        job = jobs.enqueue("echo", {"x": 1})
        seen = []

        def handler(payload, progress):
            progress("work", 0.5, "halfway")
            seen.append(jobs.get(job["id"])["progress"])
            return {"echo": payload["x"]}

        assert jobs.run_one({"echo": handler}) is True
        done = jobs.get(job["id"])
        assert seen == [0.5]
        assert (
            done["status"] == "succeeded"
            and done["result"] == {"echo": 1}
            and done["progress"] == 1.0
        )
        assert jobs.run_one({"echo": handler}) is False  # queue empty

    def test_transient_failure_retries_then_fails(self, temp_db):
        job = jobs.enqueue("boom", {})

        def handler(payload, progress):
            raise ConnectionError("network down")

        for _ in range(3):
            assert jobs.run_one({"boom": handler})
        final = jobs.get(job["id"])
        assert final["status"] == "failed" and final["attempts"] == 3
        assert "network down" in final["error"]

    def test_permanent_failure_not_retried(self, temp_db):
        from app.ingestion.pipeline import IngestError

        job = jobs.enqueue("bad", {})

        def handler(payload, progress):
            raise IngestError("XYZ isn't a ticker SEC EDGAR knows.")

        jobs.run_one({"bad": handler})
        final = jobs.get(job["id"])
        assert final["status"] == "failed" and final["attempts"] == 1
        assert final["message"] == "XYZ isn't a ticker SEC EDGAR knows."
