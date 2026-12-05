from typing import Any

from fastapi import APIRouter, Query

from app.api import schemas
from app.api.deps import MaybeUser
from app.api.errors import ApiError
from app.auth import AuthUser
from app.retrieval.store import chunk_context
from app.retrieval.store import get_chunk as fetch_chunk

router = APIRouter(prefix="/chunks", tags=["sources"])

_HIDDEN = ("id", "text", "workspace_id", "position")


def _out(row: dict[str, Any]) -> dict[str, Any]:
    meta = {
        k: (v.isoformat() if hasattr(v, "isoformat") else v)
        for k, v in row.items()
        if k not in _HIDDEN
    }
    return {"chunk_id": row["id"], "text": row["text"], "metadata": meta}


def _visible(row: dict[str, Any] | None, user: AuthUser | None) -> bool:
    owner = row.get("workspace_id") if row else None
    return row is not None and (owner is None or (user is not None and user.id == owner))


@router.get("/{chunk_id}", response_model=schemas.ChunkOut)
def get_chunk(chunk_id: str, user: MaybeUser) -> dict[str, Any]:
    """Full text + filing metadata of one source passage (the evidence panel)."""
    row = fetch_chunk(chunk_id)
    if row is None or not _visible(row, user):
        raise ApiError(404, "not_found", f"Source '{chunk_id}' not found.")
    return _out({**row, "id": chunk_id})


@router.get("/{chunk_id}/context", response_model=schemas.ChunkContext)
def get_chunk_context(
    chunk_id: str,
    user: MaybeUser,
    before: int = Query(2, ge=0, le=10),
    after: int = Query(2, ge=0, le=10),
) -> dict[str, Any]:
    """A passage with its neighbours in the same filing, for reading around a citation."""
    row = fetch_chunk(chunk_id)
    if row is None or not _visible(row, user):
        raise ApiError(404, "not_found", f"Source '{chunk_id}' not found.")
    ctx = chunk_context(chunk_id, before, after)
    assert ctx is not None
    return {
        "chunk": _out({**ctx["chunk"], "id": chunk_id}),
        "before": [_out(r) for r in ctx["before"]],
        "after": [_out(r) for r in ctx["after"]],
    }
