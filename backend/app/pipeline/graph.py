"""
LangGraph wiring and the entry points used by the API and the eval harness.

    plan ─┬─ direct ───────► direct_answer ─► END
          ├─ out_of_scope ─► refuse ────────► END
          └─ retrieve/calculate ─► retrieve ─┬─ (no chunks) ──────────► finalize ─► END
                                             └─► answer ─► verify ─┬─ repair ─► answer
                                                                   └─► finalize ─► END
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Any, cast

from langgraph.graph import END, START, StateGraph

from app.core.config import settings
from app.core.llm import track_usage
from app.pipeline.nodes import (
    answer_node,
    direct_answer_node,
    finalize_node,
    plan_node,
    refuse_node,
    retrieve_node,
    verify_node,
)
from app.pipeline.state import GraphState, create_initial_state
from app.sessions.resolver import _format_history, resolve_context
from app.sessions.store import add_turn, get_history, session_document_ids

logger = logging.getLogger(__name__)


def route_after_plan(state: GraphState) -> str:
    route = state["route"]
    if route == "direct":
        return "direct_answer"
    if route == "out_of_scope":
        return "refuse"
    return "retrieve"


def route_after_retrieve(state: GraphState) -> str:
    return "answer" if state.get("chunks") else "finalize"


def route_after_verify(state: GraphState) -> str:
    return "answer" if state.get("repair_feedback") else "finalize"


def build_graph() -> Any:
    g = StateGraph(GraphState)
    g.add_node("plan", plan_node)
    g.add_node("direct_answer", direct_answer_node)
    g.add_node("refuse", refuse_node)
    g.add_node("retrieve", retrieve_node)
    g.add_node("answer", answer_node)
    g.add_node("verify", verify_node)
    g.add_node("finalize", finalize_node)

    g.add_edge(START, "plan")
    g.add_conditional_edges("plan", route_after_plan, ["direct_answer", "refuse", "retrieve"])
    g.add_conditional_edges("retrieve", route_after_retrieve, ["answer", "finalize"])
    g.add_edge("answer", "verify")
    g.add_conditional_edges("verify", route_after_verify, ["answer", "finalize"])
    g.add_edge("direct_answer", END)
    g.add_edge("refuse", END)
    g.add_edge("finalize", END)
    return g.compile()


@lru_cache(maxsize=1)
def get_graph() -> Any:
    """Compile once per process."""
    return build_graph()


EventSink = Callable[[str, dict[str, Any]], None]

METRIC_FOR_CATEGORY = {
    "revenue": "revenue", "net_income": "net_income", "operating_income": "operating_income",
    "gross_profit": "gross_profit", "r_and_d": "research_and_development", "sg_and_a": "sga",
    "eps": "eps_diluted", "cash_flow": "free_cash_flow", "balance_sheet": "total_assets",
}  # fmt: skip


def _stage(
    after: str, update: dict[str, Any], state: dict[str, Any]
) -> tuple[str, str, str] | None:
    """(stage, label, detail) to show once node `after` has finished."""
    if after == "plan":
        route = update.get("route")
        if route == "direct":
            return "answering", "Answering", "General finance question — no filing lookup needed"
        if route == "out_of_scope":
            return None
        names = ", ".join(update.get("tickers") or []) or "your documents"
        return "retrieving", "Searching filings", names
    if after == "retrieve":
        chunks = update.get("chunks") or []
        docs = {
            c.get("accession") or c.get("document_id")
            for c in chunks
            if c.get("chunk_type") != "xbrl"
        }
        xbrl = any(c.get("chunk_type") == "xbrl" for c in chunks)
        detail = f"{len(chunks) - xbrl} passages from {len(docs)} filing{'s' * (len(docs) != 1)}"
        if xbrl:
            detail += " + XBRL financial data"
        if update.get("cache_hit"):
            detail += " (cached)"
        return ("answering", "Writing a cited answer", detail) if chunks else None
    if after == "answer":
        n = len(update.get("computations") or [])
        return (
            "verifying",
            "Checking every figure",
            f"{n} calculation{'s' * (n != 1)} run" if n else "",
        )
    if after == "verify":
        v = update.get("verification") or {}
        if update.get("repair_feedback"):
            return "repairing", "Revising", f"{v.get('unverified', 0)} figure(s) couldn't be traced"
        ok = v.get("verified", 0) + v.get("computed", 0)
        return (
            "finalizing",
            "Finalizing",
            f"{ok}/{v.get('total', 0)} figures verified" if v.get("total") else "",
        )
    return None


def run_query(
    question: str,
    conversation_context: str | None = None,
    document_ids: list[int] | None = None,
    on_event: EventSink | None = None,
) -> GraphState:
    state: dict[str, Any] = dict(create_initial_state(question, conversation_context))
    state["document_ids"] = document_ids or []
    for chunk in get_graph().stream(state, stream_mode="updates"):
        for node, update in chunk.items():
            if not update:
                continue
            state.update(update)
            if on_event:
                stage = _stage(node, update, state)
                if stage:
                    on_event("stage", {"stage": stage[0], "label": stage[1], "detail": stage[2]})
    return cast(GraphState, state)


def build_chart(state: GraphState) -> dict[str, Any] | None:
    """A series chart when the answer spans several years or companies (from XBRL facts)."""
    plan = state.get("plan") or {}
    chunks = state.get("chunks") or []
    metric = METRIC_FOR_CATEGORY.get(plan.get("metric_category", ""))
    tickers = state.get("tickers") or []
    if not metric or not tickers or not any(c.get("chunk_type") == "xbrl" for c in chunks):
        return None
    years = sorted(plan.get("fiscal_years") or [])
    if len(tickers) == 1 and len(years) < 2 and plan.get("route") != "calculate":
        return None
    if years:
        years = sorted({*years, years[0] - 1})
    from app.edgar.facts import LABELS
    from app.retrieval.facts import get_facts

    series = []
    unit = "USD"
    for t in tickers:
        rows = get_facts(t, years or None, [metric])
        if not years:
            rows = rows[-5:]
        if rows:
            unit = rows[0]["unit"]
            series.append(
                {
                    "name": t,
                    "points": [{"x": f"FY{r['fiscal_year']}", "y": r["value"]} for r in rows],
                }
            )
    if sum(len(s["points"]) for s in series) < 2:
        return None
    return {"title": LABELS.get(metric, metric), "metric": metric, "unit": unit, "series": series}


def build_response(
    raw_question: str, resolved_question: str, state: GraphState, usage: dict, latency_ms: int
) -> dict[str, Any]:
    """API/eval-facing result."""
    chunks = state.get("chunks") or []
    cited_ids = [c["chunk_id"] for c in state.get("citations") or []]
    ordered = sorted(chunks, key=lambda c: (c["chunk_id"] not in cited_ids,))
    chunk_sources = [
        {k: c.get(k) for k in ("chunk_id", "company", "ticker", "fiscal_year", "section_name",
                               "item_number", "chunk_type", "table_name", "rerank_score",
                               "source_url", "period_end", "document_id")}
        for c in ordered
    ]  # fmt: skip
    try:
        chart = build_chart(state) if state.get("answer_source") == "generated" else None
    except Exception:
        logger.exception("chart build failed")
        chart = None
    return {
        "raw_question": raw_question,
        "resolved_question": resolved_question,
        "question_was_resolved": raw_question.strip() != resolved_question.strip(),
        "final_answer": state.get("final_answer", ""),
        "answer_source": state.get("answer_source", ""),
        "error_message": state.get("error_message"),
        "cache_hit": bool(state.get("cache_hit")),
        "route": state.get("route", ""),
        "tickers": state.get("tickers", []),
        "plan": state.get("plan", {}),
        "confidence": state.get("confidence", "none"),
        "citations": state.get("citations", []),
        "computations": state.get("computations", []),
        "verification": state.get("verification", {}),
        "chunk_sources": chunk_sources,
        "chart": chart,
        "suggested_tickers": state.get("suggested_tickers") or [],
        "usage": {**usage, "latency_ms": latency_ms},
    }


def answer_question(
    raw_question: str,
    history: list[dict],
    *,
    document_ids: list[int] | None = None,
    on_event: EventSink | None = None,
) -> dict[str, Any]:
    """Resolve against history, run the graph, return the response dict (no persistence)."""
    started = time.perf_counter()
    with track_usage() as tracker:
        if history and on_event:
            on_event(
                "stage", {"stage": "resolving", "label": "Reading the conversation", "detail": ""}
            )
        resolved = resolve_context(raw_question, history)
        if on_event:
            on_event(
                "stage",
                {
                    "stage": "planning",
                    "label": "Planning",
                    "detail": resolved if resolved != raw_question else "",
                },
            )
        context = _format_history(history) if history else None
        state = run_query(resolved, context, document_ids, on_event)
    latency_ms = round((time.perf_counter() - started) * 1000)
    return build_response(raw_question, resolved, state, tracker.summary(), latency_ms)


def run_session_query(
    session_id: str, raw_question: str, *, on_event: EventSink | None = None
) -> dict[str, Any]:
    """Answer within a session (using its attached documents) and persist the turn."""
    history = get_history(session_id, last_n=settings.context_window)
    result = answer_question(
        raw_question, history, document_ids=session_document_ids(session_id), on_event=on_event
    )
    add_turn(
        session_id=session_id,
        raw_question=raw_question,
        resolved_question=result["resolved_question"],
        route=result["route"],
        companies=result["tickers"],
        final_answer=result["final_answer"],
        error_message=result["error_message"],
        details={k: result[k] for k in ("answer_source", "citations", "computations",
                                         "verification", "confidence", "chunk_sources",
                                         "cache_hit", "chart", "suggested_tickers", "usage")},
    )  # fmt: skip
    usage = result.get("usage") or {}
    logger.info(
        "answer_completed",
        extra={
            "route": result["route"],
            "tickers": result["tickers"],
            "answer_source": result["answer_source"],
            "verification": (result.get("verification") or {}).get("status"),
            "cache_hit": result["cache_hit"],
            "latency_ms": usage.get("latency_ms"),
            "input_tokens": usage.get("input_tokens"),
            "output_tokens": usage.get("output_tokens"),
            "cost_usd": usage.get("cost_usd"),
        },
    )
    return result
