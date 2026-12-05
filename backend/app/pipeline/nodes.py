"""
Pipeline nodes. Each takes the GraphState and returns a partial update.

plan → retrieve → answer ⇄ verify → finalize       (plus direct / refuse branches)
"""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from anthropic.types import Message

from app.core import llm
from app.core.config import settings
from app.pipeline import prompts
from app.pipeline.schemas import QueryPlan
from app.pipeline.state import GraphState
from app.pipeline.verify import verify_answer, verify_computations
from app.retrieval import companies
from app.retrieval.calculator import COMPUTE_TOOL, run_compute_tool
from app.retrieval.companies import Company, coverage_text, mentioned_in, resolve
from app.retrieval.embeddings import embed_query
from app.retrieval.facts import facts_document
from app.retrieval.hybrid import Chunk, search
from app.sessions.cache import get_cache, put_cache
from app.sessions.store import documents_for

logger = logging.getLogger(__name__)


# ── plan ────────────────────────────────────────────────────────────────────


def _fallback_plan(question: str) -> QueryPlan:
    mentioned = mentioned_in(question) or list(companies.all_companies())
    return QueryPlan(
        route="retrieve",
        tickers=[c.ticker for c in mentioned],
        unindexed_companies=[],
        fiscal_years=[],
        metric_category="general",
        search_queries=[],
        out_of_scope_reason="",
    )


def _span(years: tuple[int, ...]) -> str:
    return f"FY{years[0]}–FY{years[-1]}" if len(years) > 1 else f"FY{years[0]}"


def _years_out_of_range(plan: QueryPlan) -> str | None:
    """Deterministic backstop: every requested year lacks figures for some company."""
    if not plan.fiscal_years:
        return None
    for ticker in plan.tickers:
        company = companies.get(ticker)
        if company is None or not company.figures_years:
            continue
        missing = [y for y in plan.fiscal_years if y not in company.figures_years]
        if missing and len(missing) == len(plan.fiscal_years):
            years = ", ".join(f"FY{y}" for y in missing)
            return f"I have {company.name} figures for {_span(company.figures_years)}, not {years}."
    return None


def plan_node(state: GraphState) -> dict[str, Any]:
    question = state["question"]
    docs = [d for d in documents_for(state.get("document_ids") or []) if d["status"] == "ready"]
    doc_note = (
        prompts.PLANNER_DOCUMENTS.format(titles="\n".join(f"- {d['title']}" for d in docs))
        if docs
        else ""
    )
    try:
        plan = llm.parse(
            node="plan",
            effort=settings.effort_planner,
            system=prompts.PLANNER.format(coverage=coverage_text(), documents=doc_note),
            user=question,
            output_format=QueryPlan,
        )
    except (llm.LLMConfigError, llm.LLMRefusalError):
        raise
    except Exception:
        logger.exception("planner failed; using fallback plan")
        plan = _fallback_plan(question)

    tickers: list[str] = []
    for t in plan.tickers:  # keep indexed tickers only, normalised
        company = resolve(t)
        if company and company.ticker not in tickers:
            tickers.append(company.ticker)
    plan.tickers = tickers
    plan.search_queries = [q for q in plan.search_queries if q.strip()][:3]
    plan.fiscal_years = sorted({y for y in plan.fiscal_years if 1990 <= y <= 2100})[-6:]

    if plan.route == "out_of_scope" and docs and not plan.tickers:
        # With documents attached, a question about a company or year we don't index is most
        # likely about those documents ("Orca Freight" in an uploaded memo): search them, and
        # let the answer say if they don't cover it (QA D-08: refused one try in two).
        plan.route, plan.out_of_scope_reason, plan.unindexed_companies = "retrieve", "", []
        plan.search_queries = plan.search_queries or [question]

    if plan.route in ("retrieve", "calculate"):
        if not plan.tickers and docs:
            pass  # a question about the attached documents only
        elif not plan.tickers:
            if plan.unindexed_companies:
                plan.route = "out_of_scope"
                plan.out_of_scope_reason = plan.out_of_scope_reason or "That company isn't indexed."
            else:
                mentioned = mentioned_in(question) or list(companies.all_companies())
                plan.tickers = [c.ticker for c in mentioned]
        reason = _years_out_of_range(plan) if plan.route != "out_of_scope" else None
        if reason:
            plan.route, plan.out_of_scope_reason = "out_of_scope", reason

    return {"plan": plan.model_dump(), "route": plan.route, "tickers": plan.tickers}


# ── direct / refuse ─────────────────────────────────────────────────────────


def direct_answer_node(state: GraphState) -> dict[str, Any]:
    message = llm.create_message(
        node="direct",
        effort=settings.effort_direct,
        system=prompts.DIRECT,
        messages=[{"role": "user", "content": state["question"]}],
    )
    answer = llm.text_of(message)
    return {
        "answer": answer,
        "final_answer": answer,
        "answer_source": "direct",
        "verification": {"status": "not_applicable", "total": 0, "figures": []},
    }


def _edgar_matches(names: list[str]) -> list[str]:
    """'Intel' → 'Intel Corp (INTC)' when EDGAR knows it (best effort, cached lookups)."""
    from app.edgar import lookup
    from app.edgar.client import user_agent_problem

    if not names or user_agent_problem():
        return []

    found = []
    for n in names[:3]:
        try:
            hits = lookup.search(n, limit=1)
        except Exception:
            logger.warning("EDGAR lookup failed for %r", n, exc_info=True)
            return []
        if hits and companies.get(hits[0].ticker) is None:
            found.append(f"{companies.pretty_name(hits[0].name)} ({hits[0].ticker})")
    return found


def refuse_node(state: GraphState) -> dict[str, Any]:
    plan = state["plan"]
    reason = (
        plan.get("out_of_scope_reason") or "It falls outside the companies and periods covered."
    )
    suggestion = ""
    matches = _edgar_matches(plan.get("unindexed_companies") or [])
    if matches:
        many = len(matches) > 1
        suggestion = prompts.ADD_COMPANY.format(
            names=" and ".join(matches),
            verb="are" if many else "is",
            pronoun="them" if many else "it",
        )
    return {
        "final_answer": prompts.OUT_OF_SCOPE.format(
            reason=reason, suggestion=suggestion, coverage=coverage_text()
        ),
        "answer_source": "refusal",
        "suggested_tickers": [re.sub(r".*\((.+)\)$", r"\1", m) for m in matches],
        "verification": {"status": "not_applicable", "total": 0, "figures": []},
    }


# ── retrieve ────────────────────────────────────────────────────────────────


def _cache_key(plan: dict) -> tuple[str, list[str], str]:
    years = ",".join(str(y) for y in sorted(plan.get("fiscal_years") or []))
    return plan["route"], sorted(plan["tickers"]), f"{plan['metric_category']}|{years}"


def scope_years(company: Company, years: list[int]) -> list[int]:
    """Which indexed 10-Ks to search. A year's own 10-K if indexed, else the next one or
    two (they repeat prior-year comparatives); no year asked → the latest 10-K."""
    have = company.filing_years
    if not have:
        return []
    if not years:
        return [have[-1]]
    picked: list[int] = []
    for y in years:
        for candidate in (y, y + 1, y + 2):
            if candidate in have:
                if candidate not in picked:
                    picked.append(candidate)
                break
    return sorted(picked)


def _wants_figures(plan: dict) -> bool:
    return plan["route"] == "calculate" or plan["metric_category"] not in (
        "general", "segments", "business_description", "risk_factors",
    )  # fmt: skip


def retrieve_node(state: GraphState) -> dict[str, Any]:
    plan = state["plan"]
    question = state["question"]
    route, tickers_key, metric_key = _cache_key(plan)

    doc_ids: list[int] = state.get("document_ids") or []
    cacheable = plan["metric_category"] != "general" and not doc_ids
    embedding: list[float] | None = None
    if cacheable:
        embedding = embed_query(question)
        cached = get_cache(route, tickers_key, metric_key, embedding)
        if cached:
            return {"chunks": cached, "cache_hit": True, "confidence": "high"}

    tickers: list[str] = plan["tickers"]
    plan_years: list[int] = plan.get("fiscal_years") or []
    base_k = (
        settings.chunks_single_company if len(tickers) == 1 else settings.chunks_per_company_multi
    )
    queries: list[str] = plan.get("search_queries") or []

    def run(ticker: str) -> tuple[list[Chunk], dict | None]:
        company = companies.get(ticker)
        if company is None:
            return [], None
        years = scope_years(company, plan_years)
        k = min(base_k + 2 * max(0, len(years) - 1), 14)
        found = search(question, queries, ticker, years, k) if years else []
        facts = facts_document(company, plan_years) if _wants_figures(plan) else None
        return found, facts

    with ThreadPoolExecutor(max_workers=min(4, len(tickers) or 1)) as pool:
        per_company = list(pool.map(run, tickers))
    if doc_ids:
        found = search(question, queries, "", None, settings.chunks_single_company, doc_ids=doc_ids)
        per_company.append((found, None))

    chunks: list[dict] = []
    for found, facts in per_company:
        if facts:
            chunks.append(facts)
        chunks.extend(c.to_dict() for c in found)

    top_scores = [g[0].rerank_score for g, _ in per_company if g and g[0].rerank_score is not None]
    if not chunks:
        confidence = "none"
    elif (
        top_scores
        and min(top_scores) < settings.low_confidence_score
        and not any(f for _, f in per_company)
    ):
        confidence = "low"
    else:
        confidence = "high"
    return {
        "chunks": chunks,
        "cache_hit": False,
        "confidence": confidence,
        "query_embedding": embedding,
    }


# ── answer ──────────────────────────────────────────────────────────────────


def _document(chunk: dict) -> dict:
    if chunk.get("chunk_type") == "xbrl":
        title = f"{chunk['company']} ({chunk['ticker']}) — SEC XBRL financial data"
    elif not chunk.get("ticker"):  # an uploaded document
        title = f"{chunk['company']} — {chunk.get('section_name') or 'document'}"
    else:
        fy = f"FY{chunk['fiscal_year']} " if chunk.get("fiscal_year") else ""
        section = chunk.get("table_name") or chunk.get("section_name") or "10-K"
        title = f"{chunk['company']} ({chunk['ticker']}) {fy}10-K — {section}"
    return {
        "type": "document",
        "source": {"type": "text", "media_type": "text/plain", "data": chunk["text"]},
        "title": title[:250],
        "citations": {"enabled": True},
    }


def render_answer(message: Message, chunks: list[dict]) -> tuple[str, list[dict]]:
    """Answer markdown with [n] markers + the citation list (numbered by first use)."""
    numbers: dict[int, int] = {}
    quotes: dict[int, list[str]] = {}
    parts: list[str] = []
    for block in message.content:
        if block.type != "text":
            continue
        parts.append(block.text)
        markers: list[int] = []
        for cit in block.citations or []:
            idx = getattr(cit, "document_index", None)
            if idx is None or idx >= len(chunks):
                continue
            n = numbers.setdefault(idx, len(numbers) + 1)
            quote = (getattr(cit, "cited_text", "") or "").strip()
            if quote and quote not in quotes.setdefault(n, []):
                quotes[n].append(quote)
            if n not in markers:
                markers.append(n)
        if markers:
            parts.append("".join(f"[{n}]" for n in sorted(markers)))
    citations = []
    for idx, n in sorted(numbers.items(), key=lambda kv: kv[1]):
        c = chunks[idx]
        citations.append(
            {
                "n": n,
                "chunk_id": c["chunk_id"],
                "company": c["company"],
                "ticker": c["ticker"],
                "fiscal_year": c.get("fiscal_year"),
                "section_name": c.get("section_name"),
                "table_name": c.get("table_name"),
                "chunk_type": c.get("chunk_type"),
                "source_url": c.get("source_url"),
                "period_end": c.get("period_end"),
                "quotes": quotes.get(n, []),
            }
        )
    return drop_repeated_sentences("".join(parts).strip()), citations


_SENTENCE_END = re.compile(r"(?<=[.!?])(?:\[\d+\])*\s+")
_MARKERS = re.compile(r"\[\d+\]")


def drop_repeated_sentences(text: str) -> str:
    """Remove a sentence that repeats the one right before it (QA D-19: "Orca Freight shipped
    1,250 containers in fiscal 2025. Orca Freight shipped 1,250 containers in fiscal 2025.")."""
    out: list[str] = []
    for para in text.split("\n"):
        pieces, last, keep = [], 0, []
        for m in _SENTENCE_END.finditer(para):
            pieces.append(para[last : m.end()])
            last = m.end()
        pieces.append(para[last:])
        prev = None
        for piece in pieces:
            key = " ".join(_MARKERS.sub("", piece).split()).lower()
            if key and key == prev:
                continue
            keep.append(piece)
            prev = key or prev
        out.append("".join(keep).rstrip() if len(keep) < len(pieces) else para)
    return "\n".join(out)


def answer_node(state: GraphState) -> dict[str, Any]:
    chunks = state["chunks"]
    conversation = ""
    if state.get("conversation_context"):
        conversation = prompts.CONVERSATION.format(history=state["conversation_context"])
    system = prompts.ANSWER.format(conversation=conversation)

    prompt = f"Question: {state['question']}"
    if state.get("repair_feedback"):
        # The model gets the list of bad figures, never its earlier draft: shown the draft, it
        # wrote "Correction to that figure: …" into the answer (QA-D-04).
        prompt += f"\n\n{state['repair_feedback']}"

    content: list[Any] = [_document(c) for c in chunks]
    content.append({"type": "text", "text": prompt})
    messages: list[Any] = [{"role": "user", "content": content}]
    computations: list[dict] = []
    message: Message | None = None

    for _ in range(settings.max_tool_rounds + 1):
        message = llm.create_message(
            node="answer",
            effort=settings.effort_answer,
            system=system,
            messages=messages,
            tools=[COMPUTE_TOOL],
        )
        tool_calls = [b for b in message.content if b.type == "tool_use"]
        if message.stop_reason != "tool_use" or not tool_calls:
            break
        messages.append({"role": "assistant", "content": message.content})
        results = []
        for call in tool_calls:
            text, record, is_error = run_compute_tool(dict(call.input))
            if record:
                computations.append(record)
            results.append(
                {
                    "type": "tool_result",
                    "tool_use_id": call.id,
                    "content": text,
                    "is_error": is_error,
                }
            )
        messages.append({"role": "user", "content": results})

    assert message is not None
    answer, citations = render_answer(message, chunks)
    if message.stop_reason == "max_tokens":
        answer += "\n\n_(Answer truncated.)_"
    return {
        "answer": answer,
        "citations": citations,
        "computations": computations,
        "repair_feedback": None,
    }


# ── verify / finalize ───────────────────────────────────────────────────────


def verify_node(state: GraphState) -> dict[str, Any]:
    chunks = state["chunks"]
    computations = verify_computations(state.get("computations") or [], chunks)
    verification = verify_answer(state["answer"], chunks, computations, state["question"])
    update: dict[str, Any] = {"verification": verification, "computations": computations}

    attempts = state.get("repair_attempts", 0)
    if attempts < settings.max_repairs:
        if verification["unverified"]:
            bad = [f["text"] for f in verification["figures"] if f["status"] == "unverified"]
            update["repair_feedback"] = prompts.REPAIR.format(figures=", ".join(bad))
        elif SELF_CORRECTION.search(state["answer"]):
            update["repair_feedback"] = prompts.SELF_CORRECTION
        if update.get("repair_feedback"):
            update["repair_attempts"] = attempts + 1
    return update


# Draft-revision wording that must never reach the reader (QA-D-04, Phase E D-03)
SELF_CORRECTION = re.compile(
    r"\b(?:correction(?: to)?|corrected|i misstated|misstated earlier|my (?:earlier|previous) "
    r"(?:answer|response|figure|draft)|(?:earlier|previous) draft|to clarify the (?:earlier|"
    r"previous) figure|revised (?:answer|figure))\b",
    re.I,
)


def finalize_node(state: GraphState) -> dict[str, Any]:
    if not state.get("chunks"):
        return {"final_answer": prompts.NO_EVIDENCE, "answer_source": "no_evidence"}

    verification = state.get("verification") or {}
    if verification.get("status") == "unverified":
        return {
            "final_answer": prompts.UNVERIFIED,
            "answer_source": "withheld",
            "error_message": "No figure in the draft answer could be traced to the filings.",
        }

    warnings: list[str] = []
    if verification.get("status") == "partial":
        bad = [f["text"] for f in verification["figures"] if f["status"] == "unverified"]
        warnings.append(f"Could not trace {len(bad)} figure(s) to the filings: {', '.join(bad)}.")
    if state.get("confidence") == "low":
        warnings.append("Retrieval confidence was low — check the cited sources.")

    plan = state["plan"]
    cacheable = verification.get("status") in ("verified", "no_figures")
    if not state.get("cache_hit") and cacheable and plan.get("metric_category") != "general":
        route, tickers_key, metric_key = _cache_key(plan)
        put_cache(
            route,
            tickers_key,
            metric_key,
            state.get("query_embedding") or embed_query(state["question"]),
            state["question"],
            state["chunks"],
        )

    return {
        "final_answer": state["answer"],
        "answer_source": "generated",
        "error_message": " ".join(warnings) or None,
    }
