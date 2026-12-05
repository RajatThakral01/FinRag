"""
The single gateway for every LLM call in FinRAG.

- One Anthropic client, built only from ANTHROPIC_API_KEY.
- One model (settings.llm_model); effort is chosen per pipeline node.
- Every call is logged and recorded in the per-request UsageTracker, so the
  API can report LLM calls, tokens, cost and latency for each answer.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Literal, TypeVar, cast

import anthropic
from anthropic.types import Message
from pydantic import BaseModel

from app.core.config import settings

logger = logging.getLogger(__name__)

Effort = Literal["low", "medium", "high", "xhigh", "max"]
T = TypeVar("T", bound=BaseModel)

_PLACEHOLDER_KEYS = {"", "your_anthropic_api_key_here"}


class LLMConfigError(RuntimeError):
    """The Anthropic key is missing or still the placeholder."""


class LLMRefusalError(RuntimeError):
    """The model declined the request (stop_reason == 'refusal')."""


# ── Usage tracking ──────────────────────────────────────────────────────────


@dataclass
class CallRecord:
    node: str
    effort: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    latency_ms: int
    stop_reason: str | None

    @property
    def cost_usd(self) -> float:
        # Cache reads bill at 10%, cache writes at 125% of the input price.
        input_cost = (
            self.input_tokens + self.cache_read_tokens * 0.1 + self.cache_write_tokens * 1.25
        ) * settings.price_input_per_mtok
        return (input_cost + self.output_tokens * settings.price_output_per_mtok) / 1_000_000


@dataclass
class UsageTracker:
    calls: list[CallRecord] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "llm_calls": len(self.calls),
            "input_tokens": sum(
                c.input_tokens + c.cache_read_tokens + c.cache_write_tokens for c in self.calls
            ),
            "output_tokens": sum(c.output_tokens for c in self.calls),
            "cost_usd": round(sum(c.cost_usd for c in self.calls), 6),
            "llm_latency_ms": sum(c.latency_ms for c in self.calls),
            "by_node": [
                {
                    "node": c.node,
                    "effort": c.effort,
                    "latency_ms": c.latency_ms,
                    "input_tokens": c.input_tokens,
                    "output_tokens": c.output_tokens,
                }
                for c in self.calls
            ],
        }


_tracker: ContextVar[UsageTracker | None] = ContextVar("usage_tracker", default=None)


@contextmanager
def track_usage() -> Iterator[UsageTracker]:
    """Collect every LLM call made inside the block (e.g. one user query)."""
    tracker = UsageTracker()
    token = _tracker.set(tracker)
    try:
        yield tracker
    finally:
        _tracker.reset(token)


# ── Client ──────────────────────────────────────────────────────────────────

_client: anthropic.Anthropic | None = None


def get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        key = (settings.anthropic_api_key or "").strip()
        if key in _PLACEHOLDER_KEYS:
            raise LLMConfigError(
                "ANTHROPIC_API_KEY is not set. Put your key in the .env file at the "
                "project root (see .env.example)."
            )
        # Key passed explicitly so no other credential source is ever used.
        _client = anthropic.Anthropic(api_key=key, max_retries=settings.anthropic_max_retries)
    return _client


def set_client(client: Any) -> None:
    """Inject a client (tests use a fake). Pass None to reset."""
    global _client
    _client = client


def _record(node: str, effort: str, message: Message, started: float) -> None:
    usage = message.usage
    record = CallRecord(
        node=node,
        effort=effort,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_read_tokens=getattr(usage, "cache_read_input_tokens", None) or 0,
        cache_write_tokens=getattr(usage, "cache_creation_input_tokens", None) or 0,
        latency_ms=round((time.perf_counter() - started) * 1000),
        stop_reason=message.stop_reason,
    )
    tracker = _tracker.get()
    if tracker is not None:
        tracker.calls.append(record)
    logger.info(
        "llm call",
        extra={
            "node": node,
            "effort": effort,
            "latency_ms": record.latency_ms,
            "input_tokens": record.input_tokens,
            "output_tokens": record.output_tokens,
            "stop_reason": record.stop_reason,
        },
    )
    if message.stop_reason == "refusal":
        raise LLMRefusalError("The model declined to answer this request.")


def create_message(*, node: str, effort: str, **kwargs: Any) -> Message:
    """messages.create with the project's model, token ceiling, effort and tracking."""
    started = time.perf_counter()
    max_tokens = kwargs.pop("max_tokens", settings.llm_max_tokens)
    message = get_client().messages.create(
        model=settings.llm_model,
        max_tokens=max_tokens,
        output_config={"effort": cast(Effort, effort)},
        **kwargs,
    )
    _record(node, effort, message, started)
    return message


def parse(*, node: str, effort: str, system: str, user: str, output_format: type[T]) -> T:
    """Structured output: the reply is validated against `output_format`."""
    started = time.perf_counter()
    message = get_client().messages.parse(
        model=settings.llm_model,
        max_tokens=settings.llm_max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_format=output_format,
        output_config={"effort": cast(Effort, effort)},
    )
    _record(node, effort, message, started)
    parsed = message.parsed_output
    if parsed is None:
        raise ValueError(f"{node}: model returned no parseable output")
    return cast(T, parsed)


def text_of(message: Message) -> str:
    """Visible text only (thinking blocks are skipped)."""
    return "".join(b.text for b in message.content if b.type == "text").strip()
