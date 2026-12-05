"""
ORM models — the single store.

companies ─< documents ─< chunks          (text + embedding + full-text vector)
companies ─< financial_facts              (XBRL Company Facts, one value per metric/year)
sessions ─< turns                         (conversation history)
answer_cache                              (semantic retrieval cache)
jobs                                      (background ingestion queue)
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, ClassVar

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Computed,
    Date,
    DateTime,
    Double,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

EMBEDDING_DIM = 768


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        dict[str, Any]: JSONB,
        list[str]: ARRAY(String),
    }


def _now() -> Any:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Company(Base):
    __tablename__ = "companies"

    ticker: Mapped[str] = mapped_column(String(12), primary_key=True)
    cik: Mapped[int] = mapped_column(Integer, unique=True)
    name: Mapped[str] = mapped_column(String(200))
    aliases: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    sic_description: Mapped[str | None] = mapped_column(String(200))
    exchange: Mapped[str | None] = mapped_column(String(40))
    fiscal_year_end: Mapped[str | None] = mapped_column(String(4))  # MMDD
    added_at: Mapped[datetime] = _now()

    documents: Mapped[list[Document]] = relationship(back_populates="company")


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    kind: Mapped[str] = mapped_column(String(12), default="anonymous")  # anonymous | account
    role: Mapped[str] = mapped_column(String(12), default="user")  # user | admin
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str | None] = mapped_column(Text)
    # bumped on sign-out: every cookie issued before it stops working (QA F-08)
    session_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    created_at: Mapped[datetime] = _now()
    last_seen: Mapped[datetime] = _now()


class ApiKey(Base):
    __tablename__ = "api_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    prefix: Mapped[str] = mapped_column(String(16))  # shown in the UI: frk_ab12…
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)  # sha256 of the full key
    created_at: Mapped[datetime] = _now()
    last_used: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SessionDocument(Base):
    __tablename__ = "session_documents"

    session_id: Mapped[str] = mapped_column(
        ForeignKey("sessions.session_id", ondelete="CASCADE"), primary_key=True
    )
    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ticker: Mapped[str | None] = mapped_column(ForeignKey("companies.ticker", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))  # 10-K | 10-Q | upload
    accession: Mapped[str | None] = mapped_column(String(25), unique=True)
    fiscal_year: Mapped[int | None] = mapped_column(Integer)
    period_end: Mapped[date | None] = mapped_column(Date)
    filed_at: Mapped[date | None] = mapped_column(Date)
    source_url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    workspace_id: Mapped[str | None] = mapped_column(String(64))  # null = public corpus
    status: Mapped[str] = mapped_column(String(16), default="ready")  # processing | ready | failed
    error: Mapped[str | None] = mapped_column(Text)
    filename: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    ingested_at: Mapped[datetime] = _now()

    company: Mapped[Company | None] = relationship(back_populates="documents")

    __table_args__ = (Index("ix_documents_ticker_year", "ticker", "fiscal_year"),)


class UploadFile(Base):
    """An uploaded file's bytes, kept until the worker has indexed it (no shared disk needed)."""

    __tablename__ = "upload_files"

    document_id: Mapped[int] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True
    )
    kind: Mapped[str] = mapped_column(String(8))
    data: Mapped[bytes] = mapped_column(LargeBinary)


class Chunk(Base):
    __tablename__ = "chunks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    ticker: Mapped[str] = mapped_column(String(12))  # "" for uploaded documents
    fiscal_year: Mapped[int | None] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer)
    item: Mapped[str] = mapped_column(String(8), default="")
    section_name: Mapped[str] = mapped_column(Text, default="")
    chunk_type: Mapped[str] = mapped_column(String(8))  # prose | table
    table_name: Mapped[str] = mapped_column(Text, default="")
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIM))
    tsv: Mapped[Any] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True)
    )

    __table_args__ = (
        Index("ix_chunks_ticker_year", "ticker", "fiscal_year"),
        Index("ix_chunks_document", "document_id"),
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class FinancialFact(Base):
    __tablename__ = "financial_facts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ticker: Mapped[str] = mapped_column(ForeignKey("companies.ticker", ondelete="CASCADE"))
    metric: Mapped[str] = mapped_column(String(40))
    concept: Mapped[str] = mapped_column(String(120))
    label: Mapped[str] = mapped_column(String(80))
    fiscal_year: Mapped[int] = mapped_column(Integer)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    value: Mapped[float] = mapped_column(Double)
    unit: Mapped[str] = mapped_column(String(20))
    accession: Mapped[str] = mapped_column(String(25))
    form: Mapped[str] = mapped_column(String(10))

    __table_args__ = (UniqueConstraint("ticker", "metric", "fiscal_year"),)


class ChatSession(Base):
    __tablename__ = "sessions"

    session_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str | None] = mapped_column(Text)
    share_token: Mapped[str | None] = mapped_column(String(32), unique=True, index=True)
    featured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # landing page
    created_at: Mapped[datetime] = _now()
    last_active: Mapped[datetime] = _now()

    turns: Mapped[list[Turn]] = relationship(
        back_populates="session", cascade="all, delete-orphan", passive_deletes=True
    )


class Turn(Base):
    __tablename__ = "turns"

    turn_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("sessions.session_id", ondelete="CASCADE"))
    turn_number: Mapped[int] = mapped_column(Integer)
    raw_question: Mapped[str] = mapped_column(Text)
    resolved_question: Mapped[str] = mapped_column(Text)
    route: Mapped[str] = mapped_column(String(20), default="")
    companies: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    final_answer: Mapped[str] = mapped_column(Text, default="")
    error_message: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = _now()

    session: Mapped[ChatSession] = relationship(back_populates="turns")

    __table_args__ = (UniqueConstraint("session_id", "turn_number"),)


class AnswerCache(Base):
    __tablename__ = "answer_cache"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    route: Mapped[str] = mapped_column(String(20))
    tickers: Mapped[list[str]] = mapped_column(ARRAY(String))
    key: Mapped[str] = mapped_column(Text)  # metric|years
    question: Mapped[str] = mapped_column(Text)
    embedding: Mapped[Any] = mapped_column(Vector(EMBEDDING_DIM))
    chunks: Mapped[dict[str, Any]] = mapped_column(JSONB)  # {"chunks": [...]} retrieval payload
    hits: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = _now()

    __table_args__ = (Index("ix_cache_lookup", "route", "key"),)


class Job(Base):
    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(
        String(12), default="queued"
    )  # queued|running|succeeded|failed
    stage: Mapped[str] = mapped_column(String(40), default="queued")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str | None] = mapped_column(Text)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    created_at: Mapped[datetime] = _now()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (Index("ix_jobs_status_created", "status", "created_at"),)
