"""Unauthenticated read-only endpoints: shared threads, the landing showcase, corpus stats."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter

from app.api import schemas
from app.api.errors import ApiError
from app.retrieval.store import corpus_stats
from app.sessions.store import get_shared, showcase

router = APIRouter(tags=["public"])

_stats_cache: tuple[float, dict[str, int]] | None = None
_showcase_cache: tuple[float, list[dict[str, Any]]] | None = None


@router.get("/shared/{token}", response_model=schemas.SharedThread)
def shared_thread(token: str) -> dict[str, Any]:
    thread = get_shared(token)
    if thread is None:
        raise ApiError(404, "not_found", "This link doesn't exist or was revoked.")
    return thread


@router.get("/stats", response_model=schemas.Stats)
def stats() -> dict[str, int]:
    """What's indexed (for the landing page). Cached for a minute."""
    global _stats_cache
    now = time.monotonic()
    if _stats_cache is None or now - _stats_cache[0] > 60:
        _stats_cache = (now, corpus_stats())
    return _stats_cache[1]


@router.get("/showcase", response_model=list[schemas.ShowcaseItem])
def get_showcase() -> list[dict[str, Any]]:
    """Real answers an admin featured for the landing page (verified, public sources only)."""
    global _showcase_cache
    now = time.monotonic()
    if _showcase_cache is None or now - _showcase_cache[0] > 60:
        _showcase_cache = (now, showcase())
    return _showcase_cache[1]


def invalidate_showcase() -> None:
    global _showcase_cache
    _showcase_cache = None
