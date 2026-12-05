"""
Shared fixtures.

Database tests run against a real Postgres + pgvector (TEST_DATABASE_URL, default the
local dev cluster's `finrag_test` database). Without one they are skipped — unless
REQUIRE_DB=1 (CI), where a missing database is an error.
"""

import os

import pytest
from sqlalchemy import create_engine, text

from app.core.config import settings

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://finrag@localhost:5433/finrag_test"
)
TABLES = (
    "upload_files, chunks, documents, financial_facts, companies, turns, session_documents, sessions, "
    "answer_cache, jobs, api_keys, users"
)


@pytest.fixture(scope="session")
def pg_url():
    try:
        engine = create_engine(TEST_DATABASE_URL)
        with engine.connect() as conn:
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            conn.commit()
        engine.dispose()
    except Exception as e:
        if os.environ.get("REQUIRE_DB") == "1":
            raise
        pytest.skip(
            f"Postgres not available at {TEST_DATABASE_URL} ({type(e).__name__}); run make db-up"
        )

    from alembic.config import Config

    from alembic import command

    cfg = Config(str(settings.data_dir.parent / "backend" / "alembic.ini"))
    cfg.set_main_option("script_location", str(settings.data_dir.parent / "backend" / "alembic"))
    cfg.attributes["database_url"] = TEST_DATABASE_URL
    command.upgrade(cfg, "head")
    return TEST_DATABASE_URL


@pytest.fixture
def temp_db(pg_url, monkeypatch):
    """A clean test database for one test (all tables truncated)."""
    monkeypatch.setattr(settings, "database_url", pg_url)
    from app.db.engine import get_engine
    from app.limits import reset_windows
    from app.retrieval.companies import registry

    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    registry.invalidate()
    reset_windows()
    yield pg_url
    registry.invalidate()


def make_client():
    """A browser-like client for /api/v1 (keeps its own visitor cookie)."""
    from fastapi.testclient import TestClient

    from app.api.main import app

    return TestClient(app, base_url="http://testserver/api/v1", raise_server_exceptions=False)


@pytest.fixture
def test_client(temp_db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "worker_in_process", False)
    monkeypatch.setattr(settings, "data_dir", tmp_path)  # uploads + signing secret stay in the test
    monkeypatch.setattr(settings, "secret_key", "test-secret")
    from app.auth import _secret

    _secret.cache_clear()
    with make_client() as client:
        yield client
    _secret.cache_clear()
