"""Engine + session factory. One engine per process (and per DATABASE_URL)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings


class DatabaseError(RuntimeError):
    """The database is unreachable or not migrated."""


@lru_cache(maxsize=4)
def _engine(url: str) -> Engine:
    return create_engine(
        url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_pool_size,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},  # fail fast when the database is down (QA F-11)
    )


def get_engine() -> Engine:
    return _engine(settings.database_url)


@lru_cache(maxsize=4)
def _factory(url: str) -> sessionmaker[Session]:
    return sessionmaker(_engine(url), expire_on_commit=False)


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope: commit on success, roll back on error."""
    session = _factory(settings.database_url)()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database() -> None:
    """Fail fast with a readable message if Postgres is down or unmigrated."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1 FROM alembic_version"))
    except Exception as e:
        raise DatabaseError(
            f"Database not ready at {get_engine().url.render_as_string(hide_password=True)}: "
            f"{type(e).__name__}. Start Postgres (make db-up) and run migrations (make migrate)."
        ) from e
