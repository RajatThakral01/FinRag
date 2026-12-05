"""
SEC EDGAR HTTP client.

SEC fair-access rules: identify yourself in the User-Agent (name + contact email) and
stay under 10 requests/second. Raw responses are cached on disk so re-ingesting is
free and polite.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class EdgarConfigError(RuntimeError):
    """SEC_USER_AGENT is missing."""


class EdgarError(RuntimeError):
    """EDGAR returned an error or is unreachable."""


class _RateLimiter:
    def __init__(self, per_second: float) -> None:
        self.interval = 1.0 / per_second
        self.lock = threading.Lock()
        self.next_at = 0.0

    def wait(self) -> None:
        with self.lock:
            now = time.monotonic()
            delay = self.next_at - now
            self.next_at = max(now, self.next_at) + self.interval
        if delay > 0:
            time.sleep(delay)


def user_agent_problem(ua: str | None = None) -> str | None:
    """Why the configured SEC User-Agent can't be used, or None if it's fine."""
    ua = ua if ua is not None else settings.sec_user_agent
    if not ua or "@" not in ua or "yourcompany.com" in ua:
        return (
            "SEC_USER_AGENT is not set. SEC requires your name and a contact email, e.g. "
            'SEC_USER_AGENT="Acme Research ops@acme.com" in the .env file.'
        )
    return None


class EdgarClient:
    def __init__(self, user_agent: str | None = None, cache_dir: Path | None = None) -> None:
        ua = user_agent or settings.sec_user_agent or ""
        problem = user_agent_problem(ua)
        if problem:
            raise EdgarConfigError(problem)
        self.http = httpx.Client(
            headers={"User-Agent": ua, "Accept-Encoding": "gzip, deflate"},
            timeout=httpx.Timeout(60.0, connect=15.0),
            follow_redirects=True,
        )
        self.cache_dir = cache_dir or settings.edgar_cache_path
        self.limiter = _RateLimiter(settings.sec_max_requests_per_second)

    def _cache_path(self, url: str) -> Path:
        name = url.split("://", 1)[1].replace("/", "_")
        if len(name) > 150:
            name = name[:100] + "_" + hashlib.sha1(url.encode()).hexdigest()[:16]
        return self.cache_dir / name

    def get_bytes(self, url: str, *, max_age_hours: float | None = None) -> bytes:
        """GET with disk cache. `max_age_hours=None` caches forever (immutable filings)."""
        path = self._cache_path(url)
        if path.exists() and (
            max_age_hours is None or time.time() - path.stat().st_mtime < max_age_hours * 3600
        ):
            return path.read_bytes()

        last: Exception | None = None
        for attempt in range(4):
            self.limiter.wait()
            try:
                r = self.http.get(url)
                if r.status_code == 404:
                    raise EdgarError(f"Not found on EDGAR: {url}")
                if r.status_code in (429, 500, 502, 503, 504):
                    raise httpx.HTTPStatusError("retryable", request=r.request, response=r)
                r.raise_for_status()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(r.content)
                return r.content
            except EdgarError:
                raise
            except (httpx.HTTPError, OSError) as e:
                last = e
                backoff = 2**attempt
                logger.warning(
                    "EDGAR GET failed (%s), retry in %ss: %s", type(e).__name__, backoff, url
                )
                time.sleep(backoff)
        raise EdgarError(f"EDGAR request failed after retries: {url} ({last})")

    def get_json(self, url: str, *, max_age_hours: float | None = 24) -> Any:
        return json.loads(self.get_bytes(url, max_age_hours=max_age_hours))


_client: EdgarClient | None = None
_client_lock = threading.Lock()


def get_client() -> EdgarClient:
    global _client
    with _client_lock:
        if _client is None:
            _client = EdgarClient()
        return _client


def set_client(client: EdgarClient | None) -> None:
    """Swap the client (tests)."""
    global _client
    _client = client
