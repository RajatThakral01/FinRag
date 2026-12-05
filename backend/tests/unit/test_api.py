"""
API contract tests (/api/v1) with FastAPI's TestClient against the test database.
run_session_query is mocked so these run without the Anthropic API.
"""

from unittest.mock import patch

import pytest

# ── helpers: fake run_session_query results (dict shape from graph.build_response) ──


def _result(question, *, resolved=None, answer="Apple's revenue was $391 billion.",
            cache_hit=False, error=None):  # fmt: skip
    resolved = resolved or question
    return {
        "raw_question": question,
        "resolved_question": resolved,
        "question_was_resolved": question != resolved,
        "final_answer": answer,
        "answer_source": "generated",
        "error_message": error,
        "cache_hit": cache_hit,
        "route": "retrieve",
        "tickers": ["AAPL"],
        "plan": {},
        "confidence": "high",
        "citations": [],
        "computations": [],
        "verification": {"status": "verified", "total": 1, "figures": []},
        "chunk_sources": [
            {"chunk_id": "acc-0001", "company": "Apple Inc.", "section_name": "MD&A"}
        ],
        "chart": None,
        "usage": {"llm_calls": 2, "cost_usd": 0.001, "latency_ms": 900},
    }


def _fake_run_session_query(session_id, question, **_):
    return _result(question)


def _fake_resolved_run(session_id, question, **_):
    return _result(question, resolved="What was Apple's R&D expense in 2024?")


def _fake_cache_hit_run(session_id, question, **_):
    return _result(question, cache_hit=True)


def _fake_error_run(session_id, question, **_):
    return _result(question, error="Retrieval confidence was low — check the cited sources.")


def _raising_run(session_id, question, **_):
    raise RuntimeError("database connection failed")


# ── fixtures ───────────────────────────────────────────────────────────────


@pytest.fixture
def client(test_client):
    return test_client


@pytest.fixture
def session_id(client):
    """Create a session and return its ID."""
    r = client.post("/sessions")
    assert r.status_code == 201
    return r.json()["session_id"]


# ── 2A: GET /health ────────────────────────────────────────────────────────


class TestHealth:
    def test_returns_200(self, client):
        r = client.get("/health")
        assert r.status_code == 200

    def test_returns_status_ok(self, client):
        r = client.get("/health")
        assert r.json()["status"] == "ok"

    def test_ready_checks_database(self, client):
        r = client.get("/ready")
        assert r.status_code == 200
        assert r.json()["database"] == "ok"

    def test_ready_reports_database_down(self, client, monkeypatch):
        from app.api.routes import health
        from app.db.engine import DatabaseError

        def down():
            raise DatabaseError("Database not reachable at postgresql+psycopg://u@db:5432/x")

        monkeypatch.setattr(health, "check_database", down)
        r = client.get("http://testserver/ready")
        assert r.status_code == 503
        assert r.json()["status"] == "degraded"
        assert r.json()["database"] == "unavailable"  # QA F-11: no URL in the public body
        assert client.get("http://testserver/health").status_code == 200

    def test_database_outage_is_503_not_500(self, client, monkeypatch):
        from sqlalchemy.exc import OperationalError

        from app.api.routes import companies

        def down(*_, **__):
            raise OperationalError("SELECT 1", {}, Exception("connection refused"))

        client.get("/me")  # identity first (it touches the database too)
        monkeypatch.setattr(companies.companies, "get", down)  # registry reads the database
        r = client.get("/companies/AAPL")
        assert r.status_code == 503
        assert r.json()["error"]["code"] == "service_unavailable"

    def test_root_probe_and_request_id(self, client):
        r = client.get("http://testserver/health")
        assert r.status_code == 200
        assert r.headers["X-Request-ID"]

    def test_unknown_route_uses_error_envelope(self, client):
        r = client.get("/nope")
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "not_found"


# ── 2B: POST /sessions ─────────────────────────────────────────────────────


class TestCreateSession:
    def test_no_body_returns_201(self, client):
        r = client.post("/sessions")
        assert r.status_code == 201

    def test_response_has_session_id(self, client):
        r = client.post("/sessions")
        body = r.json()
        assert "session_id" in body

    def test_response_has_created_at(self, client):
        r = client.post("/sessions")
        assert "created_at" in r.json()

    def test_session_id_is_uuid(self, client):
        import uuid

        r = client.post("/sessions")
        uuid.UUID(r.json()["session_id"])  # raises if not valid UUID

    def test_with_title_body(self, client):
        r = client.post("/sessions", json={"title": "Test Session"})
        assert r.status_code == 201
        assert "session_id" in r.json()


# ── 2C: GET /sessions ──────────────────────────────────────────────────────


class TestListSessions:
    def test_empty_list_on_fresh_db(self, client):
        r = client.get("/sessions")
        assert r.status_code == 200
        assert r.json() == []

    def test_lists_created_sessions(self, client):
        client.post("/sessions")
        client.post("/sessions")
        r = client.get("/sessions")
        assert r.status_code == 200
        assert len(r.json()) == 2

    def test_most_recent_first(self, client):
        import time

        r1 = client.post("/sessions").json()["session_id"]
        time.sleep(0.02)
        r2 = client.post("/sessions").json()["session_id"]
        sessions = client.get("/sessions").json()
        ids = [s["session_id"] for s in sessions]
        assert ids.index(r2) < ids.index(r1)


# ── 2D: GET /sessions/{id}/turns ──────────────────────────────────────────


class TestGetTurns:
    def test_empty_turns_for_new_session(self, client, session_id):
        r = client.get(f"/sessions/{session_id}/turns")
        assert r.status_code == 200
        assert r.json() == []

    def test_invalid_session_returns_404(self, client):
        r = client.get("/sessions/does-not-exist/turns")
        assert r.status_code == 404

    def test_turns_returned_after_add(self, client, session_id, tmp_path, monkeypatch):
        import app.sessions.store as ss

        # Add a turn directly via session_store
        ss.add_turn(session_id, "Q1", "Q1 resolved", "retrieve", ["Apple"], "Answer.")
        r = client.get(f"/sessions/{session_id}/turns")
        assert r.status_code == 200
        assert len(r.json()) == 1
        assert r.json()[0]["raw_question"] == "Q1"


# ── 2E: POST /sessions/{id}/query ─────────────────────────────────────────


class TestSubmitQuery:
    def test_invalid_session_returns_404(self, client):
        r = client.post("/sessions/nonexistent/query", json={"question": "What is revenue?"})
        assert r.status_code == 404

    def test_success_response_shape(self, client, session_id):
        with patch("app.api.routes.sessions.run_session_query", _fake_run_session_query):
            r = client.post(
                f"/sessions/{session_id}/query", json={"question": "What was Apple revenue?"}
            )
        assert r.status_code == 200
        body = r.json()
        required_keys = {
            "raw_question",
            "resolved_question",
            "question_was_resolved",
            "final_answer",
            "cache_hit",
            "chunk_sources",
            "error_message",
        }
        assert required_keys.issubset(body.keys())

    def test_question_was_resolved_false_when_same(self, client, session_id):
        with patch("app.api.routes.sessions.run_session_query", _fake_run_session_query):
            r = client.post(
                f"/sessions/{session_id}/query", json={"question": "What was Apple revenue?"}
            )
        assert r.json()["question_was_resolved"] is False

    def test_question_was_resolved_true_when_different(self, client, session_id):
        with patch("app.api.routes.sessions.run_session_query", _fake_resolved_run):
            r = client.post(
                f"/sessions/{session_id}/query", json={"question": "What about their R&D?"}
            )
        assert r.json()["question_was_resolved"] is True

    def test_cache_hit_propagated(self, client, session_id):
        with patch("app.api.routes.sessions.run_session_query", _fake_cache_hit_run):
            r = client.post(f"/sessions/{session_id}/query", json={"question": "Apple revenue"})
        assert r.json()["cache_hit"] is True

    def test_error_message_propagated(self, client, session_id):
        with patch("app.api.routes.sessions.run_session_query", _fake_error_run):
            r = client.post(f"/sessions/{session_id}/query", json={"question": "Apple revenue"})
        body = r.json()
        assert body["error_message"] is not None
        assert "low" in body["error_message"].lower()

    def test_exception_returns_500(self, client, session_id):
        with patch("app.api.routes.sessions.run_session_query", _raising_run):
            r = client.post(f"/sessions/{session_id}/query", json={"question": "Apple revenue"})
        assert r.status_code == 500
        error = r.json()["error"]
        assert error["code"] == "internal_error"
        assert "database" not in error["message"]  # internals never leak
        assert error["request_id"]

    def test_missing_api_key_returns_503(self, client, session_id):
        from app.core.llm import LLMConfigError

        def run(session_id, question, **_):
            raise LLMConfigError("ANTHROPIC_API_KEY is not set")

        with patch("app.api.routes.sessions.run_session_query", run):
            r = client.post(f"/sessions/{session_id}/query", json={"question": "Apple revenue"})
        assert r.status_code == 503
        assert r.json()["error"]["code"] == "llm_not_configured"
        assert "ANTHROPIC_API_KEY" in r.json()["error"]["message"]

    def test_empty_question_is_validation_error(self, client, session_id):
        r = client.post(f"/sessions/{session_id}/query", json={"question": "   "})
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "validation_error"

    def test_missing_field_lists_fields(self, client, session_id):
        r = client.post(f"/sessions/{session_id}/query", json={})
        assert r.status_code == 422
        assert r.json()["error"]["fields"][0]["field"] == "question"

    def test_rate_limit_maps_to_429(self, client, session_id):
        import anthropic
        import httpx

        def run(session_id, question, **_):
            req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
            raise anthropic.RateLimitError(
                "slow down", response=httpx.Response(429, request=req), body=None
            )

        with patch("app.api.routes.sessions.run_session_query", run):
            r = client.post(f"/sessions/{session_id}/query", json={"question": "Apple revenue"})
        assert r.status_code == 429
        assert r.json()["error"]["code"] == "rate_limited"
        assert r.headers["Retry-After"]


# ── 2F: GET /chunks/{chunk_id} ────────────────────────────────────────────


class TestGetChunk:
    def test_unknown_chunk_returns_404(self, client):
        r = client.get("/chunks/nonexistent-chunk-id")
        assert r.status_code == 404

    def test_valid_chunk_returns_text_and_filing_metadata(self, client):
        from datetime import date

        row = {"id": "acc-0001", "text": "Apple had revenue of $391B.", "ticker": "AAPL",
               "fiscal_year": 2024, "period_end": date(2024, 9, 28), "source_url": "https://sec.gov/x"}  # fmt: skip
        with patch("app.api.routes.chunks.fetch_chunk", return_value=row):
            r = client.get("/chunks/acc-0001")
        assert r.status_code == 200
        body = r.json()
        assert body["text"] == row["text"]
        assert body["metadata"]["period_end"] == "2024-09-28"
        assert body["metadata"]["source_url"] == "https://sec.gov/x"


class TestCompanies:
    def test_empty_list(self, client):
        assert client.get("/companies").json() == []

    def test_unknown_company_404(self, client):
        assert client.get("/companies/ZZZZ").status_code == 404
        assert client.get("/companies/ZZZZ/facts").status_code == 404

    def test_add_company_requires_sec_user_agent(self, client, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "sec_user_agent", None)
        r = client.post("/companies", json={"ticker": "INTC"})
        assert r.status_code == 503
        assert r.json()["error"]["code"] == "sec_not_configured"
        assert "SEC_USER_AGENT" in r.json()["error"]["message"]

    def test_add_company_queues_one_job_per_ticker(self, client, monkeypatch):
        from app.core.config import settings

        monkeypatch.setattr(settings, "sec_user_agent", "Test test@example.com")
        a = client.post("/companies", json={"ticker": "intc", "years": 3})
        b = client.post("/companies", json={"ticker": "INTC"})
        assert a.status_code == 202
        assert a.json()["payload"] == {"ticker": "INTC", "years": 3, "force": False}
        assert a.json()["id"] == b.json()["id"]
        job = client.get(f"/jobs/{a.json()['id']}").json()
        assert job["status"] == "queued"
        assert [j["id"] for j in client.get("/jobs?active=true").json()] == [job["id"]]

    def test_add_company_validates_ticker(self, client):
        assert client.post("/companies", json={"ticker": "DROP TABLE"}).status_code == 422
        assert client.post("/companies", json={"ticker": "AAPL", "years": 50}).status_code == 422

    def test_delete_company_cascades(self, client):
        from app.db.engine import session_scope
        from app.db.models import Company, FinancialFact

        with session_scope() as s:
            s.add(Company(ticker="ZZZ", cik=1, name="Zed Inc.", aliases=[]))
            s.flush()
            s.add(FinancialFact(ticker="ZZZ", metric="revenue", concept="Revenues", label="Revenue",
                                fiscal_year=2024, period_end=__import__("datetime").date(2024, 12, 31),
                                value=1.0, unit="USD", accession="a", form="10-K"))  # fmt: skip
        assert client.get("/companies").json()[0]["ticker"] == "ZZZ"
        assert client.delete("/companies/zzz").status_code == 200
        assert client.get("/companies").json() == []
        assert client.delete("/companies/zzz").status_code == 404

    def test_unknown_job_404(self, client):
        assert client.get("/jobs/99999").status_code == 404
