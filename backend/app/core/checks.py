"""
Startup configuration checks.

In production a misconfiguration should stop the process with a clear message instead of
surfacing later as a confusing failure (forgeable cookies, blocked SEC requests, CORS errors).
Problems are split into errors (refuse to start) and warnings (start, but log loudly).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

from app.core.config import Settings

logger = logging.getLogger(__name__)

_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_LOCAL = re.compile(r"^https?://(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?/?$")
_WEAK_SECRETS = {"changeme", "secret", "test-secret", "dev", "development", "please-change-me"}


class ConfigError(RuntimeError):
    """The configuration is unsafe for this environment."""


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def inspect(s: Settings) -> Report:
    r = Report()
    if s.environment not in {"development", "production", "test"}:
        r.errors.append(
            f"ENVIRONMENT must be development, production or test (got {s.environment!r})"
        )

    if s.is_production:
        key = s.secret_key or ""
        if not key:
            r.errors.append(
                "SECRET_KEY is required in production (signs visitor cookies); "
                'generate one with: python -c "import secrets; print(secrets.token_hex(32))"'
            )
        elif len(key) < 32 or key.lower() in _WEAK_SECRETS or len(set(key)) < 12:
            # len(set) catches long but guessable keys such as "a" * 40 (QA F-07)
            r.errors.append("SECRET_KEY is too weak: use at least 32 random characters")
        if not s.admin_emails:
            r.warnings.append(
                "ADMIN_EMAILS is empty: whoever registers the first account becomes admin"
            )
        local = [o for o in s.cors_origins if _LOCAL.match(o)]
        if local:
            r.warnings.append(
                f"CORS_ORIGINS still allows {', '.join(local)}; the bundled web app is served "
                "from the API's own origin, so CORS is only needed for other front ends"
            )
        if "*" in s.cors_origins:
            r.errors.append("CORS_ORIGINS must not be '*' (cookies are sent with credentials)")
        if s.daily_budget_usd <= 0:
            r.warnings.append("DAILY_BUDGET_USD is 0: there is no cap on model spend")
        if s.public_ingest:
            r.warnings.append("ALLOW_PUBLIC_INGEST is on: any visitor can add companies")
        if not s.alert_webhook_url and not s.sentry_dsn:
            r.warnings.append(
                "No ALERT_WEBHOOK_URL or SENTRY_DSN: errors and overspend go unnoticed"
            )

    if not s.anthropic_api_key:
        r.warnings.append(
            "ANTHROPIC_API_KEY is not set: questions will fail with llm_not_configured"
        )
    if not s.sec_user_agent:
        r.warnings.append("SEC_USER_AGENT is not set: companies can't be added from EDGAR")
    elif not _EMAIL.search(s.sec_user_agent):
        r.warnings.append("SEC_USER_AGENT should contain a contact email (SEC policy)")
    return r


def enforce(s: Settings) -> Report:
    """Log warnings; raise ConfigError when there are errors."""
    r = inspect(s)
    for w in r.warnings:
        logger.warning("config: %s", w)
    if r.errors:
        raise ConfigError("Refusing to start:\n  - " + "\n  - ".join(r.errors))
    return r
