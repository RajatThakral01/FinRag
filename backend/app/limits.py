"""
Abuse and cost protection for the question endpoints.

- per-user daily quota (anonymous / account; admins unlimited), counted from stored turns
- per-IP burst limit (sliding one-minute window, in-process — use a shared store when
  running several API instances)
- global daily spend cap, summed from the usage recorded with every answer
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Float, cast, func, select

from app import alerts
from app.api.errors import ApiError
from app.auth import AuthUser
from app.core.config import settings
from app.db.engine import session_scope
from app.db.models import ChatSession, Turn


def _day_start() -> datetime:
    now = datetime.now(UTC)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def questions_today(user_id: str) -> int:
    with session_scope() as s:
        return (
            s.scalar(
                select(func.count())
                .select_from(Turn)
                .join(ChatSession, ChatSession.session_id == Turn.session_id)
                .where(ChatSession.user_id == user_id, Turn.created_at >= _day_start())
            )
            or 0
        )


def _cost_expr() -> Any:
    return cast(Turn.details["usage"]["cost_usd"].astext, Float)


def cost_today(user_id: str | None = None) -> float:
    with session_scope() as s:
        q = select(func.coalesce(func.sum(_cost_expr()), 0.0)).where(
            Turn.created_at >= _day_start()
        )
        if user_id:
            q = q.join(ChatSession, ChatSession.session_id == Turn.session_id).where(
                ChatSession.user_id == user_id
            )
        return float(s.scalar(q) or 0.0)


def quota_for(user: AuthUser) -> int | None:
    if user.is_admin:
        return None
    return settings.quota_user if user.kind == "account" else settings.quota_anonymous


class _IpWindow:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, ip: str, limit: int, window: float = 60.0) -> float | None:
        """Record a hit; return seconds to wait if over the limit."""
        now = time.monotonic()
        with self.lock:
            q = self.hits[ip]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                return window - (now - q[0])
            q.append(now)
            if len(self.hits) > 50_000:  # bound memory under a flood of IPs
                for k in [k for k, v in self.hits.items() if not v][:10_000]:
                    del self.hits[k]
            return None

    def reset(self) -> None:
        with self.lock:
            self.hits.clear()


ip_window = _IpWindow()
ip_day_window = _IpWindow()  # anonymous questions per IP per day (QA F-02/F-05)
login_window = _IpWindow()  # sign-in / register attempts per IP (QA F-03)


class _InFlight:
    """Questions accepted but not yet stored, so concurrent requests can't overrun a quota
    (QA F-04). Per process; an entry expires after `ttl` in case a release never comes."""

    def __init__(self, ttl: float = 300.0) -> None:
        self.lock = threading.Lock()
        self.ttl = ttl
        self.started: dict[str, deque[float]] = defaultdict(deque)

    def _prune(self, user_id: str, now: float) -> deque[float]:
        q = self.started[user_id]
        while q and now - q[0] > self.ttl:
            q.popleft()
        return q

    def has_room(self, user_id: str, stored: int, quota: int) -> bool:
        with self.lock:
            return stored + len(self._prune(user_id, time.monotonic())) < quota

    def reserve(self, user_id: str, stored: int, quota: int) -> bool:
        """Reserve a slot if stored + in-flight questions stay under the quota."""
        now = time.monotonic()
        with self.lock:
            q = self._prune(user_id, now)
            if stored + len(q) >= quota:
                return False
            q.append(now)
            return True

    def release(self, user_id: str) -> None:
        with self.lock:
            q = self.started.get(user_id)
            if q:
                q.popleft()
            if q is not None and not q:
                del self.started[user_id]

    def reset(self) -> None:
        with self.lock:
            self.started.clear()


in_flight = _InFlight()


def release(user: AuthUser) -> None:
    """Call when a question accepted by check_question has finished (stored or failed)."""
    in_flight.release(user.id)


def reset_windows() -> None:
    for w in (ip_window, ip_day_window, login_window, in_flight):
        w.reset()


def check_login(ip: str) -> None:
    """Raise ApiError when an IP makes too many sign-in or register attempts."""
    wait = login_window.check(ip, settings.ip_logins_per_minute)
    if wait is not None:
        raise ApiError(429, "rate_limited", f"Too many attempts — try again in {int(wait) + 1}s.",
                       headers={"Retry-After": str(int(wait) + 1)})  # fmt: skip


def check_question(user: AuthUser, ip: str, question: str) -> None:
    """Raise ApiError if this question may not be asked now."""
    if len(question) > settings.max_question_chars:
        raise ApiError(
            422,
            "validation_error",
            f"Questions are limited to {settings.max_question_chars} characters.",
        )
    if not user.is_admin:
        wait = ip_window.check(ip, settings.ip_questions_per_minute)
        if wait is not None:
            raise ApiError(429, "rate_limited", f"Too many questions — try again in {int(wait) + 1}s.",
                           headers={"Retry-After": str(int(wait) + 1)})  # fmt: skip
    if user.kind == "anonymous":
        # a cleared cookie gives a fresh visitor quota; this caps one IP's visitors together
        wait = ip_day_window.check(ip, settings.ip_anonymous_questions_per_day, 86_400.0)
        if wait is not None:
            raise ApiError(429, "quota_exceeded",
                           "Today's limit for visitors on this network is used up. "
                           "Create a free account to keep asking.",
                           headers={"Retry-After": str(int(wait) + 1)})  # fmt: skip
    quota = quota_for(user)
    if quota is not None and not in_flight.has_room(user.id, questions_today(user.id), quota):
        raise _quota_error(user, quota)
    if settings.daily_budget_usd > 0:
        spent = cost_today()
        alerts.budget(spent, settings.daily_budget_usd)
        if spent >= settings.daily_budget_usd:
            raise ApiError(
                503,
                "budget_exceeded",
                "The service has reached today's usage budget. New questions resume tomorrow; "
                "questions answered before can still be shown.",
            )
    if quota is not None and not in_flight.reserve(user.id, questions_today(user.id), quota):
        raise _quota_error(user, quota)


def _quota_error(user: AuthUser, quota: int) -> ApiError:
    hint = " Create a free account for a higher limit." if user.kind == "anonymous" else ""
    reset = int((_day_start() + timedelta(days=1) - datetime.now(UTC)).total_seconds())
    plural = "" if quota == 1 else "s"
    return ApiError(429, "quota_exceeded", f"You've used today's {quota} question{plural}.{hint}",
                    headers={"Retry-After": str(reset)})  # fmt: skip


def usage(user: AuthUser) -> dict[str, Any]:
    quota = quota_for(user)
    used = questions_today(user.id)
    return {
        "questions_today": used,
        "quota": quota,
        "remaining": None if quota is None else max(0, quota - used),
        "cost_today_usd": round(cost_today(user.id), 4),
        "resets_at": (_day_start() + timedelta(days=1)).isoformat(),
    }
