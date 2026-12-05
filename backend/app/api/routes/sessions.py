"""Conversations: create/list/rename/delete, ask (blocking or streamed), attach documents."""

from __future__ import annotations

import json
import logging
import queue
import threading
from collections.abc import Callable, Iterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from app import limits, replay
from app.api import schemas
from app.api.deps import AdminUser, CurrentUser, client_ip, owned_session
from app.api.errors import ApiError, from_exception
from app.api.routes import public
from app.ingestion import uploads
from app.pipeline.graph import run_session_query
from app.sessions.store import (
    add_turn,
    create_session,
    delete_session,
    feature_session,
    get_history,
    get_session,
    list_sessions,
    session_document_ids,
    set_session_documents,
    share_session,
    unshare_session,
    update_session_title,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/sessions", tags=["sessions"])


def _public(session: dict[str, Any]) -> dict[str, Any]:
    return {
        k: session.get(k)
        for k in ("session_id", "title", "shared", "featured", "created_at", "last_active")
    }


@router.post("", response_model=schemas.SessionCreated, status_code=201)
def create_new_session(
    user: CurrentUser, request: schemas.SessionCreate | None = None
) -> dict[str, Any]:
    session_id = create_session(user.id)
    if request and request.title and request.title.strip():
        update_session_title(session_id, request.title.strip())
    session = get_session(session_id)
    assert session is not None
    return {"session_id": session_id, "created_at": session["created_at"]}


@router.get("", response_model=list[schemas.SessionOut])
def get_all_sessions(user: CurrentUser) -> list[dict[str, Any]]:
    """Your conversations, most recently active first."""
    return [_public(s) for s in list_sessions(user.id)]


@router.put("/{session_id}/title", response_model=schemas.Ok)
def rename_session(
    session_id: str, request: schemas.TitleUpdate, user: CurrentUser
) -> dict[str, Any]:
    owned_session(session_id, user)
    title = request.title.strip()
    if not title:
        raise ApiError(422, "validation_error", "Title cannot be empty.")
    update_session_title(session_id, title)
    return {"ok": True}


@router.delete("/{session_id}", response_model=schemas.Ok)
def remove_session(session_id: str, user: CurrentUser) -> dict[str, Any]:
    owned_session(session_id, user)
    delete_session(session_id)
    return {"ok": True}


@router.get("/{session_id}/turns", response_model=list[schemas.TurnOut])
def get_session_turns(session_id: str, user: CurrentUser) -> list[dict[str, Any]]:
    """All turns, oldest first."""
    owned_session(session_id, user)
    return get_history(session_id, last_n=None)


@router.post("/{session_id}/share", response_model=schemas.ShareOut)
def share(session_id: str, user: CurrentUser) -> dict[str, Any]:
    """Create a read-only link to this conversation (`/shared/{token}`)."""
    owned_session(session_id, user)
    return {"token": share_session(session_id)}


@router.delete("/{session_id}/share", response_model=schemas.Ok)
def unshare(session_id: str, user: CurrentUser) -> dict[str, Any]:
    owned_session(session_id, user)
    unshare_session(session_id)
    public.invalidate_showcase()
    return {"ok": True}


@router.post("/{session_id}/feature", response_model=schemas.ShareOut)
def feature(session_id: str, user: AdminUser) -> dict[str, Any]:
    """Show this thread's first verified answer on the landing page (admins; also shares it)."""
    owned_session(session_id, user)
    token = feature_session(session_id, True)
    public.invalidate_showcase()
    return {"token": token}


@router.delete("/{session_id}/feature", response_model=schemas.Ok)
def unfeature(session_id: str, user: AdminUser) -> dict[str, Any]:
    owned_session(session_id, user)
    feature_session(session_id, False)
    public.invalidate_showcase()
    return {"ok": True}


@router.get("/{session_id}/documents", response_model=list[schemas.DocumentOut])
def get_session_documents(session_id: str, user: CurrentUser) -> list[dict[str, Any]]:
    owned_session(session_id, user)
    ids = set(session_document_ids(session_id))
    return [d for d in uploads.list_for(user.id) if d["id"] in ids]


@router.put("/{session_id}/documents", response_model=list[schemas.DocumentOut])
def attach_documents(
    session_id: str, request: schemas.SessionDocuments, user: CurrentUser
) -> list[dict[str, Any]]:
    """Set which of your uploaded documents this conversation searches."""
    owned_session(session_id, user)
    mine = {d["id"]: d for d in uploads.list_for(user.id)}
    missing = [i for i in request.document_ids if i not in mine]
    if missing:
        raise ApiError(404, "not_found", f"Document not found: {', '.join(map(str, missing))}.")
    set_session_documents(session_id, request.document_ids)
    return [mine[i] for i in dict.fromkeys(request.document_ids)]


def _prepare(
    session_id: str, raw: str, user: Any, request: Request
) -> tuple[str, dict[str, Any] | None]:
    """Validate and apply limits. Returns the question and, when over budget, a replayed answer."""
    owned_session(session_id, user)
    question = raw.strip()
    if not question:
        raise ApiError(422, "validation_error", "Question cannot be empty.")
    try:
        limits.check_question(user, client_ip(request), question)
    except ApiError as e:
        if e.code != "budget_exceeded" or session_document_ids(session_id):
            raise
        earlier = replay.find(question)
        if earlier is None:
            raise
        return question, _store_replay(session_id, question, earlier)
    return question, None


def _store_replay(session_id: str, question: str, earlier: Any) -> dict[str, Any]:
    result = replay.as_response(earlier, question)
    add_turn(
        session_id=session_id,
        raw_question=question,
        resolved_question=result["resolved_question"],
        route=result["route"],
        companies=result["tickers"],
        final_answer=result["final_answer"],
        details={k: result[k] for k in ("answer_source", "citations", "computations",
                                         "verification", "confidence", "chunk_sources",
                                         "cache_hit", "replayed", "chart", "usage")},
    )  # fmt: skip
    logger.info("answer replayed over budget", extra={"source_turn": earlier.turn_id})
    return result


@router.post(
    "/{session_id}/query",
    response_model=schemas.QueryResponse,
    responses={429: {"model": schemas.ErrorResponse}, 503: {"model": schemas.ErrorResponse}},
)
def submit_query(
    session_id: str, body: schemas.QueryRequest, user: CurrentUser, request: Request
) -> dict[str, Any]:
    """Answer a question in the context of the conversation (blocking)."""
    question, replayed = _prepare(session_id, body.question, user, request)
    if replayed is not None:
        return replayed
    try:
        return run_session_query(session_id, question)
    except Exception as e:
        raise from_exception(e) from e
    finally:
        limits.release(user)


def _sse(event: str, data: Any) -> str:
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


_DONE = object()


def stream_answer(
    session_id: str, question: str, on_finish: Callable[[], None] | None = None
) -> Iterator[str]:
    """Run the pipeline in a worker thread and relay its events as Server-Sent Events."""
    events: queue.Queue[Any] = queue.Queue()

    def on_event(kind: str, data: dict[str, Any]) -> None:
        events.put((kind, data))

    def work() -> None:
        try:
            result = run_session_query(session_id, question, on_event=on_event)
            if result.get("chart"):
                events.put(("chart", result["chart"]))
            events.put(("answer", result))
        except Exception as e:
            err = from_exception(e)
            events.put(("error", {"code": err.code, "message": err.message}))
        finally:
            if on_finish is not None:
                on_finish()
            events.put(_DONE)

    threading.Thread(target=work, name="answer-stream", daemon=True).start()
    yield ": stream open\n\n"
    while True:
        try:
            item = events.get(timeout=15)
        except queue.Empty:
            yield ": keep-alive\n\n"  # keeps proxies from closing an idle connection
            continue
        if item is _DONE:
            yield _sse("done", {})
            return
        kind, data = item
        yield _sse(kind, data)


def stream_replay(result: dict[str, Any]) -> Iterator[str]:
    yield ": stream open\n\n"
    if result.get("chart"):
        yield _sse("chart", result["chart"])
    yield _sse("answer", result)
    yield _sse("done", {})


@router.post(
    "/{session_id}/query/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "Server-Sent Events"}},
)
def submit_query_stream(
    session_id: str,
    body: schemas.QueryRequest,
    user: CurrentUser,
    request: Request,
) -> StreamingResponse:
    """
    Answer with live progress as Server-Sent Events:

    - `stage` — `{stage, label, detail}` as the pipeline moves (planning, retrieving, answering, verifying…)
    - `chart` — a series chart when the answer spans years/companies
    - `answer` — the full `QueryResponse`
    - `error` — `{code, message}`; `done` — always last
    """
    question, replayed = _prepare(session_id, body.question, user, request)
    return StreamingResponse(
        stream_answer(session_id, question, lambda: limits.release(user))
        if replayed is None
        else stream_replay(replayed),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
