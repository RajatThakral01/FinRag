"""Phase 4 API additions: filing context, share links, corpus stats."""

from __future__ import annotations

from datetime import date

import pytest

from app.core.config import settings
from tests.conftest import make_client


@pytest.fixture
def client(test_client):
    return test_client


def _filing(n: int = 5, workspace_id: str | None = None) -> None:
    from app.db.engine import session_scope
    from app.db.models import Chunk, Company, Document

    vec = [0.0] * settings.embedding_dim
    with session_scope() as s:
        if workspace_id is None:
            s.add(Company(ticker="ZZZ", cik=1, name="Zed Inc.", aliases=[]))
            s.flush()
        doc = Document(ticker="ZZZ" if workspace_id is None else None, kind="10-K", accession=None if workspace_id else "acc-1",
                       fiscal_year=2024, period_end=date(2024, 12, 31), title="Zed 10-K",
                       workspace_id=workspace_id, status="ready", chunk_count=n)  # fmt: skip
        s.add(doc)
        s.flush()
        prefix = "p" if workspace_id is None else "w"
        s.add_all(
            Chunk(id=f"{prefix}-{i}", document_id=doc.id, ticker="ZZZ" if workspace_id is None else "",
                  fiscal_year=2024, position=i, item="Item 7", section_name="MD&A", chunk_type="prose",
                  table_name="", text=f"passage {i}", embedding=vec)
            for i in range(n)
        )  # fmt: skip


class TestContext:
    def test_neighbours(self, client):
        _filing()
        r = client.get("/chunks/p-2/context?before=1&after=5")
        assert r.status_code == 200
        body = r.json()
        assert body["chunk"]["text"] == "passage 2"
        assert [c["chunk_id"] for c in body["before"]] == ["p-1"]
        assert [c["chunk_id"] for c in body["after"]] == ["p-3", "p-4"]
        assert body["chunk"]["metadata"]["period_end"] == "2024-12-31"
        assert "position" not in body["chunk"]["metadata"]

    def test_private_document_context(self, client):
        me = client.get("/me").json()["id"]
        _filing(3, workspace_id=me)
        assert client.get("/chunks/w-1/context").status_code == 200
        with make_client() as other:
            assert other.get("/chunks/w-1/context").status_code == 404

    def test_unknown(self, client):
        assert client.get("/chunks/nope/context").status_code == 404


class TestSharing:
    def test_share_read_revoke(self, client):
        from app.sessions.store import add_turn

        sid = client.post("/sessions", json={"title": "Apple margins"}).json()["session_id"]
        add_turn(sid, "Q?", "Q?", "retrieve", ["AAPL"], "A.", details={"confidence": "high"})
        token = client.post(f"/sessions/{sid}/share").json()["token"]
        assert client.post(f"/sessions/{sid}/share").json()["token"] == token  # stable
        assert client.get("/sessions").json()[0]["shared"] is True

        with make_client() as stranger:
            r = stranger.get(f"/shared/{token}")
            assert r.status_code == 200
            body = r.json()
            assert body["title"] == "Apple margins"
            assert body["turns"][0]["final_answer"] == "A."
            assert "user_id" not in r.text and sid not in r.text
            assert stranger.post(f"/sessions/{sid}/share").status_code == 404

        assert client.delete(f"/sessions/{sid}/share").status_code == 200
        assert client.get(f"/shared/{token}").status_code == 404


def test_stats(client):
    import app.api.routes.public as public

    public._stats_cache = None
    _filing(4)
    assert client.get("/stats").json() == {"companies": 1, "filings": 1, "passages": 4, "facts": 0}
    public._stats_cache = None
