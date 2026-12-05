"""Shared route dependencies."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import Depends, Request

from app.api.errors import ApiError
from app.auth import AuthUser, current_user, optional_user
from app.sessions.store import get_session

CurrentUser = Annotated[AuthUser, Depends(current_user)]
MaybeUser = Annotated[AuthUser | None, Depends(optional_user)]


def admin_user(user: Annotated[AuthUser, Depends(current_user)]) -> AuthUser:
    if not user.is_admin:
        raise ApiError(403, "forbidden", "Admins only.")
    return user


AdminUser = Annotated[AuthUser, Depends(admin_user)]


def client_ip(request: Request) -> str:
    # Run uvicorn with --proxy-headers behind a trusted proxy so this is the real client.
    return request.client.host if request.client else "unknown"


def owned_session(session_id: str, user: AuthUser) -> dict[str, Any]:
    """The session if `user` owns it; 404 otherwise (never reveal others' sessions)."""
    session = get_session(session_id)
    if not session or (
        session.get("user_id") != user.id and not (user.is_admin and session.get("user_id") is None)
    ):
        raise ApiError(404, "not_found", "Conversation not found.")
    return session
