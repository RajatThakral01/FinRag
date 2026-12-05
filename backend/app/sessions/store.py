"""
Conversation sessions and turns (Postgres).

Turns keep both the raw and the resolved question (for debugging follow-up
resolution) plus the full answer details (citations, verification, usage) so a
reloaded conversation renders exactly as it was answered.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, select, update

from app.db.engine import session_scope
from app.db.models import ChatSession, Document, SessionDocument, Turn


def _title(question: str, limit: int = 80) -> str:
    """A thread title: the question, cut at a word boundary with an ellipsis (QA D-18)."""
    q = " ".join(question.split())
    if len(q) <= limit:
        return q
    cut = q[: limit - 1].rsplit(" ", 1)[0].rstrip(",;:-")
    return f"{cut}…"


def _session_dict(s: ChatSession) -> dict[str, Any]:
    return {
        "session_id": s.session_id,
        "user_id": s.user_id,
        "title": s.title,
        "shared": s.share_token is not None,
        "featured": s.featured_at is not None,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "last_active": s.last_active.isoformat() if s.last_active else None,
    }


def _turn_dict(t: Turn) -> dict[str, Any]:
    return {
        "turn_id": t.turn_id,
        "session_id": t.session_id,
        "turn_number": t.turn_number,
        "raw_question": t.raw_question,
        "resolved_question": t.resolved_question,
        "route": t.route,
        "companies": list(t.companies or []),
        "final_answer": t.final_answer,
        "error_message": t.error_message,
        "details": t.details or {},
        "created_at": t.created_at.isoformat() if t.created_at else None,
    }


def create_session(user_id: str | None = None) -> str:
    session_id = str(uuid.uuid4())
    with session_scope() as s:
        s.add(ChatSession(session_id=session_id, user_id=user_id))
    return session_id


def get_session(session_id: str) -> dict | None:
    with session_scope() as s:
        row = s.get(ChatSession, session_id)
        return _session_dict(row) if row else None


def update_session_title(session_id: str, title: str) -> None:
    with session_scope() as s:
        s.execute(
            update(ChatSession).where(ChatSession.session_id == session_id).values(title=title)
        )


def list_sessions(user_id: str | None = None) -> list[dict]:
    """A user's sessions (all sessions when user_id is None), most recently active first."""
    with session_scope() as s:
        q = select(ChatSession).order_by(ChatSession.last_active.desc())
        if user_id is not None:
            q = q.where(ChatSession.user_id == user_id)
        return [_session_dict(r) for r in s.scalars(q).all()]


def delete_session(session_id: str) -> None:
    with session_scope() as s:
        s.execute(delete(ChatSession).where(ChatSession.session_id == session_id))


def add_turn(
    session_id: str,
    raw_question: str,
    resolved_question: str,
    route: str = "",
    companies: list[str] | None = None,
    final_answer: str = "",
    error_message: str | None = None,
    details: dict | None = None,
) -> int:
    """Append a turn. The first turn titles the session (first 50 chars of the question)."""
    now = datetime.now(UTC)
    with session_scope() as s:
        session = s.get(ChatSession, session_id, with_for_update=True)
        if session is None:
            raise KeyError(session_id)
        count = s.scalar(select(func.count()).where(Turn.session_id == session_id)) or 0
        if count == 0 and not session.title:
            session.title = _title(raw_question)
        session.last_active = now
        turn = Turn(
            session_id=session_id,
            turn_number=count + 1,
            raw_question=raw_question,
            resolved_question=resolved_question,
            route=route,
            companies=sorted(companies or []),
            final_answer=final_answer,
            error_message=error_message,
            details=details or {},
        )
        s.add(turn)
        s.flush()
        return turn.turn_id


def get_history(session_id: str, last_n: int | None = None) -> list[dict]:
    """Turns oldest-first. `last_n` keeps only the N most recent; None returns all."""
    with session_scope() as s:
        q = select(Turn).where(Turn.session_id == session_id).order_by(Turn.turn_number.desc())
        if last_n is not None:
            q = q.limit(last_n)
        rows = s.scalars(q).all()
        return [_turn_dict(t) for t in reversed(rows)]


def session_document_ids(session_id: str) -> list[int]:
    with session_scope() as s:
        return list(
            s.scalars(
                select(SessionDocument.document_id).where(SessionDocument.session_id == session_id)
            )
        )


def set_session_documents(session_id: str, document_ids: list[int]) -> None:
    with session_scope() as s:
        s.execute(delete(SessionDocument).where(SessionDocument.session_id == session_id))
        s.add_all(
            SessionDocument(session_id=session_id, document_id=d)
            for d in dict.fromkeys(document_ids)
        )


def documents_for(document_ids: list[int]) -> list[dict]:
    if not document_ids:
        return []
    with session_scope() as s:
        rows = s.scalars(select(Document).where(Document.id.in_(document_ids))).all()
        return [{"id": d.id, "title": d.title, "status": d.status} for d in rows]


def share_session(session_id: str) -> str:
    """Create (or return) the read-only share token for a session."""
    with session_scope() as s:
        row = s.get(ChatSession, session_id)
        if row is None:
            raise KeyError(session_id)
        if not row.share_token:
            row.share_token = secrets.token_urlsafe(16)[:22]
        return row.share_token


def unshare_session(session_id: str) -> None:
    """Revoke the link; a revoked thread can't stay on the landing page either."""
    with session_scope() as s:
        s.execute(
            update(ChatSession)
            .where(ChatSession.session_id == session_id)
            .values(share_token=None, featured_at=None)
        )


def feature_session(session_id: str, featured: bool) -> str | None:
    """Show (or stop showing) a thread on the landing page. Featuring also shares it."""
    token = share_session(session_id) if featured else None
    with session_scope() as s:
        s.execute(
            update(ChatSession)
            .where(ChatSession.session_id == session_id)
            .values(featured_at=datetime.now(UTC) if featured else None)
        )
    return token


def _publishable(turn: Turn) -> bool:
    """A generated answer whose figures verified, sourced only from public filings."""
    d = turn.details or {}
    return (
        d.get("answer_source") == "generated"
        and not turn.error_message
        and (d.get("verification") or {}).get("status") in ("verified", "no_figures")
        and all(src.get("ticker") for src in d.get("chunk_sources") or [])
    )


def showcase(limit: int = 3) -> list[dict[str, Any]]:
    """The first publishable answer of each featured, shared thread (newest featured first)."""
    out: list[dict[str, Any]] = []
    with session_scope() as s:
        rows = s.scalars(
            select(ChatSession)
            .where(ChatSession.featured_at.is_not(None), ChatSession.share_token.is_not(None))
            .order_by(ChatSession.featured_at.desc())
            .limit(limit * 3)
        ).all()
        for row in rows:
            turns = s.scalars(
                select(Turn).where(Turn.session_id == row.session_id).order_by(Turn.turn_number)
            ).all()
            turn = next((t for t in turns if _publishable(t)), None)
            if turn is None:
                continue
            out.append({"token": row.share_token, "title": row.title, "turn": _turn_dict(turn)})
            if len(out) == limit:
                break
    return out


def get_shared(token: str) -> dict[str, Any] | None:
    """A shared thread: title + turns (answers only — no owner information)."""
    with session_scope() as s:
        row = s.scalar(select(ChatSession).where(ChatSession.share_token == token))
        if row is None:
            return None
        session_id, title, created = row.session_id, row.title, row.created_at
    return {
        "title": title,
        "created_at": created.isoformat() if created else None,
        "turns": get_history(session_id, last_n=None),
    }
