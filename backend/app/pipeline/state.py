"""LangGraph state for one query."""

from typing import Any, TypedDict


class GraphState(TypedDict, total=False):
    # input
    question: str  # standalone (resolved) question
    conversation_context: str | None
    document_ids: list[int]  # uploaded documents attached to the session

    # plan
    plan: dict[str, Any]
    route: str
    tickers: list[str]

    # retrieval
    chunks: list[dict[str, Any]]
    cache_hit: bool
    confidence: str  # high | low | none
    query_embedding: list[float] | None  # reused by the cache write

    # answer
    answer: str
    citations: list[dict[str, Any]]
    computations: list[dict[str, Any]]
    verification: dict[str, Any]
    repair_attempts: int
    repair_feedback: str | None

    # output
    final_answer: str
    error_message: str | None
    answer_source: str  # generated | direct | refusal | withheld | no_evidence
    suggested_tickers: list[str]  # refusals: EDGAR companies the user could add


def create_initial_state(question: str, conversation_context: str | None = None) -> GraphState:
    return {
        "question": question,
        "conversation_context": conversation_context,
        "plan": {},
        "route": "",
        "tickers": [],
        "chunks": [],
        "cache_hit": False,
        "confidence": "none",
        "answer": "",
        "citations": [],
        "computations": [],
        "verification": {},
        "repair_attempts": 0,
        "repair_feedback": None,
        "final_answer": "",
        "error_message": None,
        "answer_source": "",
        "suggested_tickers": [],
    }
