"""Phase 6: landing showcase (featured threads) and deleting your data."""

from __future__ import annotations

import pytest

from app.api.routes import public
from tests.conftest import make_client


@pytest.fixture
def client(test_client):
    public.invalidate_showcase()
    yield test_client
    public.invalidate_showcase()


def _admin(c):
    r = c.post("/auth/register", json={"email": "admin@example.com", "password": "correct horse"})
    assert r.status_code == 201 and r.json()["role"] == "admin"


def _thread(c, *, status="verified", sources=None, source="generated") -> str:
    from app.sessions.store import add_turn

    sid = c.post("/sessions").json()["session_id"]
    add_turn(sid, "Apple revenue FY2024?", "Apple revenue FY2024?", "retrieve", ["AAPL"],
             "Apple's revenue was $391,035 million [1].",
             details={"answer_source": source, "verification": {"status": status},
                      "chunk_sources": sources if sources is not None else [{"chunk_id": "c1", "ticker": "AAPL"}],
                      "citations": [], "usage": {"cost_usd": 0.003}})  # fmt: skip
    return sid


class TestShowcase:
    def test_empty_by_default(self, client):
        assert client.get("/showcase").json() == []

    def test_admin_features_a_thread(self, client):
        _admin(client)
        sid = _thread(client)
        r = client.post(f"/sessions/{sid}/feature")
        assert r.status_code == 200 and r.json()["token"]
        session = next(s for s in client.get("/sessions").json() if s["session_id"] == sid)
        assert session["featured"] and session["shared"]  # featuring shares it
        with make_client() as stranger:
            items = stranger.get("/showcase").json()
        assert len(items) == 1
        item = items[0]
        assert item["token"] == r.json()["token"]
        assert item["turn"]["final_answer"].startswith("Apple's revenue")
        assert "user_id" not in str(item) and "session_id" not in item

    def test_only_admins_feature(self, client):
        sid = _thread(client)
        assert client.post(f"/sessions/{sid}/feature").status_code == 403

    def test_admins_cannot_feature_others_threads(self, client):
        with make_client() as other:
            sid = _thread(other)
        _admin(client)
        assert client.post(f"/sessions/{sid}/feature").status_code == 404

    @pytest.mark.parametrize(
        "kwargs",
        [
            {"status": "partial"},
            {"source": "refusal"},
            {"sources": [{"chunk_id": "doc1-0001", "ticker": ""}]},
        ],
    )
    def test_unpublishable_answers_are_never_shown(self, client, kwargs):
        _admin(client)
        sid = _thread(client, **kwargs)
        client.post(f"/sessions/{sid}/feature")
        assert client.get("/showcase").json() == []

    def test_unshare_or_unfeature_removes_it(self, client):
        _admin(client)
        a, b = _thread(client), _thread(client)
        client.post(f"/sessions/{a}/feature")
        client.post(f"/sessions/{b}/feature")
        assert len(client.get("/showcase").json()) == 2
        client.delete(f"/sessions/{a}/share")
        client.delete(f"/sessions/{b}/feature")
        assert client.get("/showcase").json() == []


class TestDeleteMe:
    def test_deletes_everything_and_signs_out(self, client, other):
        from sqlalchemy import func, select

        from app.db.engine import session_scope
        from app.db.models import ApiKey, Document, Turn, User

        _admin(client)
        _thread(client)
        client.post("/api-keys", json={"name": "script"})
        up = client.post(
            "/documents", files={"file": ("n.txt", b"Churn fell to 3%.", "text/plain")}
        )
        assert up.status_code == 202
        keep = _thread(other)
        me = client.get("/me").json()["id"]

        r = client.delete("/me")
        assert r.status_code == 200 and r.json() == {"threads": 1, "documents": 1}
        assert 'finrag_sid=""' in r.headers["set-cookie"] or "Max-Age=0" in r.headers["set-cookie"]
        with session_scope() as s:
            assert s.get(User, me) is None
            assert s.scalar(select(func.count()).select_from(Document)) == 0
            assert s.scalar(select(func.count()).select_from(ApiKey)) == 0
            assert s.scalar(select(func.count()).where(Turn.session_id == keep)) == 1
        client.cookies.clear()
        assert client.get("/me").json()["id"] != me  # a fresh visitor
        assert other.get(f"/sessions/{keep}/turns").status_code == 200

    def test_anonymous_visitor_can_delete(self, client):
        _thread(client)
        assert client.delete("/me").json()["threads"] == 1


@pytest.fixture
def other(test_client):
    with make_client() as c:
        yield c


def test_unhandled_errors_keep_the_request_id(client, monkeypatch):
    from app.api.routes import public as pub

    def boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(pub, "corpus_stats", boom)
    monkeypatch.setattr(pub, "_stats_cache", None)
    r = client.get("/stats", headers={"X-Request-ID": "trace-me-1"})
    assert r.status_code == 500
    assert r.json()["error"]["request_id"] == "trace-me-1"
    assert r.headers["X-Request-ID"] == "trace-me-1"
