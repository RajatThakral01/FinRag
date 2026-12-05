"""
Phase 5: production hardening — headers, body limits, config checks, upload sniffing, web app
serving, readiness, budget replay, alerts, admin metrics, job retry, worker shutdown.
"""

from __future__ import annotations

import signal
import threading
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import alerts
from app.core import checks
from app.core.config import Settings, settings
from tests.conftest import make_client


@pytest.fixture
def client(test_client):
    return test_client


# ── security headers & limits ───────────────────────────────────────────────


class TestHeaders:
    def test_security_headers_on_api(self, client):
        r = client.get("/health")
        h = r.headers
        assert h["x-content-type-options"] == "nosniff"
        assert h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "strict-origin-when-cross-origin"
        assert "frame-ancestors 'none'" in h["content-security-policy"]
        assert "strict-transport-security" not in h  # only in production

    def test_docs_page_has_no_csp(self, client):
        r = client.get("http://testserver/docs")
        assert r.status_code == 200
        assert "content-security-policy" not in r.headers

    def test_streamed_responses_get_headers(self, client):
        sid = client.post("/sessions").json()["session_id"]
        with patch("app.api.routes.sessions.run_session_query", side_effect=RuntimeError("x")):
            r = client.post(f"/sessions/{sid}/query/stream", json={"question": "Apple revenue?"})
        assert r.headers["content-type"].startswith("text/event-stream")
        assert r.headers["x-content-type-options"] == "nosniff"


class TestBodyLimits:
    def test_json_body_over_limit(self, client, monkeypatch):
        monkeypatch.setattr(settings, "max_json_kb", 1)
        sid = client.post("/sessions").json()["session_id"]
        r = client.post(f"/sessions/{sid}/query", json={"question": "x" * 2000})
        assert r.status_code == 413
        assert r.json()["error"]["code"] == "payload_too_large"

    def test_chunked_body_over_limit(self, client, monkeypatch):
        monkeypatch.setattr(settings, "max_json_kb", 1)

        def gen():
            yield b'{"title": "'
            yield b"x" * 4096
            yield b'"}'

        r = client.post("/sessions", content=gen(), headers={"content-type": "application/json"})
        assert r.status_code == 413
        assert r.json()["error"]["code"] == "payload_too_large"

    def test_uploads_use_the_upload_limit(self, client, monkeypatch):
        monkeypatch.setattr(settings, "max_json_kb", 1)
        r = client.post(
            "/documents", files={"file": ("a.txt", b"Plain text. " * 400, "text/plain")}
        )
        assert r.status_code == 202

    def test_upload_over_limit(self, client, monkeypatch):
        monkeypatch.setattr(settings, "max_upload_mb", 1)
        big = b"a" * (1024 * 1024 + 200 * 1024)
        r = client.post("/documents", files={"file": ("a.txt", big, "text/plain")})
        assert r.status_code == 413


class TestUploadSniffing:
    @pytest.mark.parametrize(
        ("name", "body"),
        [
            ("report.pdf", b"<html>not a pdf</html>"),
            ("notes.txt", b"MZ\x90\x00\x03 windows executable"),
            ("page.html", b"PK\x03\x04 zip archive"),
            ("notes.md", b"\xff\xfe\x00b\x00i\x00n"),
        ],
    )
    def test_content_must_match_type(self, client, name, body):
        r = client.post("/documents", files={"file": (name, body, "application/octet-stream")})
        assert r.status_code == 415
        assert "doesn't match" in r.json()["error"]["message"]

    def test_client_path_is_dropped_from_filename(self, client):
        r = client.post(
            "/documents", files={"file": ("../../etc/notes.txt", b"Hello there.", "text/plain")}
        )
        assert r.status_code == 202
        assert client.get(f"/documents/{r.json()['id']}").json()["filename"] == "notes.txt"


# ── configuration checks ────────────────────────────────────────────────────


def _prod(**kw) -> Settings:
    base = dict(environment="production", secret_key="9f2c7a1e4b8d0365af1c9e72b4d8063a", cors_origins=[], admin_emails=["ops@acme.com"],
                anthropic_api_key="sk-test", sec_user_agent="Acme ops@acme.com",
                alert_webhook_url="https://hooks.example.com/x")  # fmt: skip
    return Settings(_env_file=None, **{**base, **kw})  # type: ignore[call-arg]


class TestConfigChecks:
    def test_good_production_config(self):
        r = checks.inspect(_prod())
        assert r.errors == [] and r.warnings == []

    def test_missing_or_weak_secret_refuses_to_start(self):
        assert checks.inspect(_prod(secret_key=None)).errors
        assert checks.inspect(_prod(secret_key="changeme")).errors
        with pytest.raises(checks.ConfigError, match="SECRET_KEY"):
            checks.enforce(_prod(secret_key="short"))

    def test_wildcard_cors_is_an_error_and_localhost_a_warning(self):
        assert checks.inspect(_prod(cors_origins=["*"])).errors
        r = checks.inspect(_prod(cors_origins=["http://localhost:3000"]))
        assert not r.errors and any("CORS" in w for w in r.warnings)

    def test_warnings(self):
        r = checks.inspect(_prod(anthropic_api_key=None, sec_user_agent="Acme",
                                 alert_webhook_url=None, daily_budget_usd=0))  # fmt: skip
        text = " ".join(r.warnings)
        for word in ("ANTHROPIC_API_KEY", "contact email", "ALERT_WEBHOOK_URL", "no cap"):
            assert word in text

    def test_development_is_lenient(self):
        r = checks.inspect(Settings(_env_file=None, environment="development"))  # type: ignore[call-arg]
        assert r.errors == []


# ── web app serving ─────────────────────────────────────────────────────────

INDEX = """<!doctype html><html><head><script>
  document.documentElement.classList.add('dark')
</script></head><body><div id="root"></div>
<script type="module" src="/assets/index-abc123.js"></script></body></html>"""


@pytest.fixture
def web(temp_db, monkeypatch, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(INDEX)
    (dist / "assets" / "index-abc123.js").write_text("console.log('app')")
    (dist / "favicon.svg").write_text("<svg/>")
    monkeypatch.setattr(settings, "web_dist", dist)
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    monkeypatch.setattr(settings, "secret_key", "test-secret")
    from app.api.main import create_app

    with TestClient(create_app(), raise_server_exceptions=False) as c:
        yield c


class TestWebApp:
    def test_spa_routes_serve_index_uncached(self, web):
        for path in ("/", "/app", "/app/c/AAPL", "/shared/abc"):
            r = web.get(path)
            assert r.status_code == 200, path
            assert '<div id="root">' in r.text
            assert r.headers["cache-control"] == "no-cache"

    def test_hashed_assets_cached_forever(self, web):
        r = web.get("/assets/index-abc123.js")
        assert r.status_code == 200
        assert "immutable" in r.headers["cache-control"]
        assert web.get("/favicon.svg").headers["cache-control"] == "public, max-age=3600"

    def test_missing_asset_and_api_paths_are_404_json(self, web):
        assert web.get("/assets/missing.js").status_code == 404
        r = web.get("/api/v1/nope")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
        assert web.post("/app").status_code == 404

    def test_api_still_served(self, web):
        assert web.get("/api/v1/health").json()["status"] == "ok"
        assert web.get("/ready").status_code == 200

    def test_no_path_traversal(self, web):
        r = web.get("/..%2f..%2fetc%2fpasswd")
        assert "root:" not in r.text

    def test_csp_allows_only_the_hashed_inline_script(self, web):
        from app.api.web import inline_script_hashes

        csp = web.get("/").headers["content-security-policy"]
        (h,) = inline_script_hashes(INDEX)
        assert f"'{h}'" in csp and "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]


# ── budget replay ───────────────────────────────────────────────────────────


def _store(question, *, answer_source="generated", status="verified", resolved=None,
           sources=None, cost=0.01):  # fmt: skip
    from app.sessions.store import add_turn, create_session

    sid = create_session(None)
    add_turn(sid, question, resolved or question, "retrieve", ["AAPL"],
             "Apple's revenue was $391,035 million [1].",
             details={"answer_source": answer_source, "verification": {"status": status},
                      "citations": [{"n": 1, "chunk_id": "c1", "company": "Apple Inc.",
                                     "ticker": "AAPL", "quotes": ["391,035"]}],
                      "chunk_sources": sources if sources is not None else
                      [{"chunk_id": "c1", "ticker": "AAPL"}],
                      "confidence": "high", "usage": {"cost_usd": cost}})  # fmt: skip


class TestBudgetReplay:
    @pytest.fixture(autouse=True)
    def over_budget(self, monkeypatch):
        monkeypatch.setattr(settings, "daily_budget_usd", 0.005)

    def test_replays_verified_answer_to_same_question(self, client):
        _store("What was Apple's revenue in FY2024?")
        sid = client.post("/sessions").json()["session_id"]
        with patch("app.api.routes.sessions.run_session_query") as run:
            r = client.post(
                f"/sessions/{sid}/query", json={"question": "what was apple's revenue in fy2024"}
            )
        run.assert_not_called()
        assert r.status_code == 200
        body = r.json()
        assert body["replayed"] is True and body["usage"]["cost_usd"] == 0
        assert body["citations"][0]["ticker"] == "AAPL"
        turns = client.get(f"/sessions/{sid}/turns").json()
        assert len(turns) == 1 and turns[0]["details"]["replayed"] is True

    def test_streamed_replay(self, client):
        _store("Apple revenue FY2024")
        sid = client.post("/sessions").json()["session_id"]
        r = client.post(f"/sessions/{sid}/query/stream", json={"question": "Apple revenue FY2024?"})
        assert "event: answer" in r.text and '"replayed": true' in r.text

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"status": "partial"},
            {"answer_source": "refusal"},
            {"resolved": "What was Apple's revenue in FY2023?"},  # a rewritten follow-up
            {"sources": [{"chunk_id": "doc4-0001", "ticker": ""}]},  # someone's private upload
        ],
    )
    def test_unsafe_answers_are_not_replayed(self, client, kwargs):
        _store("What about FY2023?" if "resolved" in kwargs else "Apple revenue FY2024", **kwargs)
        sid = client.post("/sessions").json()["session_id"]
        q = "What about FY2023?" if "resolved" in kwargs else "Apple revenue FY2024"
        r = client.post(f"/sessions/{sid}/query", json={"question": q})
        assert r.status_code == 503
        assert r.json()["error"]["code"] == "budget_exceeded"

    def test_new_question_refused(self, client):
        _store("Apple revenue FY2024")
        sid = client.post("/sessions").json()["session_id"]
        r = client.post(f"/sessions/{sid}/query", json={"question": "Microsoft net income?"})
        assert r.status_code == 503 and r.json()["error"]["code"] == "budget_exceeded"


# ── alerts ──────────────────────────────────────────────────────────────────


@pytest.fixture
def sent(monkeypatch):
    out: list[str] = []
    monkeypatch.setattr(settings, "alert_webhook_url", "https://hooks.example.com/x")
    monkeypatch.setattr(alerts, "_post", out.append)

    class Inline:  # run the "background" send synchronously
        def __init__(self, target, args, **_):
            self.target, self.args = target, args

        def start(self):
            self.target(*self.args)

    monkeypatch.setattr(alerts.threading, "Thread", Inline)
    alerts.reset()
    yield out
    alerts.reset()


class TestAlerts:
    def test_not_configured_sends_nothing(self, monkeypatch):
        monkeypatch.setattr(settings, "alert_webhook_url", None)
        assert alerts.send("x") is False

    def test_dedupe_within_cooldown(self, sent):
        assert alerts.send("boom", key="k")
        assert not alerts.send("boom", key="k")
        assert alerts.send("other", key="k2")
        assert len(sent) == 2 and sent[0].endswith("boom")

    def test_budget_thresholds_once_per_day(self, sent):
        alerts.budget(5.0, 10.0)
        assert sent == []
        alerts.budget(8.5, 10.0)
        alerts.budget(9.0, 10.0)
        assert len(sent) == 1 and "80 %" in sent[0]
        alerts.budget(10.0, 10.0)
        alerts.budget(12.0, 10.0)
        assert len(sent) == 2 and "100 %" in sent[1]

    def test_budget_alert_from_question_check(self, client, sent, monkeypatch):
        monkeypatch.setattr(settings, "daily_budget_usd", 0.01)
        _store("Apple revenue FY2024", cost=0.009)
        sid = client.post("/sessions").json()["session_id"]
        with patch("app.api.routes.sessions.run_session_query", side_effect=RuntimeError("x")):
            client.post(f"/sessions/{sid}/query", json={"question": "Apple?"})
        assert any("80 %" in s for s in sent)

    def test_unhandled_query_error_alerts(self, client, sent):
        sid = client.post("/sessions").json()["session_id"]
        with patch("app.api.routes.sessions.run_session_query", side_effect=KeyError("boom")):
            r = client.post(f"/sessions/{sid}/query", json={"question": "Apple?"})
        assert r.status_code == 500
        assert any("KeyError" in s for s in sent)

    def test_permanent_job_failure_alerts(self, temp_db, sent):
        from app import jobs
        from app.ingestion.uploads import UploadError

        def broken(payload, progress):
            raise UploadError("No text could be extracted from this file.")

        jobs.enqueue("ingest_upload", {"document_id": 1})
        jobs.run_one({"ingest_upload": broken})
        assert len(sent) == 1 and "failed permanently" in sent[0]


# ── admin: metrics and job retry ────────────────────────────────────────────


def _admin(c):
    r = c.post("/auth/register", json={"email": "admin@example.com", "password": "correct horse"})
    assert r.status_code == 201 and r.json()["role"] == "admin"


class TestAdmin:
    def test_metrics_admin_only(self, client):
        assert client.get("/admin/metrics").status_code == 403
        with make_client() as c:
            _admin(c)
            assert client.get("/admin/metrics").status_code == 403  # still a visitor

    def test_metrics_aggregation(self, client):
        from app import jobs
        from app.sessions.store import add_turn, create_session

        sid = create_session(None)
        for i, (src, status, lat, cost) in enumerate(
            [("generated", "verified", 1000, 0.01), ("generated", "partial", 3000, 0.02),
             ("refusal", None, 200, 0.001), ("generated", "verified", 2000, 0.01)]
        ):  # fmt: skip
            details = {"answer_source": src, "cache_hit": i == 3,
                       "usage": {"latency_ms": lat, "cost_usd": cost}}  # fmt: skip
            if status:
                details["verification"] = {"status": status}
            add_turn(sid, f"q{i}", f"q{i}", "retrieve", [], "a", details=details)
        add_turn(sid, "q5", "q5", "", [], "", error_message="boom", details={})
        j = jobs.enqueue("ingest_company", {"ticker": "ZZZ"})
        jobs.claim()
        jobs.fail(j["id"], "No 10-K filings", retry=False)

        _admin(client)
        m = client.get("/admin/metrics?days=7").json()
        t = m["totals"]
        assert t["questions"] == 5 and t["errors"] == 1
        assert t["cost_usd"] == pytest.approx(0.041)
        assert t["answer_sources"]["generated"] == 3
        assert t["verified_rate"] == pytest.approx(0.667, abs=0.001)
        assert t["cache_hit_rate"] == pytest.approx(0.2)
        assert t["latency_p50_ms"] == 1500  # 200, 1000, 2000, 3000
        assert len(m["series"]) == 7 and m["series"][-1]["questions"] == 5
        assert m["jobs"]["failed"] == 1
        assert m["failed_jobs"][0]["message"] == "No 10-K filings"
        assert m["budget"]["daily_usd"] == settings.daily_budget_usd

    def test_retry_failed_job(self, client):
        from app import jobs

        j = jobs.enqueue("ingest_company", {"ticker": "ZZZ"})
        assert client.post(f"/jobs/{j['id']}/retry").status_code == 403
        _admin(client)
        assert client.post(f"/jobs/{j['id']}/retry").status_code == 409  # still queued
        jobs.claim()
        jobs.fail(j["id"], "boom", retry=False)
        r = client.post(f"/jobs/{j['id']}/retry")
        assert r.status_code == 200
        assert r.json()["status"] == "queued" and r.json()["attempts"] == 0
        assert client.post("/jobs/9999/retry").status_code == 404


# ── worker shutdown ─────────────────────────────────────────────────────────


class TestWorkerShutdown:
    def test_sigterm_stops_claiming_then_second_exits(self):
        from app import worker

        stop = threading.Event()
        old = signal.getsignal(signal.SIGTERM), signal.getsignal(signal.SIGINT)
        try:
            worker.install_shutdown(stop)
            handler = signal.getsignal(signal.SIGTERM)
            assert callable(handler)
            handler(signal.SIGTERM, None)
            assert stop.is_set()
            with pytest.raises(SystemExit):
                handler(signal.SIGTERM, None)
        finally:
            signal.signal(signal.SIGTERM, old[0])
            signal.signal(signal.SIGINT, old[1])

    def test_run_exits_when_stopped(self, temp_db):
        from app import worker

        stop = threading.Event()
        stop.set()
        worker.run(stop)  # returns immediately instead of polling forever


class TestUploadStorage:
    def test_bytes_live_in_the_database_until_indexed(self, client, tmp_path):
        from sqlalchemy import func, select

        from app import jobs
        from app.db.engine import session_scope
        from app.db.models import UploadFile
        from app.worker import HANDLERS

        r = client.post("/documents", files={"file": ("n.txt", b"Churn fell to 3%.", "text/plain")})
        assert r.status_code == 202
        assert (
            not list((tmp_path / "uploads").glob("*")) if (tmp_path / "uploads").exists() else True
        )
        with session_scope() as s:
            assert s.scalar(select(func.count()).select_from(UploadFile)) == 1
        fake = lambda texts: [[1.0] + [0.0] * (settings.embedding_dim - 1) for _ in texts]  # noqa: E731
        with patch("app.ingestion.uploads.embed_documents", fake):
            while jobs.run_one(HANDLERS):
                pass
        assert client.get(f"/documents/{r.json()['id']}").json()["status"] == "ready"
        with session_scope() as s:
            assert s.scalar(select(func.count()).select_from(UploadFile)) == 0


def test_hosted_database_urls_get_the_psycopg_driver():
    s = Settings(_env_file=None, database_url="postgres://u:p@host:5432/db")  # type: ignore[call-arg]
    assert s.database_url == "postgresql+psycopg://u:p@host:5432/db"


def test_example_placeholders_count_as_unset():
    s = Settings(_env_file=None, anthropic_api_key="your_anthropic_api_key_here",  # type: ignore[call-arg]
                 sec_user_agent="Your Company Name you@yourcompany.com")  # fmt: skip
    assert s.anthropic_api_key is None and s.sec_user_agent is None


def test_request_id_is_echoed_only_when_safe(client):
    assert (
        client.get("/health", headers={"X-Request-ID": "abc-123"}).headers["X-Request-ID"]
        == "abc-123"
    )
    r = client.get("/health", headers={"X-Request-ID": "x\\ninjected log line"})
    assert (
        r.headers["X-Request-ID"] != "x\\ninjected log line"
        and len(r.headers["X-Request-ID"]) == 12
    )
