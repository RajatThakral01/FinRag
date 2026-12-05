"""Accounts, the current identity, API keys and usage."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request, Response

from app import auth, limits
from app.api import schemas
from app.api.deps import CurrentUser, client_ip
from app.api.errors import ApiError

router = APIRouter(tags=["account"])


@router.get("/me", response_model=schemas.UserOut)
def me(user: CurrentUser) -> dict[str, Any]:
    """Who you are (creates a visitor identity on first call)."""
    return user.to_dict()


@router.delete("/me", response_model=schemas.Deleted)
def delete_me(user: CurrentUser, response: Response) -> dict[str, Any]:
    """Permanently delete your identity and everything it owns, and sign this browser out."""
    return auth.delete_identity(user, response)


@router.post("/auth/register", response_model=schemas.UserOut, status_code=201)
def register(
    body: schemas.Credentials, user: CurrentUser, request: Request, response: Response
) -> dict[str, Any]:
    """Turn your visitor identity into an account; your conversations and documents stay."""
    limits.check_login(client_ip(request))
    return auth.register(user, body.email, body.password, response).to_dict()


@router.post("/auth/login", response_model=schemas.UserOut)
def login(body: schemas.Credentials, request: Request, response: Response) -> dict[str, Any]:
    limits.check_login(client_ip(request))
    return auth.login(auth.optional_user(request), body.email, body.password, response).to_dict()


@router.post("/auth/logout", response_model=schemas.Ok)
def logout(request: Request, response: Response) -> dict[str, Any]:
    """Sign out. For an account this signs out every browser (all earlier cookies stop working)."""
    auth.logout(response, auth.optional_user(request))
    return {"ok": True}


@router.get("/usage", response_model=schemas.UsageOut)
def usage(user: CurrentUser) -> dict[str, Any]:
    """Questions asked today, your daily quota, and what remains."""
    return limits.usage(user)


@router.get("/api-keys", response_model=list[schemas.ApiKeyOut])
def list_keys(user: CurrentUser) -> list[dict[str, Any]]:
    return auth.list_api_keys(user)


@router.post("/api-keys", response_model=schemas.ApiKeyCreated, status_code=201)
def create_key(body: schemas.ApiKeyCreate, user: CurrentUser) -> dict[str, Any]:
    """Create a key for scripts. The full key is returned once."""
    return auth.create_api_key(user, body.name.strip())


@router.delete("/api-keys/{key_id}", response_model=schemas.Ok)
def delete_key(key_id: int, user: CurrentUser) -> dict[str, Any]:
    if user.kind != "account":
        raise ApiError(404, "not_found", "API key not found.")
    auth.delete_api_key(user, key_id)
    return {"ok": True}
