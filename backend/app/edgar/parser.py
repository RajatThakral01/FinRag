"""
10-K HTML (inline XBRL) → ordered blocks with Item structure.

    parse_filing(html) -> list[Block]

What it handles:
  • hidden XBRL header, scripts, styles, display:none elements
  • mixed inline/block HTML (text split across <span>s, <div>s and <br>s)
  • tables → clean Markdown: "$" and ")" / "%" cells merged into the number,
    empty spacer columns removed, rows right-aligned under their year headers
  • layout tables (bullets, signatures) → plain text; table of contents → dropped
  • page numbers and running headers/footers → dropped
  • "Item 7. Management's Discussion…" boundaries, ignoring the table of contents
  • table titles ("CONSOLIDATED STATEMENTS OF OPERATIONS") and unit hints ("in millions")
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

from lxml import etree, html

ITEM_TITLES: dict[str, str] = {
    "1": "Business",
    "1A": "Risk Factors",
    "1B": "Unresolved Staff Comments",
    "1C": "Cybersecurity",
    "2": "Properties",
    "3": "Legal Proceedings",
    "4": "Mine Safety Disclosures",
    "5": "Market for Registrant's Common Equity",
    "6": "Reserved",
    "7": "Management's Discussion and Analysis",
    "7A": "Quantitative and Qualitative Disclosures About Market Risk",
    "8": "Financial Statements and Supplementary Data",
    "9": "Changes in and Disagreements with Accountants",
    "9A": "Controls and Procedures",
    "9B": "Other Information",
    "9C": "Disclosure Regarding Foreign Jurisdictions that Prevent Inspections",
    "10": "Directors, Executive Officers and Corporate Governance",
    "11": "Executive Compensation",
    "12": "Security Ownership",
    "13": "Certain Relationships and Related Transactions",
    "14": "Principal Accountant Fees and Services",
    "15": "Exhibits and Financial Statement Schedules",
    "16": "Form 10-K Summary",
}
ITEM_ORDER = {k: i for i, k in enumerate(ITEM_TITLES)}

BLOCK_TAGS = {
    "div", "p", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol", "section",
    "article", "table", "center", "blockquote", "body", "html", "hr", "dl", "dt", "dd",
}  # fmt: skip
DROP_TAGS = {"script", "style", "head", "title", "meta", "link", "noscript"}

ITEM_RE = re.compile(
    r"^(?:part\s+[iv]+\s*[,.:\-–—]?\s*)?item[\s\xa0]+(\d{1,2}[a-c]?)\s*[.:\-–—]?\s*(.*)$",
    re.IGNORECASE,
)
UNIT_RE = re.compile(
    r"\(\s*(?:in|dollars in|amounts in|\$ in|in u\.s\.)\s*(millions|thousands|billions)", re.I
)
# A cell or caption that is only a unit note: "In thousands", "$ in millions, except per share"
UNIT_CELL_RE = re.compile(
    r"^\s*\(?\s*(?:\$\s*)?(?:dollars |amounts )?in (millions|thousands|billions)\b[^\d]*$", re.I
)
PAGE_NUM_RE = re.compile(
    r"^(?:page\s*)?[-–]?\s*(?:\d{1,3}|[ivxl]{1,6}|[a-z]-\d{1,3}|f-\d{1,3})\s*[-–]?$", re.I
)
FS_START_RE = re.compile(
    r"^(report of independent registered public accounting firm|consolidated (balance sheets?|"
    r"statements? of (operations|income|earnings))|index to (consolidated )?financial statements)",
    re.I,
)
NUMERIC_CELL_RE = re.compile(r"^[\$€£(]*\s*-?[\d,]+(?:\.\d+)?\s*[)%]*$|^[—–-]$")


@dataclass
class Block:
    kind: str  # text | table
    text: str
    item: str = ""  # "7", "1A", "" (cover / before Item 1)
    heading: str = ""  # nearest sub-heading inside the item
    table_title: str = ""
    unit: str = ""  # "in millions" etc. (tables)
    rows: list[list[str]] = field(default_factory=list)  # tables only


def _clean(s: str) -> str:
    s = s.replace("\xa0", " ").replace("​", "").replace("’", "'")
    return re.sub(r"\s+", " ", s).strip()


def _hidden(el: etree._Element) -> bool:
    style = (el.get("style") or "").replace(" ", "").lower()
    return "display:none" in style


def _local(tag: object) -> str:
    return tag.split("}")[-1].split(":")[-1].lower() if isinstance(tag, str) else ""


# ── tables ──────────────────────────────────────────────────────────────────


def _row_cells(tr: etree._Element) -> list[str]:
    cells: list[str] = []
    for td in tr:
        if _local(td.tag) not in ("td", "th"):
            continue
        text = _clean("".join(td.itertext()))
        cells.append(text)
        span = int(td.get("colspan") or 1) if (td.get("colspan") or "1").isdigit() else 1
        cells.extend([""] * (min(span, 20) - 1))
    return cells


def _merge_symbols(cells: list[str]) -> list[str]:
    """'$' + '391,035' → '$391,035'; '(2,722' + ')' → '(2,722)'; '14' + '%' → '14%'."""
    out: list[str] = []
    pending_prefix = ""
    for c in cells:
        if not c:
            continue
        if c in ("$", "€", "£", "$(", "("):
            pending_prefix += c
            continue
        if re.fullmatch(r"[)%]+|\)%|%\)", c) and out:
            out[-1] += c
            continue
        out.append(pending_prefix + c)
        pending_prefix = ""
    return out


def _is_label(cell: str) -> bool:
    return bool(re.search(r"[A-Za-z]", cell)) and not re.fullmatch(
        r"(?:fiscal\s*)?(?:19|20)\d{2}|(?:q[1-4]\s*)?(?:19|20)\d{2}", cell, re.I
    )


def table_rows(table: etree._Element) -> list[list[str]]:
    rows = []
    for tr in table.iter():
        if _local(tr.tag) != "tr":
            continue
        cells = _merge_symbols(_row_cells(tr))
        if cells:
            rows.append(cells)
    if not rows:
        return []
    width = max(len(r) for r in rows)
    first_data = next(
        (i for i, r in enumerate(rows) if any(NUMERIC_CELL_RE.match(c) for c in r[1:])), len(rows)
    )
    aligned = []
    for i, r in enumerate(rows):
        pad = [""] * (width - len(r))
        # Column headers above the first data row ("2026 | 2025 | 2024", "Years Ended")
        # sit over the value columns; other label rows pad on the right.
        header = i < first_data and len(r) < width and not r[0].endswith(":")
        aligned.append(pad + r if header or not _is_label(r[0]) else r + pad)
    return aligned


def to_markdown(rows: list[list[str]]) -> str:
    if not rows:
        return ""
    width = len(rows[0])
    esc = [[c.replace("|", "/") for c in r] for r in rows]
    lines = ["| " + " | ".join(esc[0]) + " |", "|" + "---|" * width]
    lines += ["| " + " | ".join(r) + " |" for r in esc[1:]]
    return "\n".join(lines)


def _numeric_share(rows: list[list[str]]) -> float:
    cells = [c for r in rows for c in r if c]
    return sum(bool(NUMERIC_CELL_RE.match(c)) for c in cells) / max(len(cells), 1)


def _is_toc(rows: list[list[str]]) -> bool:
    items = sum(bool(ITEM_RE.match(r[0])) or any(ITEM_RE.match(c) for c in r[:2]) for r in rows)
    return items >= 3


# ── walk ────────────────────────────────────────────────────────────────────


@dataclass
class _Raw:
    kind: str
    text: str
    rows: list[list[str]] = field(default_factory=list)


def _walk(el: etree._Element, out: list[_Raw], buf: list[str]) -> None:
    tag = _local(el.tag)
    if tag in DROP_TAGS or tag == "header" or _hidden(el) or not isinstance(el.tag, str):
        return

    def flush() -> None:
        text = _clean("".join(buf))
        buf.clear()
        if text:
            out.append(_Raw("text", text))

    if tag == "table":
        flush()
        rows = table_rows(el)
        if not rows or _is_toc(rows):
            return
        if len(rows) >= 2 and _numeric_share(rows) >= 0.15:
            out.append(_Raw("table", "", rows))
        else:  # layout table: bullets, signatures, two-column text
            for r in rows:
                text = _clean(" ".join(r))
                if text:
                    out.append(_Raw("text", text))
        return

    if tag == "br":
        buf.append(" ")
    is_block = tag in BLOCK_TAGS
    if is_block:
        flush()
    if el.text:
        buf.append(el.text)
    for child in el:
        _walk(child, out, buf)
        if child.tail:
            buf.append(child.tail)
    if is_block:
        flush()


def _drop_noise(raws: list[_Raw]) -> list[_Raw]:
    short = Counter(r.text for r in raws if r.kind == "text" and len(r.text) < 90)
    out = []
    for r in raws:
        if r.kind == "text":
            t = r.text
            if PAGE_NUM_RE.match(t) or t.lower() in ("table of contents", "index"):
                continue
            if len(t) < 90 and short[t] >= 4 and not ITEM_RE.match(t):
                continue  # running header/footer ("Apple Inc. | 2024 Form 10-K | 21")
            if re.search(r"form 10-k\s*\|\s*\d+$", t, re.I):
                continue
        out.append(r)
    return out


def _item_heading(text: str) -> tuple[str, str] | None:
    if len(text) > 160:
        return None
    m = ITEM_RE.match(text)
    if not m:
        return None
    num = m.group(1).upper()
    if num not in ITEM_TITLES:
        return None
    title = m.group(2).strip(" .")
    # prose that merely starts with "Item 7 of this report…" is not a heading
    if re.match(r"(of|in|to|and)\b", title, re.I):
        return None
    return num, title


def _assign_items(raws: list[_Raw]) -> list[str]:
    """Item label for every raw block; table-of-contents headings are ignored."""
    cands = [
        (i, h[0]) for i, r in enumerate(raws) if r.kind == "text" and (h := _item_heading(r.text))
    ]

    def content_after(k: int) -> int:
        start = cands[k][0] + 1
        end = cands[k + 1][0] if k + 1 < len(cands) else len(raws)
        return sum(len(r.text) + 40 * len(r.rows) for r in raws[start:end])

    # Drop TOC-style candidates: almost nothing before the next heading, and the
    # same item appears again later.
    kept: list[tuple[int, str]] = []
    for k, (idx, num) in enumerate(cands):
        later = any(n == num for _, n in cands[k + 1 :])
        if later and content_after(k) < 300:
            continue
        kept.append((idx, num))

    # Enforce document order: an item can't precede one already seen.
    ordered: list[tuple[int, str]] = []
    for idx, num in kept:
        if ordered and ITEM_ORDER[num] <= ITEM_ORDER[ordered[-1][1]]:
            continue
        ordered.append((idx, num))

    labels = [""] * len(raws)
    current, j = "", 0
    for i in range(len(raws)):
        while j < len(ordered) and ordered[j][0] == i:
            current = ordered[j][1]
            j += 1
        labels[i] = current
    return labels


def _is_unit_line(text: str) -> bool:
    """A caption that only states the unit: "(Dollars in millions)", "In thousands"."""
    t = text.strip()
    return bool(UNIT_CELL_RE.match(t) or (UNIT_RE.match(t) and len(t) < 60))


def _is_subheading(text: str) -> bool:
    if text[:1] in "•●◦▪-–—*·":
        return False
    if len(text) > 110 or len(text) < 4 or (text.endswith((".", ":", ";", ",")) and len(text) > 60):
        return False
    if NUMERIC_CELL_RE.match(text) or not re.search(r"[A-Za-z]{3}", text):
        return False
    words = re.findall(r"[A-Za-z][A-Za-z'&\-]*", text)
    if not words:
        return False
    caps = sum(
        w[0].isupper()
        for w in words
        if w.lower()
        not in {"and", "of", "the", "in", "for", "to", "on", "a", "an", "or", "by", "with"}
    )
    return text.isupper() or caps >= max(1, int(0.6 * len(words))) or bool(re.match(r"note \d+", text, re.I))  # fmt: skip


def _strip_page_number(text: str) -> str:
    """'Risk Factors 40' (running header with page number) → 'Risk Factors'; keeps 'Note 5'."""
    if re.match(r"(note|item|part)\s+\w+$", text, re.I) or len(text.split()) < 3:
        return text
    return re.sub(r"\s+\d{1,3}$", "", text)


def parse_filing(content: bytes | str) -> list[Block]:
    doc = html.fromstring(content)
    for br in doc.iter("br"):
        br.tail = " " + (br.tail or "")
    for bad in doc.xpath("//*[local-name()='header' and contains(name(), 'ix')]"):
        bad.getparent().remove(bad)
    body = doc.find("body")
    raws: list[_Raw] = []
    _walk(body if body is not None else doc, raws, [])
    raws = _drop_noise(raws)
    items = _assign_items(raws)

    # Some filers (NVIDIA, Netflix…) put the financial statements in F-pages after
    # Item 15/16; label those as Item 8 so "financial statements" means one thing.
    in_f_pages = False
    for i, (raw, item) in enumerate(zip(raws, items, strict=True)):
        if item in ("15", "16") and raw.kind == "text" and FS_START_RE.search(raw.text[:120]):
            in_f_pages = True
        if in_f_pages:
            items[i] = "8"

    blocks: list[Block] = []
    heading = ""
    recent: list[str] = []  # last few short text blocks (captions)
    last_item = None
    for raw, item in zip(raws, items, strict=True):
        if item != last_item:
            heading, recent, last_item = "", [], item
        if raw.kind == "text":
            if _item_heading(raw.text) and item:
                recent = []
                continue  # the boundary itself carries no content
            if _is_subheading(raw.text):
                heading = _strip_page_number(raw.text)
                recent = ([*recent, raw.text])[-3:]
                continue
            recent = ([*recent, raw.text])[-3:] if len(raw.text) < 200 else []
            blocks.append(Block("text", raw.text, item, heading))
            continue

        rows = raw.rows
        # "(Dollars in millions)" is the unit line, not the title (QA-C-15)
        captions = [t for t in recent if _is_subheading(t) and not _is_unit_line(t)]
        title = captions[-1] if captions else heading
        unit_src = " ".join(recent) + " " + " ".join(" ".join(r) for r in rows[:4])
        m = UNIT_RE.search(unit_src) or next(
            (
                u
                for t in [*recent, *(c for r in rows[:4] for c in r)]
                if (u := UNIT_CELL_RE.match(t))
            ),
            None,
        )
        unit = f"in {m.group(1).lower()}" if m else ""
        blocks.append(Block("table", to_markdown(rows), item, heading, title, unit, rows))
        recent = []
    return blocks


def item_label(item: str) -> str:
    return f"Item {item}. {ITEM_TITLES[item]}" if item in ITEM_TITLES else "Cover"
