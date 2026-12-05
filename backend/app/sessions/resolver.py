"""
Context resolution for multi-turn sessions.

resolve_context(question, history) rewrites a follow-up ("What about Tesla?",
"How did it change?") into a standalone question so every pipeline node sees a
self-contained input. Self-contained questions pass through unchanged. One
structured-output call at low effort; no call at all when there is no history.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from app.core import llm
from app.core.config import settings

RESOLVER_SYSTEM = """You turn a follow-up question in a financial research chat into a standalone
question that needs no prior context.

- If the question is already self-contained (names its company and metric, or is a general
  concept question), return it word for word. Never rephrase a self-contained question.
- Resolve pronouns ("their", "its", "the company", "both") to the companies named in the
  history; name them explicitly.
- A metric-only follow-up ("What about net income?") keeps the company from the latest turn.
- A company-only follow-up ("What about Tesla?") keeps the metric from the latest turn and asks
  it about the new company. Only treat it as a comparison if the user says compare/vs/versus.
- Never add years, periods or figures that appear in neither the question nor the history."""


class ResolvedQuestion(BaseModel):
    standalone_question: str = Field(description="The self-contained question.")


# ---------------------------------------------------------------------------
# History formatter
# ---------------------------------------------------------------------------

_ANSWER_TRUNCATE_CHARS = 300
_ANSWER_TRUNCATION_SUFFIX = "... [truncated]"


def _format_history(turns: list[dict]) -> str:
    """
    Format turn history as a readable string for the resolver prompt.

    Answers are truncated at _ANSWER_TRUNCATE_CHARS to prevent prompt bloat
    on sessions with long generated answers. The company list from each turn
    is appended to the question line so the resolver can identify which company
    was discussed even if the question phrasing didn't name it explicitly.
    """
    if not turns:
        return "(no prior conversation)"

    lines = []
    for t in turns:
        n = t["turn_number"]
        q = t["raw_question"]
        companies = t.get("companies") or []
        company_tag = f" [companies: {', '.join(companies)}]" if companies else ""
        lines.append(f"Q{n}: {q}{company_tag}")

        answer = t.get("final_answer") or ""
        if answer:
            if len(answer) > _ANSWER_TRUNCATE_CHARS:
                answer = answer[:_ANSWER_TRUNCATE_CHARS] + _ANSWER_TRUNCATION_SUFFIX
            lines.append(f"A{n}: {answer}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def resolve_context(question: str, history: list[dict]) -> str:
    """
    Rewrite a follow-up into a self-contained question using prior turns
    (oldest-first dicts from get_history). Returns the question unchanged when
    there is no history or the model returns nothing usable.
    """
    if not history:
        return question

    result = llm.parse(
        node="resolver",
        effort=settings.effort_resolver,
        system=RESOLVER_SYSTEM,
        user=f"Conversation history:\n{_format_history(history)}\n\nFollow-up question: {question}",
        output_format=ResolvedQuestion,
    )
    resolved = result.standalone_question.strip()
    return resolved or question
