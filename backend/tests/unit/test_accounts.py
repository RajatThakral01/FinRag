"""
Phase 3: identity, isolation, quotas, streaming and private documents (/api/v1, test DB).
The answer pipeline is faked; embeddings are faked so uploads index without model downloads.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest

from app.core.config import settings
from tests.conftest import make_client


def _result(question, **_):
    return {
        "raw_question": question, "resolved_question": question, "question_was_resolved": False,
        "final_answer": "Revenue was $391.0 billion [1].", "answer_source": "generated",
        "error_message": None, "cache_hit": False, "route": "retrieve", "tickers": ["AAPL"],
        "plan": {}, "confidence": "high", "citations": [], "computations": [],
        "verification": {"status": "verified", "total": 1, "verified": 1, "figures": []},
        "chunk_sources": [], "chart": None,
        "usage": {"llm_calls": 2, "cost_usd": 0.002, "latency_ms": 10},
    }  # fmt: skip


def _persisting_run(session_id, question, *, on_event=None):
    """Like the real one: emit stages, store the turn (so quotas count it)."""
    from app.sessions.store import add_turn

    if on_event:
        on_event("stage", {"stage": "planning", "label": "Planning", "detail": ""})
        on_event(
            "stage", {"stage": "retrieving", "label": "Searching filings", "detail": "AAPL FY2024"}
        )
    r = _result(question)
    r["chart"] = {"title": "Revenue", "metric": "revenue", "unit": "USD",
                  "series": [{"name": "AAPL", "points": [{"x": "FY2023", "y": 1.0}, {"x": "FY2024", "y": 2.0}]}]}  # fmt: skip
    add_turn(session_id, question, question, "retrieve", ["AAPL"], r["final_answer"],
             details={"usage": r["usage"], "chart": r["chart"]})  # fmt: skip
    return r


@pytest.fixture
def client(test_client):
    return test_client


@pytest.fixture
def other(test_client):
    """A second, independent browser."""
    with make_client() as c:
        yield c


def _session(c) -> str:
    r = c.post("/sessions")
    assert r.status_code == 201
    return r.json()["session_id"]


def _ask(c, sid, q="What was Apple's revenue?"):
    with patch("app.api.routes.sessions.run_session_query", _persisting_run):
        return c.post(f"/sessions/{sid}/query", json={"question": q})


def _register(c, email="ana@example.com", password="correct horse"):
    return c.post("/auth/register", json={"email": email, "password": password})


class TestIdentity:
    def test_visitor_gets_cookie_once(self, client):
        r = client.get("/me")
        assert r.status_code == 200
        me = r.json()
        assert me["kind"] == "anonymous" and me["role"] == "user"
        assert "finrag_sid" in r.cookies
        assert client.get("/me").json()["id"] == me["id"]  # cookie reused, no new visitor

    def test_forged_cookie_is_ignored(self, client):
        me = client.get("/me").json()
        client.cookies.clear()
        client.cookies.set("finrag_sid", f"{me['id']}.deadbeef")
        assert client.get("/me").json()["id"] != me["id"]

    def test_register_keeps_work_and_first_account_is_admin(self, client):
        sid = _session(client)
        r = _register(client)
        assert r.status_code == 201
        assert r.json() == {
            **r.json(),
            "kind": "account",
            "role": "admin",
            "email": "ana@example.com",
        }
        assert [s["session_id"] for s in client.get("/sessions").json()] == [sid]

    def test_second_account_is_user(self, client, other):
        _register(client)
        assert _register(other, "bo@example.com").json()["role"] == "user"

    def test_duplicate_email_conflict(self, client, other):
        _register(client)
        r = _register(other, "ANA@example.com")
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "conflict"

    def test_validation(self, client):
        assert _register(client, "not-an-email").status_code == 422
        assert _register(client, password="short").status_code == 422

    def test_login_moves_visitor_sessions(self, client, other):
        _register(client)
        client.post("/auth/logout")
        client.cookies.clear()
        sid = _session(other)  # work done as a visitor in another browser
        r = other.post(
            "/auth/login", json={"email": "ana@example.com", "password": "correct horse"}
        )
        assert r.status_code == 200 and r.json()["kind"] == "account"
        assert sid in [s["session_id"] for s in other.get("/sessions").json()]

    def test_wrong_password(self, client, other):
        _register(client)
        r = other.post(
            "/auth/login", json={"email": "ana@example.com", "password": "wrong password"}
        )
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "unauthorized"


class TestIsolation:
    def test_sessions_are_private(self, client, other):
        sid = _session(client)
        assert other.get("/sessions").json() == []
        assert other.get(f"/sessions/{sid}/turns").status_code == 404
        assert other.delete(f"/sessions/{sid}").status_code == 404
        assert _ask(other, sid).status_code == 404
        assert client.get(f"/sessions/{sid}/turns").status_code == 200


class TestApiKeys:
    def test_visitors_cannot_create_keys(self, client):
        assert client.post("/api-keys", json={"name": "ci"}).status_code == 403

    def test_key_authenticates_as_owner(self, client, other):
        _register(client)
        sid = _session(client)
        created = client.post("/api-keys", json={"name": "script"}).json()
        assert created["key"].startswith("frk_")
        listed = client.get("/api-keys").json()
        assert [k["prefix"] for k in listed] == [created["prefix"]]
        assert "key" not in listed[0]

        headers = {"Authorization": f"Bearer {created['key']}"}
        other.cookies.clear()
        assert other.get("/me", headers=headers).json()["email"] == "ana@example.com"
        assert sid in [s["session_id"] for s in other.get("/sessions", headers=headers).json()]

        assert client.delete(f"/api-keys/{created['id']}").status_code == 200
        assert other.get("/me", headers=headers).status_code == 401

    def test_bad_key(self, client):
        r = client.get("/me", headers={"Authorization": "Bearer frk_nope"})
        assert r.status_code == 401


class TestLimits:
    def test_daily_quota(self, client, monkeypatch):
        monkeypatch.setattr(settings, "quota_anonymous", 2)
        sid = _session(client)
        assert _ask(client, sid).status_code == 200
        assert _ask(client, sid).status_code == 200
        r = _ask(client, sid)
        assert r.status_code == 429
        assert r.json()["error"]["code"] == "quota_exceeded"
        assert "account" in r.json()["error"]["message"]
        usage = client.get("/usage").json()
        assert usage["questions_today"] == 2 and usage["remaining"] == 0
        assert usage["cost_today_usd"] == pytest.approx(0.004)

    def test_admin_is_unlimited(self, client, monkeypatch):
        monkeypatch.setattr(settings, "quota_user", 1)
        monkeypatch.setattr(settings, "ip_questions_per_minute", 1)
        _register(client)  # first account → admin
        sid = _session(client)
        assert all(_ask(client, sid).status_code == 200 for _ in range(3))
        assert client.get("/usage").json()["quota"] is None

    def test_ip_burst_limit(self, client, other, monkeypatch):
        monkeypatch.setattr(settings, "ip_questions_per_minute", 2)
        a, b = _session(client), _session(other)
        assert _ask(client, a).status_code == 200
        assert _ask(other, b).status_code == 200
        r = _ask(client, a)  # same IP (testclient), third within a minute
        assert r.status_code == 429 and r.json()["error"]["code"] == "rate_limited"
        assert int(r.headers["Retry-After"]) >= 1

    def test_daily_budget(self, client, monkeypatch):
        monkeypatch.setattr(settings, "daily_budget_usd", 0.003)
        sid = _session(client)
        assert _ask(client, sid).status_code == 200
        assert _ask(client, sid).status_code == 200  # 0.002 < cap when asked
        r = _ask(client, sid)
        assert r.status_code == 503 and r.json()["error"]["code"] == "budget_exceeded"

    def test_question_length(self, client, monkeypatch):
        monkeypatch.setattr(settings, "max_question_chars", 10)
        r = _ask(client, _session(client), "x" * 11)
        assert r.status_code == 422


def _events(text: str) -> list[tuple[str, dict]]:
    out = []
    for block in text.split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines() if not line.startswith(":"))
        if "event" in lines:
            out.append((lines["event"], json.loads(lines["data"])))
    return out


class TestStreaming:
    def test_event_sequence(self, client):
        sid = _session(client)
        with patch("app.api.routes.sessions.run_session_query", _persisting_run):
            r = client.post(
                f"/sessions/{sid}/query/stream", json={"question": "Apple revenue trend"}
            )
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        events = _events(r.text)
        kinds = [k for k, _ in events]
        assert kinds == ["stage", "stage", "chart", "answer", "done"]
        assert events[1][1]["stage"] == "retrieving"
        assert events[3][1]["final_answer"].startswith("Revenue")
        turns = client.get(f"/sessions/{sid}/turns").json()
        assert turns[0]["details"]["chart"]["metric"] == "revenue"

    def test_error_event(self, client):
        from app.core.llm import LLMConfigError

        def boom(session_id, question, **_):
            raise LLMConfigError("ANTHROPIC_API_KEY is not set")

        sid = _session(client)
        with patch("app.api.routes.sessions.run_session_query", boom):
            r = client.post(f"/sessions/{sid}/query/stream", json={"question": "q"})
        assert [k for k, _ in _events(r.text)] == ["error", "done"]
        assert _events(r.text)[0][1]["code"] == "llm_not_configured"

    def test_limits_apply_before_streaming(self, client, monkeypatch):
        monkeypatch.setattr(settings, "quota_anonymous", 0)
        r = client.post(f"/sessions/{_session(client)}/query/stream", json={"question": "q"})
        assert r.status_code == 429

    def test_new_visitor_gets_cookie_on_stream(self, client):
        sid = _session(client)
        with make_client() as fresh:
            r = fresh.post(f"/sessions/{sid}/query/stream", json={"question": "q"})
            assert r.status_code == 404  # not their session
            assert "finrag_sid" not in r.cookies  # a failed first request leaves no identity
            with patch("app.api.routes.sessions.run_session_query", _persisting_run):
                r = fresh.post("/sessions")
                own = r.json()["session_id"]
                r = fresh.post(f"/sessions/{own}/query/stream", json={"question": "q"})
            assert r.status_code == 200


def _fake_embed(texts):
    return [[1.0] + [0.0] * (settings.embedding_dim - 1) for _ in texts]


class TestDocuments:
    def _upload(
        self, c, name="notes.txt", body=b"Our churn fell to 3.1% in 2024.\n\nPricing rose 8%."
    ):
        return c.post("/documents", files={"file": (name, body, "text/plain")})

    def _process_jobs(self):
        from app import jobs
        from app.worker import HANDLERS

        with patch("app.ingestion.uploads.embed_documents", _fake_embed):
            while jobs.run_one(HANDLERS):
                pass

    def test_upload_index_attach_and_isolate(self, client, other):
        r = self._upload(client)
        assert r.status_code == 202
        doc = r.json()
        assert doc["status"] == "processing" and doc["job_id"]
        assert other.get(f"/jobs/{doc['job_id']}").status_code == 404  # upload jobs are private
        assert client.get(f"/jobs/{doc['job_id']}").json()["status"] == "queued"

        self._process_jobs()
        ready = client.get(f"/documents/{doc['id']}").json()
        assert ready["status"] == "ready" and ready["chunks"] >= 1
        assert client.get(f"/jobs/{doc['job_id']}").json()["status"] == "succeeded"

        # owner can read its passages; others can't see the document or its chunks
        chunk = client.get(f"/chunks/doc{doc['id']}-0000")
        assert chunk.status_code == 200 and "churn" in chunk.json()["text"]
        assert other.get(f"/chunks/doc{doc['id']}-0000").status_code == 404
        assert other.get(f"/documents/{doc['id']}").status_code == 404
        assert other.get("/documents").json() == []

        sid = _session(client)
        attached = client.put(f"/sessions/{sid}/documents", json={"document_ids": [doc["id"]]})
        assert attached.status_code == 200 and attached.json()[0]["id"] == doc["id"]
        assert [d["id"] for d in client.get(f"/sessions/{sid}/documents").json()] == [doc["id"]]
        osid = _session(other)
        assert (
            other.put(f"/sessions/{osid}/documents", json={"document_ids": [doc["id"]]}).status_code
            == 404
        )

        assert other.delete(f"/documents/{doc['id']}").status_code == 404
        assert client.delete(f"/documents/{doc['id']}").status_code == 200
        assert client.get(f"/sessions/{sid}/documents").json() == []
        assert client.get(f"/chunks/doc{doc['id']}-0000").status_code == 404

    def test_rejects_bad_type_and_size(self, client, monkeypatch):
        r = self._upload(client, name="data.xlsx")
        assert r.status_code == 415
        monkeypatch.setattr(settings, "max_upload_mb", 0)
        r = self._upload(client)
        assert r.status_code == 413

    def test_failed_processing_is_reported(self, client):
        doc = self._upload(client, body=b" \n ").json()
        self._process_jobs()
        failed = client.get(f"/documents/{doc['id']}").json()
        assert failed["status"] == "failed" and failed["error"]

    def test_pdf(self, client):
        import io

        from pypdf import PdfWriter

        w = PdfWriter()
        w.add_blank_page(width=200, height=200)
        buf = io.BytesIO()
        w.write(buf)
        doc = self._upload(client, name="blank.pdf", body=buf.getvalue()).json()
        self._process_jobs()
        # a scanned/blank PDF has no text layer → a clear failure, not an empty "ready" doc
        assert client.get(f"/documents/{doc['id']}").json()["status"] == "failed"


class TestIngestPermission:
    def test_production_requires_admin(self, client, other, monkeypatch):
        monkeypatch.setattr(settings, "environment", "production")
        monkeypatch.setattr(settings, "sec_user_agent", "Test test@example.com")
        monkeypatch.setattr(settings, "allow_public_ingest", None)
        r = other.post("/companies", json={"ticker": "INTC"})
        assert r.status_code == 403 and r.json()["error"]["code"] == "forbidden"
        assert other.get("/me").json()["can_ingest"] is False


class TestQaPhaseF:
    """Regression guards for the Phase F security findings (docs/qa/phase-f-report.md)."""

    def test_admin_emails_list_is_authoritative(self, client, other, monkeypatch):
        # F-01: with ADMIN_EMAILS set, registering first does not make a stranger admin
        monkeypatch.setattr(settings, "admin_emails", ["owner@example.com"])
        assert _register(client, "stranger@example.com").json()["role"] == "user"
        assert _register(other, "owner@example.com").json()["role"] == "admin"

    def test_anonymous_daily_cap_per_ip_survives_cookie_reset(self, client, monkeypatch):
        # F-02/F-05: dropping the cookie gives a new visitor, but not a new IP allowance
        monkeypatch.setattr(settings, "ip_anonymous_questions_per_day", 2)
        for _ in range(2):
            client.cookies.clear()
            assert _ask(client, _session(client)).status_code == 200
        client.cookies.clear()
        r = _ask(client, _session(client))
        assert r.status_code == 429 and r.json()["error"]["code"] == "quota_exceeded"

    def test_accounts_are_not_bound_by_the_visitor_ip_cap(self, client, monkeypatch):
        monkeypatch.setattr(settings, "ip_anonymous_questions_per_day", 1)
        monkeypatch.setattr(settings, "admin_emails", ["admin@example.com"])
        _register(client)  # a plain user
        sid = _session(client)
        assert all(_ask(client, sid).status_code == 200 for _ in range(2))

    def test_login_attempts_are_throttled(self, client, monkeypatch):
        # F-03
        monkeypatch.setattr(settings, "ip_logins_per_minute", 3)
        bad = {"email": "x@example.com", "password": "wrong password"}
        codes = [client.post("/auth/login", json=bad).status_code for _ in range(4)]
        assert codes == [401, 401, 401, 429]

    def test_in_flight_questions_count_against_the_quota(self, client, monkeypatch):
        # F-04: a question accepted but not yet stored holds a slot
        from app import limits

        monkeypatch.setattr(settings, "quota_anonymous", 1)
        user_id = client.get("/me").json()["id"]
        assert limits.in_flight.reserve(user_id, stored=0, quota=1)
        r = _ask(client, _session(client))
        assert r.status_code == 429 and r.json()["error"]["code"] == "quota_exceeded"
        assert "1 question." in r.json()["error"]["message"]  # F-13 grammar
        limits.in_flight.release(user_id)
        assert _ask(client, _session(client)).status_code == 200
        assert not limits.in_flight.started  # released after the answer

    def test_weak_secret_and_missing_admins_in_production(self):
        # F-07 and the F-01 startup warning
        from app.core.checks import inspect
        from app.core.config import Settings

        s = Settings(_env_file=None, environment="production", secret_key="a" * 40, admin_emails=[])  # type: ignore[call-arg]
        r = inspect(s)
        assert any("SECRET_KEY is too weak" in e for e in r.errors)
        assert any("ADMIN_EMAILS is empty" in w for w in r.warnings)


class TestQaPhaseFFollowUp:
    """F-05, F-06, F-08 (docs/qa/phase-f-report.md)."""

    def test_logout_revokes_earlier_cookies(self, client):
        _register(client)
        stolen = client.cookies.get("finrag_sid")
        assert client.post("/auth/logout").status_code == 200
        with make_client() as thief:
            thief.cookies.set("finrag_sid", stolen)
            assert thief.get("/me").json()["kind"] == "anonymous"  # the old cookie is dead
        r = client.post(
            "/auth/login", json={"email": "ana@example.com", "password": "correct horse"}
        )
        assert r.status_code == 200 and client.get("/me").json()["kind"] == "account"
        assert client.cookies.get("finrag_sid") != stolen

    def test_visitor_cookie_from_before_versions_still_works(self, client):
        from app.auth import sign

        me = client.get("/me").json()
        assert sign(me["id"]) == client.cookies.get("finrag_sid")  # unchanged token format

    def test_failed_first_request_creates_no_visitor(self, client):
        from sqlalchemy import func, select

        from app.db.engine import session_scope
        from app.db.models import User

        with session_scope() as s:
            before = s.scalar(select(func.count()).select_from(User))
        with make_client() as fresh:
            r = fresh.post("/sessions/does-not-exist/query", json={"question": "q"})
            assert r.status_code == 404
        with session_scope() as s:
            assert s.scalar(select(func.count()).select_from(User)) == before

    def test_idle_visitors_are_purged(self, client):
        from datetime import UTC, datetime, timedelta

        from sqlalchemy import update

        from app.auth import purge_idle_visitors
        from app.db.engine import session_scope
        from app.db.models import User

        idle = client.get("/me").json()["id"]
        with make_client() as other:
            busy = other.get("/me").json()["id"]
            _session(other)  # owns a thread
        old = datetime.now(UTC) - timedelta(days=40)
        with session_scope() as s:
            s.execute(update(User).where(User.id.in_([idle, busy])).values(created_at=old))
        assert purge_idle_visitors(days=30) == 1
        with session_scope() as s:
            assert s.get(User, idle) is None and s.get(User, busy) is not None


def test_stale_job_is_reclaimed_after_missing_heartbeats(temp_db):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    from app import jobs
    from app.db.engine import session_scope
    from app.db.models import Job

    job = jobs.enqueue("ingest_upload", {"document_id": 1})
    claimed = jobs.claim(["ingest_upload"])
    assert claimed and claimed["id"] == job["id"]
    assert jobs.claim(["ingest_upload"]) is None  # running with a fresh heartbeat
    with session_scope() as s:
        s.execute(update(Job).values(heartbeat_at=datetime.now(UTC) - timedelta(minutes=3)))
    again = jobs.claim(["ingest_upload"])
    assert again and again["id"] == job["id"]  # the worker died: reclaimed in minutes
