"""
Operational alerts to a chat webhook (Slack, Discord, or anything that accepts `text`/`content`).

- spend crosses 80 % / 100 % of the daily budget (once per UTC day each)
- an ingestion job fails permanently
- unhandled API errors (one per error type per cooldown window)

Sending happens on a background thread; a failing webhook is logged, never raised. De-duplication
is per process (with several API instances an alert may arrive once per instance).
"""

from __future__ import annotations

import logging
import threading
import time
from datetime import UTC, datetime
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_last_sent: dict[str, float] = {}
_daily_sent: set[str] = set()
BUDGET_THRESHOLDS = (0.8, 1.0)


def _post(text: str) -> None:
    url = settings.alert_webhook_url
    if not url:
        return
    try:
        httpx.post(url, json={"text": text, "content": text}, timeout=5).raise_for_status()
    except Exception as e:  # never let alerting break the request
        logger.warning("alert webhook failed: %s", type(e).__name__)


def send(text: str, *, key: str | None = None, cooldown: float | None = None) -> bool:
    """Queue an alert; returns False if it was suppressed as a duplicate or not configured."""
    if not settings.alert_webhook_url:
        return False
    if key is not None:
        window = settings.alert_cooldown_seconds if cooldown is None else cooldown
        now = time.monotonic()
        with _lock:
            last = _last_sent.get(key)
            if last is not None and now - last < window:
                return False
            _last_sent[key] = now
    prefix = f"[FinRAG {settings.environment}] "
    threading.Thread(target=_post, args=(prefix + text,), name="alert", daemon=True).start()
    return True


def once_per_day(key: str, text: str) -> bool:
    day_key = f"{datetime.now(UTC).date().isoformat()}:{key}"
    with _lock:
        if day_key in _daily_sent:
            return False
        _daily_sent.add(day_key)
    return send(text)


def budget(spent: float, cap: float) -> None:
    """Call with today's spend; alerts on each threshold the first time it's crossed today."""
    if cap <= 0:
        return
    for threshold in BUDGET_THRESHOLDS:
        if spent >= cap * threshold:
            pct = int(threshold * 100)
            note = (
                "New questions are now refused (verified earlier answers are replayed)."
                if threshold >= 1
                else "Questions will be refused at 100 %."
            )
            once_per_day(f"budget-{pct}", f"Spend reached {pct} % of the daily budget: "
                                          f"${spent:.2f} of ${cap:.2f}. {note}")  # fmt: skip


def job_failed(job: dict[str, Any], error: str) -> None:
    send(
        f"Job #{job.get('id')} ({job.get('kind')}) failed permanently: {error[:300]}",
        key=f"job-{job.get('id')}",
    )


def unhandled_error(exc: BaseException, path: str, request_id: str) -> None:
    send(
        f"Unhandled {type(exc).__name__} on {path} (request {request_id}): {str(exc)[:200]}",
        key=f"error-{type(exc).__name__}-{path}",
    )


def reset() -> None:
    with _lock:
        _last_sent.clear()
        _daily_sent.clear()


def init_sentry() -> bool:
    """Enable Sentry when SENTRY_DSN is set and sentry-sdk is installed."""
    if not settings.sentry_dsn:
        return False
    try:
        import sentry_sdk
    except ImportError:
        logger.warning("SENTRY_DSN is set but sentry-sdk is not installed (uv sync --extra sentry)")
        return False
    sentry_sdk.init(
        dsn=settings.sentry_dsn,
        environment=settings.environment,
        traces_sample_rate=0.0,
    )
    return True
