"""
Identity without a third-party auth provider.

- Every browser gets a visitor identity on first use: a `users` row (kind=anonymous) and a
  signed, httpOnly cookie. Their sessions and documents belong to that row.
- Registering upgrades the visitor row in place (nothing is lost); logging in moves the
  visitor's sessions and documents to the account.
- Scripts authenticate with `Authorization: Bearer frk_…` API keys.
- Roles: the first account (or one listed in ADMIN_EMAILS) is an admin.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any

from fastapi import Request, Response
from sqlalchemy import delete, func, select, update

from app.api.errors import ApiError
from app.core.config import settings
from app.db.engine import session_scope
from app.db.models import ApiKey, ChatSession, Document, User

COOKIE = "finrag_sid"
COOKIE_MAX_AGE = 365 * 24 * 3600
KEY_PREFIX = "frk_"


@dataclass(frozen=True)
class AuthUser:
    id: str
    kind: str  # anonymous | account
    role: str  # user | admin
    email: str | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def can_ingest(self) -> bool:
        return self.is_admin or settings.public_ingest

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "kind": self.kind,
            "role": self.role,
            "email": self.email,
            "can_ingest": self.can_ingest,
        }


# ── secrets & signing ───────────────────────────────────────────────────────


@lru_cache(maxsize=1)
def _secret() -> bytes:
    if settings.secret_key:
        return settings.secret_key.encode()
    if settings.is_production:
        raise RuntimeError("SECRET_KEY must be set in production.")
    path = settings.data_dir / ".secret_key"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text().strip().encode()


def _sig(message: str) -> str:
    return hmac.new(_secret(), message.encode(), hashlib.sha256).hexdigest()[:32]


def sign(user_id: str, version: int = 0) -> str:
    """Cookie token: user id, session version and their signature. Bumping the user's
    session_version (sign-out) invalidates every token issued before (QA F-08)."""
    if version == 0:
        return f"{user_id}.{_sig(user_id)}"  # same form as before versions existed
    return f"{user_id}.{version}.{_sig(f'{user_id}:{version}')}"


def unsign(token: str | None) -> tuple[str, int] | None:
    """(user id, session version) of a validly signed token."""
    if not token or "." not in token:
        return None
    parts = token.split(".")
    if len(parts) == 2:
        user_id, version = parts[0], 0
    elif len(parts) == 3 and parts[1].isdigit():
        user_id, version = parts[0], int(parts[1])
    else:
        return None
    return (user_id, version) if hmac.compare_digest(sign(user_id, version), token) else None


def _cookie_user(s: Any, token: str | None) -> User | None:
    signed = unsign(token)
    if not signed:
        return None
    user = s.get(User, signed[0])
    return user if user is not None and user.session_version == signed[1] else None


# ── passwords & keys ────────────────────────────────────────────────────────


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    try:
        _, salt, digest = (stored or "").split("$")
    except ValueError:
        return False
    test = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(test.hex(), digest)


def _key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


# ── resolving the caller ────────────────────────────────────────────────────


def _auth_user(u: User) -> AuthUser:
    return AuthUser(u.id, u.kind, u.role, u.email)


def set_cookie(response: Response, user_id: str, version: int = 0) -> None:
    response.set_cookie(
        COOKIE,
        sign(user_id, version),
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
        path="/",
    )


def _from_api_key(header: str | None) -> AuthUser | None:
    if not header or not header.lower().startswith("bearer "):
        return None
    key = header.split(None, 1)[1].strip()
    if not key.startswith(KEY_PREFIX):
        raise ApiError(401, "unauthorized", "Invalid API key.")
    with session_scope() as s:
        row = s.scalar(select(ApiKey).where(ApiKey.key_hash == _key_hash(key)))
        if row is None:
            raise ApiError(401, "unauthorized", "Invalid API key.")
        row.last_used = datetime.now(UTC)
        user = s.get(User, row.user_id)
        if user is None:
            raise ApiError(401, "unauthorized", "Invalid API key.")
        return _auth_user(user)


def current_user(request: Request, response: Response) -> AuthUser:
    """FastAPI dependency: the API-key owner, the cookie's user, or a new visitor."""
    by_key = _from_api_key(request.headers.get("Authorization"))
    if by_key:
        return by_key
    with session_scope() as s:
        user = _cookie_user(s, request.cookies.get(COOKIE))
        if user is not None:
            return _auth_user(user)
    with session_scope() as s:
        user = User(id=str(uuid.uuid4()), kind="anonymous", role="user")
        s.add(user)
        s.flush()
        created = _auth_user(user)
    set_cookie(response, created.id)
    request.state.new_visitor = created.id  # re-applied by middleware if the route errors
    return created


def optional_user(request: Request) -> AuthUser | None:
    """The caller if already identified; never creates a visitor (public endpoints)."""
    try:
        by_key = _from_api_key(request.headers.get("Authorization"))
    except ApiError:
        return None
    if by_key:
        return by_key
    with session_scope() as s:
        user = _cookie_user(s, request.cookies.get(COOKIE))
        return _auth_user(user) if user else None


def require_admin(user: AuthUser) -> None:
    if not user.is_admin:
        raise ApiError(403, "forbidden", "Only admins can do this.")


def require_ingest(user: AuthUser) -> None:
    if not user.can_ingest:
        raise ApiError(403, "forbidden", "Only admins can add or remove companies on this server.")


# ── accounts ────────────────────────────────────────────────────────────────


def _role_for(email: str) -> str:
    with session_scope() as s:
        accounts = s.scalar(select(func.count()).where(User.kind == "account")) or 0
    admins = {e.lower() for e in settings.admin_emails}
    if admins:  # an explicit list is authoritative (QA F-01)
        return "admin" if email in admins else "user"
    return "admin" if accounts == 0 else "user"


def register(visitor: AuthUser, email: str, password: str, response: Response) -> AuthUser:
    email = email.strip().lower()
    if visitor.kind == "account":
        raise ApiError(
            409, "conflict", "You're already signed in. Sign out to create another account."
        )
    role = _role_for(email)
    with session_scope() as s:
        if s.scalar(select(User.id).where(User.email == email)):
            raise ApiError(
                409, "conflict", "An account with this email already exists. Sign in instead."
            )
        user = s.get(User, visitor.id)
        if user is None:
            raise ApiError(401, "unauthorized", "Session expired. Reload and try again.")
        user.kind, user.email, user.role = "account", email, role
        user.password_hash = hash_password(password)
        user.last_seen = datetime.now(UTC)
        result, version = _auth_user(user), user.session_version
    set_cookie(response, result.id, version)
    return result


def login(visitor: AuthUser | None, email: str, password: str, response: Response) -> AuthUser:
    email = email.strip().lower()
    with session_scope() as s:
        user = s.scalar(select(User).where(User.email == email, User.kind == "account"))
        if user is None or not verify_password(password, user.password_hash):
            raise ApiError(401, "unauthorized", "Wrong email or password.")
        user.last_seen = datetime.now(UTC)
        if visitor and visitor.kind == "anonymous" and visitor.id != user.id:
            # bring the visitor's work along
            s.execute(
                update(ChatSession).where(ChatSession.user_id == visitor.id).values(user_id=user.id)
            )
            s.execute(
                update(Document)
                .where(Document.workspace_id == visitor.id)
                .values(workspace_id=user.id)
            )
        result, version = _auth_user(user), user.session_version
    set_cookie(response, result.id, version)
    return result


def logout(response: Response, user: AuthUser | None = None) -> None:
    """Sign this browser out. For an account, also revoke every cookie issued to it, so a copied
    or stolen cookie stops working (sign out everywhere; QA F-08)."""
    if user is not None and user.kind == "account":
        with session_scope() as s:
            s.execute(
                update(User)
                .where(User.id == user.id)
                .values(session_version=User.session_version + 1)
            )
    response.delete_cookie(COOKIE, path="/")


def purge_idle_visitors(days: int = 30) -> int:
    """Delete visitor identities that never asked, uploaded or saved anything and are older
    than `days` (QA F-05: every cookie-less request creates one)."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    with session_scope() as s:
        has_thread = select(ChatSession.session_id).where(ChatSession.user_id == User.id).exists()
        has_doc = select(Document.id).where(Document.workspace_id == User.id).exists()
        result = s.execute(
            delete(User).where(
                User.kind == "anonymous", User.created_at < cutoff, ~has_thread, ~has_doc
            )
        )
        return int(result.rowcount or 0)  # type: ignore[attr-defined]


def forget_new_visitor(user_id: str) -> None:
    """A visitor created by a request that then failed (404, 422 …) owns nothing: drop it."""
    with session_scope() as s:
        s.execute(delete(User).where(User.id == user_id, User.kind == "anonymous"))


def delete_identity(user: AuthUser, response: Response) -> dict[str, int]:
    """Erase a visitor or account and everything it owns; sign the browser out.

    Threads, turns, attachments and API keys go with the user row (foreign-key cascades);
    uploaded documents, their passages and stored files are removed here.
    """
    from app.db.models import Job
    from app.ingestion.uploads import upload_dir

    with session_scope() as s:
        doc_ids = list(s.scalars(select(Document.id).where(Document.workspace_id == user.id)))
        threads = s.scalar(select(func.count()).where(ChatSession.user_id == user.id)) or 0
        if doc_ids:
            s.execute(delete(Document).where(Document.id.in_(doc_ids)))
        s.execute(delete(Job).where(Job.payload["owner_id"].astext == user.id))
        s.execute(delete(User).where(User.id == user.id))
    for doc_id in doc_ids:  # files saved before uploads moved into the database
        for f in upload_dir().glob(f"{doc_id}.*"):
            f.unlink(missing_ok=True)
    logout(response)
    return {"threads": threads, "documents": len(doc_ids)}


def create_api_key(user: AuthUser, name: str) -> dict[str, object]:
    if user.kind != "account":
        raise ApiError(403, "forbidden", "Create an account to use API keys.")
    key = KEY_PREFIX + secrets.token_urlsafe(32)
    with session_scope() as s:
        row = ApiKey(user_id=user.id, name=name, prefix=key[:12], key_hash=_key_hash(key))
        s.add(row)
        s.flush()
        return {"id": row.id, "name": name, "prefix": row.prefix, "key": key}


def list_api_keys(user: AuthUser) -> list[dict[str, object]]:
    with session_scope() as s:
        rows = s.scalars(
            select(ApiKey).where(ApiKey.user_id == user.id).order_by(ApiKey.created_at)
        ).all()
        return [
            {
                "id": r.id,
                "name": r.name,
                "prefix": r.prefix,
                "created_at": r.created_at.isoformat(),
                "last_used": r.last_used.isoformat() if r.last_used else None,
            }
            for r in rows
        ]


def delete_api_key(user: AuthUser, key_id: int) -> None:
    with session_scope() as s:
        row = s.get(ApiKey, key_id)
        if row is None or row.user_id != user.id:
            raise ApiError(404, "not_found", "API key not found.")
        s.delete(row)
