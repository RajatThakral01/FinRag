"""
Blocks → retrieval chunks.

Prose is packed within an Item (never across Items) to ~settings.chunk_tokens, carrying
the last paragraph over as overlap; a paragraph longer than the budget is split on
sentences. Each table is its own chunk; big tables are split by rows with the column
header repeated. Every chunk starts with a one-line context header, e.g.

    Apple Inc. · 10-K FY2024 · Item 8. Financial Statements… · CONSOLIDATED STATEMENTS OF OPERATIONS · in millions

so the embedding, the keyword index and the answer model all know where a passage is from.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import lru_cache

import tiktoken

from app.core.config import settings
from app.edgar.parser import NUMERIC_CELL_RE, Block, item_label, to_markdown

# Tiny tables (a two-row footnote table) read better inline with the prose around them.
INLINE_TABLE_TOKENS = 40


@dataclass
class ChunkDraft:
    position: int
    item: str
    section_name: str
    chunk_type: str  # prose | table
    table_name: str
    text: str


@lru_cache(maxsize=1)
def _enc() -> tiktoken.Encoding:
    return tiktoken.get_encoding("cl100k_base")


def n_tokens(text: str) -> int:
    return len(_enc().encode(text, disallowed_special=()))


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?;])\s+(?=[A-Z(•])", text) if s]


def _split_long(text: str, budget: int) -> list[str]:
    parts, cur = [], ""
    for s in _sentences(text):
        if cur and n_tokens(cur + " " + s) > budget:
            parts.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        parts.append(cur)
    # a single "sentence" over budget (lists, legal run-ons): hard split by tokens
    out: list[str] = []
    for p in parts:
        toks = _enc().encode(p, disallowed_special=())
        out.extend(_enc().decode(toks[i : i + budget]) for i in range(0, len(toks), budget))
    return out


def _context(company: str, form: str, fiscal_year: int | None, section: str, *extra: str) -> str:
    fy = f" FY{fiscal_year}" if fiscal_year else ""
    bits = [company, f"{form}{fy}", section, *[e for e in extra if e and e != section]]
    return " · ".join(bits)


_DATE_CELL_RE = re.compile(
    r"^[A-Za-z .,()/-]*?(?:\d{1,2},?\s+)?(?:19|20)\d{2}[A-Za-z .,()/-]*$"
)  # "2025", "Fiscal 2025", "September 27, 2025", "Dec. 31, 2024", "(2025)"


def _is_value_cell(cell: str) -> bool:
    """A figure ("$54,253", "(748)", "46.2%", "—"), not a year or a heading like
    "Year Ended December 31," (QA D-B4)."""
    c = cell.strip()
    if not c or _DATE_CELL_RE.match(c):
        return False
    return bool(NUMERIC_CELL_RE.match(c))


def _table_pieces(block: Block, budget: int) -> list[str]:
    rows = block.rows
    if n_tokens(block.text) <= budget or len(rows) < 4:
        return [block.text]
    # Column headers end at the first row with a real value. Year and date rows ("2026 | 2025",
    # "September 27, 2025") are headers, so every piece of a split table keeps them (QA D-B4).
    first_data = next(
        (i for i, r in enumerate(rows) if any(_is_value_cell(c) for c in r[1:])),
        1,
    )
    header, body = rows[: max(first_data, 1)], rows[max(first_data, 1) :]
    pieces: list[str] = []
    cur: list[list[str]] = []
    for r in body:
        if cur and n_tokens(to_markdown(header + cur + [r])) > budget:
            pieces.append(to_markdown(header + cur))
            cur = []
        cur.append(r)
    if cur:
        pieces.append(to_markdown(header + cur))
    return pieces


def _header_rows(rows: list[list[str]]) -> list[list[str]]:
    first = next((i for i, r in enumerate(rows) if any(_is_value_cell(c) for c in r[1:])), 0)
    return rows[:first]


def _has_years(rows: list[list[str]]) -> bool:
    return any(_DATE_CELL_RE.match(c.strip()) for r in rows for c in r[1:] if c.strip())


def _continue_table(prev: Block | None, b: Block) -> Block:
    """A table printed right under another with the same columns and no year row of its own
    ("Gross margin percentage:" under Apple's gross margin table) shares its column headers
    (QA-D-10)."""
    if prev is None or not b.rows or not prev.rows or len(b.rows[0]) != len(prev.rows[0]):
        return b
    if _has_years(_header_rows(b.rows)):
        return b
    header = [r for r in _header_rows(prev.rows) if any(c.strip() for c in r[1:])]
    if not header or not _has_years(header):
        return b
    rows = header + b.rows
    return replace(b, rows=rows, text=to_markdown(rows), unit=b.unit or "")


def chunk_blocks(
    blocks: list[Block], *, company: str, form: str = "10-K", fiscal_year: int | None = None
) -> list[ChunkDraft]:
    budget = settings.chunk_tokens
    drafts: list[ChunkDraft] = []
    # Some filers (Intel) don't use "Item N" headings; their own headings are the sections then.
    has_items = any(b.item for b in blocks)

    def section(item: str, heading: str) -> str:
        if item:
            return item_label(item)
        return "Cover" if has_items else (heading or form)  # uploads: "Document", not "10-K"

    def emit(item: str, kind: str, table_name: str, header: str, body: str, sect: str) -> None:
        drafts.append(
            ChunkDraft(
                position=len(drafts),
                item=item,
                section_name=sect[:200],
                chunk_type=kind,
                table_name=table_name,
                text=f"{header}\n{body}",
            )
        )

    paras: list[str] = []
    para_item, para_heading = "", ""

    def flush_prose(keep_overlap: bool) -> None:
        nonlocal paras
        if not paras:
            return
        sect = section(para_item, para_heading)
        header = _context(company, form, fiscal_year, sect, para_heading)
        emit(para_item, "prose", "", header, "\n\n".join(paras), sect)
        last = paras[-1]
        paras = [last] if keep_overlap and n_tokens(last) < budget // 3 else []

    prev_table: Block | None = None
    for b in blocks:
        if b.item != para_item:
            flush_prose(keep_overlap=False)
            para_item, para_heading = b.item, b.heading
            prev_table = None

        if b.kind == "table":
            b = _continue_table(prev_table, b)
            prev_table = b
        else:
            prev_table = None

        if b.kind == "table" and n_tokens(b.text) > INLINE_TABLE_TOKENS:
            flush_prose(keep_overlap=False)
            title = b.table_title or b.heading
            sect = section(b.item, b.heading)
            header = _context(company, form, fiscal_year, sect, title, b.unit)
            for piece in _table_pieces(b, settings.table_chunk_tokens):
                emit(b.item, "table", title, header, piece, sect)
            para_heading = b.heading
            continue

        text = b.text
        if b.heading != para_heading and paras:
            flush_prose(keep_overlap=False)
        para_heading = b.heading
        for piece in _split_long(text, budget) if n_tokens(text) > budget else [text]:
            if paras and n_tokens("\n\n".join([*paras, piece])) > budget:
                flush_prose(keep_overlap=True)
            paras.append(piece)
    flush_prose(keep_overlap=False)
    return drafts
