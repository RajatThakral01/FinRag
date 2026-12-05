"""
Deterministic figure verification.

Every financial figure in an answer must be traceable to either:
  • a retrieved source (filing passage or XBRL table) → status "verified"
  • a compute-tool result                             → status "computed"
  • the user's own question                           → status "given"
otherwise it is "unverified".

A match has to agree on more than digits (QA Phase C, QA-C-01…10):
  • scale: a table figure is read in the table's own unit ("in millions", "in thousands") or
    the scale written next to it; it is never tried at every scale;
  • kind: amounts, percentages and percentage points are separate; a bare source number is
    never taken as a percentage;
  • sign: a loss or a decline in the answer needs a negative source (or a source whose sign is
    unknown), and vice versa;
  • context: when the answer ties a figure to a company, a fiscal year or a line item
    ("Apple's FY2024 net sales"), the source value must belong to that company, year column and
    kind of line item. When the answer doesn't say, nothing is assumed;
  • precision: tolerance follows the answer's precision ("$391.0 billion" matches anything that
    rounds to it), and an amount too coarse to check (a tolerance over 5 %, e.g. "$0.4 trillion")
    is never verified.
"""

from __future__ import annotations

import contextlib
import copy
import math
import re
from dataclasses import asdict, dataclass, field

from app.retrieval.calculator import compute

SCALES = {
    "thousand": 1e3, "k": 1e3,
    "million": 1e6, "mn": 1e6, "mm": 1e6, "m": 1e6,
    "billion": 1e9, "bn": 1e9, "b": 1e9,
    "trillion": 1e12, "tn": 1e12, "t": 1e12,
}  # fmt: skip

PERCENT_OPS = {"percent_change", "percentage", "margin", "cagr"}
# Units an unlabelled filing table may be in, when its header names none.
UNKNOWN_TABLE_SCALES = (1.0, 1e3, 1e6)
MAX_RELATIVE_TOLERANCE = 0.05

_NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
FIGURE_RE = re.compile(
    rf"""
    (?:
      (?P<minus>(?<![\w\[.,/\-])[-−])         # "-12.4%", "−$2.7 billion" (not "2023-24")
      | (?<![\w\[\-.,/])                      # not inside a token: FY2024, Q4, [1], 10-K, 1.5, 3/4
    )
    (?P<dollar>\$\s?)?
    (?P<num>{_NUM})
    (?P<scale>\s?(?:thousand|million|billion|trillion|bn|mn|mm|tn|[kmbt])\b)?
    (?P<pct>\s?(?:%|percentage\ points?\b|percent\b|pp\b|bps\b|basis\ points?\b))?
    """,
    re.IGNORECASE | re.VERBOSE,
)


@dataclass
class Figure:
    text: str
    kind: str  # "amount" | "percent" | "pp" (percentage points)
    value: float  # absolute value; amounts in units, percents in percent
    tolerance: float
    status: str = "unverified"  # verified | computed | given | unverified
    source: str | None = None  # chunk_id or "compute:<n>"
    sign: int = field(default=0, repr=False)  # -1 loss/decline, +1 gain/increase, 0 not stated
    start: int = field(default=0, repr=False)
    end: int = field(default=0, repr=False)
    scaled: bool = field(default=False, repr=False)  # a scale word was written ("million")

    def to_dict(self) -> dict:
        d = asdict(self)
        for k in ("sign", "start", "end", "scaled"):
            d.pop(k)
        return d


def _decimals(num: str) -> int:
    return len(num.split(".")[1]) if "." in num else 0


# ── sign cues ───────────────────────────────────────────────────────────────

_NEG_WORDS = (
    r"loss|losses|lost|fell|fall|falling|declined?|declining|decreased?|decreasing|down|drop|"
    r"dropped|negative|deficit|shrank|contracted|lower|reduction|reduced"
)
_POS_WORDS = r"rose|rise|rising|grew|growth|increased?|increasing|up|gained?|climbed|jumped|higher"
_FILLER = (
    r"by|of|a|an|the|net|operating|about|approximately|roughly|nearly|around|almost|some|"
    r"was|were|is|are|totaled|totalled|totaling|amounted|to\s+a|at|just|over|under|~|≈"
)
_NEG_BEFORE = re.compile(rf"\b(?:{_NEG_WORDS})\b(?:\s+(?:{_FILLER})\b)*\s*[~≈]?\s*$", re.I)
_POS_BEFORE = re.compile(rf"\b(?:{_POS_WORDS})\b(?:\s+(?:{_FILLER})\b)*\s*[~≈]?\s*$", re.I)
_NEG_AFTER = re.compile(rf"^\s*(?:(?:net|operating)\s+)?(?:{_NEG_WORDS})\b", re.I)
_POS_AFTER = re.compile(rf"^\s*(?:(?:net|operating)\s+)?(?:{_POS_WORDS})\b", re.I)


def _sign_cue(before: str, after: str) -> int:
    before = before[-60:]
    if _NEG_BEFORE.search(before) or _NEG_AFTER.match(after):
        return -1
    if _POS_BEFORE.search(before) or _POS_AFTER.match(after):
        return 1
    return 0


# ── extraction ──────────────────────────────────────────────────────────────


def _extract(text: str) -> tuple[str, list[Figure]]:
    # drop [1][2] citation markers; no gap, so "$96,995[2] million" keeps its unit
    text = re.sub(r"\[\d+(?:\]\[\d+)*\]", "", text)
    figures: list[Figure] = []
    for m in FIGURE_RE.finditer(text):
        num = m.group("num")
        if re.match(r"[A-Za-z]", text[m.end() : m.end() + 1]):
            continue  # glued to letters: "10x", "3rd", "2024E"
        dollar, scale_s, pct = m.group("dollar"), m.group("scale"), m.group("pct")
        has_comma, has_dot = "," in num, "." in num
        if not (dollar or scale_s or pct or has_comma or has_dot):
            continue  # bare integer: a year, a count, a list number
        raw = float(num.replace(",", ""))
        step = 10.0 ** -_decimals(num)
        sign = -1 if m.group("minus") else _sign_cue(text[: m.start()], text[m.end() :])
        if pct:
            unit = re.sub(r"\s+", " ", pct.strip().lower())
            kind = "percent"
            if unit in ("bps", "basis point", "basis points"):
                raw, step, kind = raw / 100, step / 100, "pp"
            elif unit in ("pp", "percentage point", "percentage points"):
                kind = "pp"
            tol = max(step / 2, 0.005) * 1.01
            figures.append(
                Figure(m.group(0).strip(), kind, raw, tol, sign=sign, start=m.start(), end=m.end())
            )
            continue
        scale = 1.0
        if scale_s:
            key = scale_s.strip().lower()
            # single letters only count as scales right after a number ("$3.9B", "391M")
            if len(key) == 1 and scale_s != scale_s.strip():
                key = ""
            scale = SCALES.get(key, 1.0)
        elif not dollar and has_dot and not has_comma and raw < 100:
            continue  # "3.5" with no unit: likely a ratio/multiple, verified via compute if at all
        figures.append(
            Figure(
                m.group(0).strip(),
                "amount",
                raw * scale,
                step * scale / 2 * 1.01,
                sign=sign,
                start=m.start(),
                end=m.end(),
                scaled=scale != 1.0,
            )
        )
    return text, figures


def extract_figures(text: str) -> list[Figure]:
    """Financial figures in prose. Years, citation markers and bare small counts are skipped."""
    return _extract(text)[1]


# ── line items ──────────────────────────────────────────────────────────────

METRIC_TERMS: dict[str, tuple[str, ...]] = {
    "revenue": ("revenue", "revenues", "net revenue", "net revenues", "total revenue",
                "total revenues", "net sales", "total net sales", "sales", "turnover", "top line"),
    "cost": ("cost of revenue", "cost of revenues", "cost of sales", "total cost of sales",
             "cost of goods sold", "cogs"),
    "gross": ("gross profit", "gross margin"),
    "rd": ("research and development", "research & development", "r&d"),
    "sga": ("selling, general and administrative", "selling general and administrative",
            "sg&a", "general and administrative"),
    "opex": ("operating expenses", "total operating expenses"),
    "opinc": ("operating income", "operating profit", "income from operations",
              "operating loss", "loss from operations"),
    "netinc": ("net income", "net earnings", "net profit", "net loss", "earnings",
               "net income (loss)", "profit"),
    "pretax": ("income before income taxes", "income before provision for income taxes",
               "pre-tax income", "pretax income"),
    "tax": ("income taxes", "provision for income taxes", "income tax expense", "tax expense"),
    "eps": ("earnings per share", "eps", "per share", "per diluted share"),
    "shares": ("shares outstanding", "weighted-average shares", "diluted shares", "shares"),
    "ocf": ("operating cash flow", "cash from operations", "operating activities",
            "cash provided by operating activities", "cash generated by operating activities"),
    "capex": ("capital expenditures", "capital expenditure", "capex",
              "purchases of property and equipment", "property and equipment"),
    "fcf": ("free cash flow",),
    "cash": ("cash and cash equivalents", "cash", "cash equivalents"),
    "assets": ("total assets", "assets"),
    "liabilities": ("total liabilities", "liabilities"),
    "equity": ("stockholders' equity", "shareholders' equity", "stockholders’ equity",
               "shareholders’ equity", "total equity"),
    "debt": ("long-term debt", "term debt", "debt", "borrowings"),
    "dividends": ("dividends", "dividend"),
    "buybacks": ("repurchases", "repurchased", "buybacks", "share repurchases"),
}  # fmt: skip
_TERMS = sorted(((t, g) for g, ts in METRIC_TERMS.items() for t in ts), key=lambda x: -len(x[0]))
_TERM_RE = re.compile(
    r"(?<![\w&])(" + "|".join(re.escape(t) for t, _ in _TERMS) + r")(?![\w&])", re.I
)
_GROUP_OF = {t.lower(): g for t, g in _TERMS}
_PER_SHARE = re.compile(r"per (?:diluted |basic )?share|\beps\b", re.I)


def metric_of(label: str) -> str | None:
    """Line-item group of a row label: its longest known term."""
    found = [m.group(1).lower() for m in _TERM_RE.finditer(label)]
    if not found:
        return None
    return _GROUP_OF[max(found, key=len)]


_HEADS_FIGURE = re.compile(r"\s*(?:of|was|were|at|totaling|totalling)?\s*[-−]?\$?\s?\d", re.I)


def _closest_metric(segment: str, after: str) -> str | None:
    # "$X in revenue", "$X of R&D" (not "$X on revenue of $Y": revenue belongs to $Y; QA-D-03)
    m = re.match(r"^\s*(?:in|of|for)\s+(?:the\s+|its\s+|their\s+)?", after, re.I)
    if m:
        t = _TERM_RE.match(after, m.end())
        if t and not _HEADS_FIGURE.match(after, t.end()):
            return _GROUP_OF[t.group(1).lower()]
    hits = list(_TERM_RE.finditer(segment))
    return _GROUP_OF[hits[-1].group(1).lower()] if hits else None


# ── companies and years ─────────────────────────────────────────────────────

_SUFFIX = re.compile(
    r"\b(inc|corp|corporation|co|company|ltd|plc|holdings|group|platforms|class [a-c])\b"
)


def _company_core(name: str) -> str:
    base = re.sub(r"\.com\b", "", name.lower())
    base = re.sub(r"\([^)]*\)", " ", base)
    base = re.sub(r"[.,]", "", base)
    return " ".join(_SUFFIX.sub("", base).split())


def _chunk_company(c: dict) -> tuple[str | None, str | None]:
    """(company key, ticker) of a source: from its fields, else from the chunk's header line."""
    name, ticker = c.get("company") or "", c.get("ticker") or ""
    if not name:
        first = (c.get("text") or "").split("\n", 1)[0]
        if " · 10-K" in first or "SEC XBRL" in first or " · 10-Q" in first:
            name = first.split(" · ", 1)[0]
            t = re.search(r"\(([A-Z][A-Z.\-]{0,5})\)", name)
            ticker = ticker or (t.group(1) if t else "")
    core = _company_core(name) if name else ""
    return (core or None), (ticker or None)


def _aliases(core: str, ticker: str | None) -> set[str]:
    from app.retrieval.companies import EXTRA_ALIASES

    out = {core, core.split()[0]} if core else set()
    if ticker:
        out.update(EXTRA_ALIASES.get(ticker, ()))
    return {a for a in out if len(a) >= 3}


_YEAR_RE = re.compile(
    r"\b(?:FY\s?'?(\d{2})\b|(?:FY\s?|fiscal(?:\s+year)?\s+)?((?:19|20)\d{2})\b)", re.I
)
_ATTACHED_YEAR = re.compile(
    r"^\s*\)?,?\s*(?:\(|\bin\b|\bfor\b|\bduring\b|\bof\b)?\s*(?:the\s+)?"
    r"(?:(?:fiscal\s+)?year\s+ended\s+[A-Z][a-z]+\.?\s+\d{1,2},?\s+)?"  # "year ended Jan 29, 2023"
    r"(?:(?:fiscal(?:\s+year)?\s+|FY\s?)?((?:19|20)\d{2})\b|FY\s?'?(\d{2})\b)",
    re.I,
)
_YEAR_LIST = re.compile(r"(?:\s*,?\s*(?:and\s+)?(?:fiscal\s+|FY\s?)?(?:19|20)\d{2}\b)+", re.I)
_COMPARE = re.compile(
    r"\b(?:from|compared|versus|vs\.?|prior|previous|earlier|last year|a year ago|up from|"
    r"down from)\b",
    re.I,
)


def _year(m: re.Match[str]) -> int:
    short, full = m.group(1), m.group(2)
    return 2000 + int(short) if short else int(full)


def _year_of(m: re.Match[str]) -> int:
    full, short = m.group(1), m.group(2)
    return int(full) if full else 2000 + int(short)


def _years_in(text: str) -> set[int]:
    return {_year(m) for m in _YEAR_RE.finditer(text)}


def _sentence_start(text: str, pos: int) -> int:
    cut = max(text.rfind(". ", 0, pos), text.rfind("! ", 0, pos), text.rfind("? ", 0, pos),
              text.rfind("\n", 0, pos))  # fmt: skip
    return cut + 1 if cut >= 0 else 0


@dataclass
class _Context:
    companies: set[str] = field(default_factory=set)
    years: set[int] = field(default_factory=set)
    metric: str | None = None
    unit: float | None = None  # "(in millions)" stated in the figure's sentence or table


_STATED_UNIT = re.compile(
    r"\bin (thousands|millions|billions)\b|\(\$?\s?(thousands|millions|billions|M|B|K)\)|"
    r"\$(M|B|K)\b|\b(?:USD|US\$) ?(millions|billions|thousands)\b",
    re.I,
)
_UNIT_WORD = {"thousands": 1e3, "k": 1e3, "millions": 1e6, "m": 1e6, "billions": 1e9, "b": 1e9}


def _unit_elsewhere(text: str, fig: Figure) -> float | None:
    """The same digits written with a unit elsewhere in the answer ("$6,741 million … Operating
    income | 6,741 |"): the reader has been told the unit."""
    num = re.search(_NUM, fig.text)
    if not num or "," not in num.group(0):
        return None
    m = re.search(
        rf"(?<![\d,.]){re.escape(num.group(0))}\s?(thousand|million|billion)\b", text, re.I
    )
    return SCALES[m.group(1).lower()] if m else None


def _stated_unit(text: str, pos: int) -> float | None:
    """A unit the answer states for the figure at `pos`: in its sentence, or for a markdown
    table cell, in the table's header rows or the line just above the table."""
    line_start = text.rfind("\n", 0, pos) + 1
    line_end = text.find("\n", pos)
    line = text[line_start : line_end if line_end >= 0 else len(text)]
    if line.lstrip().startswith("|"):
        lines = text[:line_start].split("\n")[:-1]
        scope = [line]
        while lines and lines[-1].lstrip().startswith("|"):
            scope.append(lines.pop())
        while lines and not lines[-1].strip():
            lines.pop()
        if lines:
            scope.append(lines[-1])  # the caption above the table
        where = "\n".join(scope)
    else:
        end = min((i for i in (text.find(". ", pos), text.find("\n", pos)) if i >= 0),
                  default=len(text))  # fmt: skip
        where = text[_sentence_start(text, pos) : end]
    m = _STATED_UNIT.search(where)
    if not m:
        return None
    word = next(g for g in m.groups() if g)
    return _UNIT_WORD[word.lower()]


def _contexts(text: str, figures: list[Figure], alias_of: dict[str, str]) -> list[_Context]:
    """What each answer figure is about, where the answer says so."""
    alias_re = (
        re.compile(
            r"(?<!\w)(" + "|".join(re.escape(a) for a in sorted(alias_of, key=len, reverse=True))
            + r")(?!\w)",
            re.I,
        )
        if alias_of
        else None
    )  # fmt: skip

    def companies_in(s: str) -> set[str]:
        if not alias_re:
            return set()
        return {alias_of[m.group(1).lower()] for m in alias_re.finditer(s)}

    # Phrases attached right after a figure ("$X in FY2023", "$Y for Microsoft's year") belong
    # to that figure. They are masked out of the text the *next* figure reads its clause from,
    # so "from $27,195 million in FY2023 to $29,510 million" doesn't give $29,510 FY2023 (QA-D-03).
    chars = list(text)
    attached_company: list[set[str]] = []
    for f in figures:
        after = text[f.end : f.end + 60]
        own: set[str] = set()
        y = _ATTACHED_YEAR.match(after)
        cut = y.end() if y else 0
        lead = re.match(r"^\s*(?:\(|,?\s*(?:for|at|by)\s+)(?:the\s+)?", after[cut:], re.I)
        if lead and alias_re:
            a = alias_re.match(after, cut + lead.end())
            if a:
                own = {alias_of[a.group(1).lower()]}
                cut = a.end()
        attached_company.append(own)
        for i in range(f.end, min(f.end + cut, len(chars))):
            chars[i] = " "
    masked = "".join(chars)

    out: list[_Context] = []
    prev_end = 0
    for f, own_company in zip(figures, attached_company, strict=True):
        s0 = _sentence_start(text, f.start)
        seg_start = max(s0, prev_end)
        segment, sentence_before = masked[seg_start : f.start], masked[s0 : f.start]
        after = text[f.end : f.end + 40]
        ctx = _Context()

        # company: attached after the figure ("$29,510 million for Microsoft"), else named in
        # this clause, else in this sentence, else in the last sentence that named one
        # ("Apple's revenue was … . Its net income was …")
        ctx.companies = own_company or companies_in(segment) or companies_in(sentence_before)
        if not ctx.companies and alias_re:
            earlier = list(alias_re.finditer(text, 0, s0))
            if earlier:
                ctx.companies = companies_in(text[_sentence_start(text, earlier[-1].start()) : s0])

        # fiscal year: attached to the figure, else in this clause, else in this sentence
        # (unless the clause is a comparison: "up 2% from $383.3 billion")
        attached = _ATTACHED_YEAR.match(after)
        compare = list(_COMPARE.finditer(segment))
        # "54.1% for the year ended January 28, 2024, compared with 15.6% …": a year before
        # "compared with" belongs to the earlier figure
        own_clause = segment[compare[-1].end() :] if compare else segment
        if attached:
            ctx.years = {_year_of(attached)}
            listed = _YEAR_LIST.match(after, attached.end())
            if listed:  # "… | 26,251 for 2024, 2023 and 2022" (respectively)
                ctx.years |= _years_in(listed.group(0))
        elif _years_in(own_clause):
            ctx.years = _years_in(own_clause)
        elif not compare:
            ctx.years = _years_in(sentence_before)

        if f.kind == "amount":
            ctx.metric = _closest_metric(segment, after)
            if not f.scaled:
                ctx.unit = _stated_unit(text, f.start) or _unit_elsewhere(text, f)
        out.append(ctx)
        prev_end = f.end
    return out


# ── sources ─────────────────────────────────────────────────────────────────


@dataclass
class _Value:
    raw: float  # signed number as printed
    kind: str  # amount | percent | pp
    scales: tuple[float, ...]
    sign_known: bool
    chunk_id: str
    company: str | None = None
    year: int | None = None
    metric: str | None = None
    label: str = ""


_CELL_NUM = re.compile(
    rf"(?P<neg>[-−(])?\s*\$?\s*(?P<num>{_NUM})\s*(?P<scale>thousand|million|billion|trillion)?"
    r"\s*\)?\s*(?P<pct>%)?",  # "(8)%" is a negative percentage
    re.I,
)
_UNIT_HINT = re.compile(r"\bin (thousands|millions|billions)\b", re.I)
_SOURCE_PROSE = re.compile(
    rf"(?<![\w.,/])(?P<neg>[-−])?(?P<dollar>\$\s?)?(?P<num>{_NUM})"
    r"(?P<scale>\s?(?:thousand|million|billion|trillion)\b)?"
    r"(?P<pct>\s?(?:%|percent\b|percentage points?\b|basis points?\b|bps\b|pp\b))?",
    re.I,
)
_UNIT_SCALE = {"thousands": 1e3, "millions": 1e6, "billions": 1e9}


_DATA_CELL = re.compile(
    rf"[-−(]?\s*\$?\s*\(?(?:{_NUM})\s*(?:(?:thousand|million|billion|trillion)\b[a-z ]*)?"
    r"\)?\s*%?|—|-",
    re.I,
)


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _column_year(cell: str) -> int | None:
    m = re.search(r"FY\s?((?:19|20)\d{2})", cell) or re.search(r"\b((?:19|20)\d{2})\b", cell)
    return int(m.group(1)) if m else None


def _table_values(
    rows: list[list[str]], c: dict, unit: float | None, xbrl: bool, company: str | None
) -> list[_Value]:
    def year_like(x: str) -> bool:  # "2024", "September 28, 2024", "FY2024 (ended 2024-09-28)"
        return _column_year(x) is not None and not re.search(r"\d,\d{3}|\$|%", x)

    def is_data(r: list[str]) -> bool:  # "Year Ended December 31," is a header, not data
        return any(_DATA_CELL.fullmatch(x.strip()) and not year_like(x) for x in r[1:])

    first = next((i for i, r in enumerate(rows) if is_data(r)), len(rows))
    col_year: dict[int, int] = {}
    pct_col: set[int] = set()
    for r in rows[:first]:
        for i, cell in enumerate(r):
            if (y := _column_year(cell)) is not None:
                col_year[i] = y
            if "%" in cell or "percent" in cell.lower():
                pct_col.add(i)
    # A "% of revenue" table prints % only on its first and last rows ("Revenue | 100.0% |").
    pct_table = first < len(rows) and any(
        re.fullmatch(r"100(?:\.0+)?\s?%", x.strip()) for x in rows[first][1:]
    )
    pct_section = False  # rows under "Percent of Net Sales:" / "Year-over-year Growth:"
    # An empty spacer column in the header ("|  |  | 2025 | 2024 |" over "| UCAN | $19,957 | …")
    # shifts the years one column right of the values they head.
    data_cols = sorted(
        i for r in rows[first:] for i, x in enumerate(r[1:], start=1)
        if _DATA_CELL.fullmatch(x.strip()) and x.strip() not in ("—", "-")
    )  # fmt: skip
    if col_year and data_cols and data_cols[0] < min(col_year):
        shift = min(col_year) - data_cols[0]
        col_year = {i - shift: y for i, y in col_year.items()}
    values: list[_Value] = []
    for r in rows[first:]:
        label = r[0]
        if label.rstrip().endswith(":") and not any(x.strip() for x in r[1:]):
            pct_section = bool(re.search(r"percent|percentage|%|growth", label, re.I))
            continue
        metric = metric_of(label)
        per_share_label = bool(_PER_SHARE.search(label)) and not re.search(
            r"used in|computing|weighted|shares outstanding", label, re.I
        )
        if per_share_label:
            metric = "eps"  # "Diluted net income per share" is EPS, not net income
        pct_row = "%" in label or "percent" in label.lower()
        label_neg = bool(re.search(r"\b(loss|losses|deficit|decrease)\b", label, re.I))
        for i, cell in enumerate(r[1:], start=1):
            if not cell or year_like(cell):
                continue
            m = _CELL_NUM.search(cell)
            if not m:
                continue
            raw = float(m.group("num").replace(",", ""))
            neg = bool(m.group("neg")) or cell.strip().startswith(("(", "-", "−", "$(", "$ ("))
            raw = -raw if neg else raw
            year = col_year.get(i)
            # "$7,130" in a "… per share" row is a share count or income in the table unit
            per_share = per_share_label and ("." in m.group("num") or abs(raw) < 1000)
            scales: tuple[float, ...]
            in_pct = (pct_table or pct_section) and "$" not in cell
            if m.group("pct") or i in pct_col or pct_row or in_pct:
                kind, scales = "percent", (1.0,)
            else:
                kind = "amount"
                if m.group("scale"):
                    scales = (SCALES[m.group("scale").lower()],)
                elif per_share or xbrl:
                    scales = (1.0,)
                elif unit:
                    scales = (unit,)
                elif "," not in m.group("num") and "." not in m.group("num") and abs(raw) < 1000:
                    scales = (1.0,)
                else:
                    scales = UNKNOWN_TABLE_SCALES
            values.append(
                _Value(raw, kind, scales, neg or not label_neg, c["chunk_id"], company, year,
                       metric, label)
            )  # fmt: skip
    return values


def _prose_values(text: str, c: dict, company: str | None) -> list[_Value]:
    values: list[_Value] = []
    for m in _SOURCE_PROSE.finditer(text):
        num = m.group("num")
        if re.match(r"[A-Za-z]", text[m.end() : m.end() + 1]):
            continue
        raw = float(num.replace(",", ""))
        dollar, scale_s, pct = m.group("dollar"), m.group("scale"), m.group("pct")
        explicit_neg = bool(m.group("neg")) or text[max(0, m.start() - 1) : m.start()] == "("
        cue = -1 if explicit_neg else _sign_cue(text[: m.start()], text[m.end() :])
        signed = -raw if cue < 0 else raw
        known = cue != 0 or explicit_neg
        attached = _ATTACHED_YEAR.match(text[m.end() : m.end() + 40])
        year = _year_of(attached) if attached else None
        if pct:
            unit = re.sub(r"\s+", " ", pct.strip().lower())
            if unit in ("bps", "basis point", "basis points"):
                values.append(
                    _Value(signed / 100, "pp", (1.0,), known, c["chunk_id"], company, year)
                )
            elif unit in ("pp", "percentage point", "percentage points"):
                values.append(_Value(signed, "pp", (1.0,), known, c["chunk_id"], company, year))
            else:
                values.append(
                    _Value(signed, "percent", (1.0,), known, c["chunk_id"], company, year)
                )
            continue
        if scale_s:
            scales: tuple[float, ...] = (SCALES[scale_s.strip().lower()],)
        elif dollar or "," in num:
            scales = (1.0,)
        else:
            continue  # bare "2024", "Note 12", "3.5": not an amount or a percent
        values.append(_Value(signed, "amount", scales, known, c["chunk_id"], company, year))
    return values


def source_values(c: dict) -> list[_Value]:
    text = c.get("text") or ""
    company, _ = _chunk_company(c)
    lines = text.split("\n")
    xbrl = c.get("chunk_type") == "xbrl" or "SEC XBRL" in lines[0]
    prose_lines = [ln for ln in lines if not ln.lstrip().startswith("|")]
    hint = _UNIT_HINT.search("\n".join(prose_lines[:3]))
    unit = _UNIT_SCALE[hint.group(1).lower()] if hint else None
    rows = [
        _cells(ln) for ln in lines
        if ln.lstrip().startswith("|") and not re.fullmatch(r"[\s|:\-]+", ln)
    ]  # fmt: skip
    values = _table_values(rows, c, unit, xbrl, company) if rows else []
    # The first line of a filing chunk is its context header (company · form · section).
    body = prose_lines[1:] if (" · " in prose_lines[0] if prose_lines else False) else prose_lines
    values += _prose_values("\n".join(body), c, company)
    return values


# ── matching ────────────────────────────────────────────────────────────────

_LEVEL_METRICS = {"revenue", "gross", "opinc", "netinc", "pretax"}


def _sign_ok(fig: Figure, value: float, sign_known: bool, metric: str | None) -> bool:
    if not sign_known or value == 0:
        return True
    if fig.sign:
        return (value > 0) == (fig.sign > 0)
    # Unsigned wording ("net income was $2.7 billion") can't verify a loss; for cash outflows
    # and similar rows printed in parentheses, unsigned wording is normal.
    return value > 0 or metric not in _LEVEL_METRICS


def _value_matches(fig: Figure, v: _Value, ctx: _Context) -> bool:
    if v.kind != fig.kind:
        return False
    if ctx.companies and v.company and v.company not in ctx.companies:
        return False
    if ctx.years and v.year is not None and v.year not in ctx.years:
        return False
    if fig.kind == "amount" and ctx.metric and v.metric and ctx.metric != v.metric:
        return False
    for s in v.scales:
        value = v.raw * s
        tol = max(fig.tolerance, abs(value) * 1e-6)
        if abs(abs(value) - fig.value) <= tol and _sign_ok(fig, value, v.sign_known, v.metric):
            return True
    # The answer quoted a table cell as printed ("$93,736") and states the table's unit nearby
    # ("in millions", a "($M)" header): read the figure in that unit (QA-D-02). Without a stated
    # unit, "$391,035" means dollars and stays unverified (QA-C-01).
    return (
        fig.kind == "amount"
        and not fig.scaled
        and ctx.unit is not None
        and ctx.unit in v.scales
        and abs(abs(v.raw) - fig.value) <= fig.tolerance
        and _sign_ok(fig, v.raw, v.sign_known, v.metric)
    )


def _exact_match(fig: Figure, v: _Value, ctx: _Context) -> bool:
    """A figure too coarse for a tolerance match still verifies when a source states exactly
    that amount ("$1 billion termination fee", "$9 per month"), in the same context."""
    if v.kind != "amount" or not _value_matches(fig, v, ctx):
        return False
    return any(abs(abs(v.raw * s) - fig.value) <= fig.value * 1e-9 for s in v.scales)


def _too_coarse(fig: Figure) -> bool:
    return (
        fig.kind == "amount"
        and fig.value > 0
        and fig.tolerance / fig.value > MAX_RELATIVE_TOLERANCE
    )


@dataclass
class _Computed:
    index: int
    amounts: list[float]
    percents: list[float]
    pps: list[float]
    drift: float = 0.0  # |result − result from the precise source values|, in result units


def _computed_values(computations: list[dict]) -> list[_Computed]:
    out = []
    for i, comp in enumerate(computations):
        result = comp.get("result")
        if isinstance(result, dict):
            result = result.get("value")
        if result is None:
            continue
        result = float(result)
        op = comp.get("operation")
        scales = [float(x) for x in comp.get("scales") or [comp.get("scale") or 1.0]]
        amounts: list[float] = []
        percents: list[float] = []
        pps: list[float] = []
        if op in PERCENT_OPS:
            percents.append(result)
        elif op == "ratio":
            percents.append(result * 100)  # "1.05x" may be phrased as "105%"
        elif op == "difference" and comp.get("inputs_kind") == "percent":
            pps.append(result)  # 46.2 % − 44.1 % = 2.1 percentage points
        else:
            amounts.extend(result * sc for sc in scales)
        drift = 0.0
        precise = comp.get("precise_result")
        if isinstance(precise, dict):
            precise = precise.get("value")
        if precise is not None:
            drift = abs(float(precise) - result) * (100 if op == "ratio" else 1)
        out.append(_Computed(i, amounts, percents, pps, drift))
    return out


def _computed_match(fig: Figure, comp: _Computed) -> bool:
    candidates = {"amount": comp.amounts, "percent": comp.percents, "pp": comp.pps}[fig.kind]
    if fig.kind != "amount" and comp.drift > fig.tolerance:
        return False  # computed from rounded inputs; the precise result differs
    for value in candidates:
        tol = max(fig.tolerance, abs(value) * 1e-6)
        if abs(abs(value) - fig.value) <= tol and (
            not fig.sign or value == 0 or (value > 0) == (fig.sign > 0)
        ):
            return True
    return False


def _given(fig: Figure, question: str) -> bool:
    for q in extract_figures(question):
        if q.kind == fig.kind and abs(q.value - fig.value) <= max(fig.tolerance, q.tolerance):
            return True
    return False


def verify_answer(
    answer: str,
    chunks: list[dict],
    computations: list[dict],
    question: str = "",
) -> dict:
    """
    Classify every figure in `answer`. `chunks` are dicts with chunk_id + text (and, from
    retrieval, company/ticker/chunk_type); `computations` are compute-tool records (inputs +
    result), ideally passed through `verify_computations` first so amounts get their scale.
    """
    text, figures = _extract(answer)
    values = [v for c in chunks for v in source_values(c)]

    alias_of: dict[str, str] = {}
    for c in chunks:
        core, ticker = _chunk_company(c)
        if core:
            for a in _aliases(core, ticker):
                alias_of.setdefault(a.lower(), core)
    contexts = _contexts(text, figures, alias_of)
    if any("scale" not in c for c in computations):
        computations = verify_computations(copy.deepcopy(computations), chunks)
    computed = _computed_values(computations)

    for fig, ctx in zip(figures, contexts, strict=True):
        if _too_coarse(fig):
            exact = next((v for v in values if _exact_match(fig, v, ctx)), None)
            if exact:
                fig.status, fig.source = "verified", exact.chunk_id
            elif question and _given(fig, question):
                fig.status = "given"
            continue
        hit = next((v for v in values if _value_matches(fig, v, ctx)), None)
        if hit:
            fig.status, fig.source = "verified", hit.chunk_id
            continue
        comp = next((c for c in computed if _computed_match(fig, c)), None)
        if comp:
            fig.status, fig.source = "computed", f"compute:{comp.index}"
        elif question and _given(fig, question):
            fig.status = "given"

    total = len(figures)
    ok = sum(f.status in ("verified", "computed", "given") for f in figures)
    # A figure copied from the question is neither support nor a failure: an answer that only
    # repeats the user's premise earns no badge (QA-D-11).
    checked = sum(f.status != "given" for f in figures)
    supported = sum(f.status in ("verified", "computed") for f in figures)
    if checked == 0:
        status = "no_figures"
    elif supported == checked:
        status = "verified"
    elif supported == 0:
        status = "unverified"
    else:
        status = "partial"
    return {
        "status": status,
        "total": total,
        "verified": sum(f.status == "verified" for f in figures),
        "computed": sum(f.status == "computed" for f in figures),
        "unverified": total - ok,
        "figures": [f.to_dict() for f in figures],
    }


def _input_decimals(value: float | int | str) -> int:
    text = f"{float(value):.10f}".rstrip("0")
    return len(text.split(".")[1]) if "." in text else 0


def verify_computations(computations: list[dict], chunks: list[dict]) -> list[dict]:
    """
    Trace each compute input to a source (catches invented operands) and record the unit the
    inputs were given in (`scale`: 1e6 when the model passed figures from a table in millions),
    so the result is read at that scale, never at an arbitrary one.
    """
    values = [v for c in chunks for v in source_values(c)]
    candidate_scales = (1.0, 1e3, 1e6, 1e9)
    for n, comp in enumerate(computations):
        all_inputs = comp.get("inputs", [])
        # a CAGR's last operand is a number of years, not a reported figure
        counts = all_inputs[2:] if comp.get("operation") == "cagr" else []
        for inp in counts:
            inp["source"] = "count"
        inputs = all_inputs[: len(all_inputs) - len(counts)]
        best: tuple[int, float, str, list[tuple[str, float] | None]] = (-1, 1.0, "amount", [])
        tied: list[float] = []
        for kind in ("amount", "percent"):
            for s in candidate_scales if kind == "amount" else (1.0,):
                sources: list[tuple[str, float] | None] = []
                for inp in inputs:
                    x = float(inp["value"]) * s
                    # half a unit of the input's last digit: 0.39 stands for 0.385–0.395
                    tol = 0.5 * 10.0 ** -_input_decimals(inp["value"]) * s * (1 + 1e-9)
                    hit = next(
                        (
                            (v.chunk_id, abs(v.raw * vs) / s)
                            for v in values
                            if v.kind == kind
                            for vs in v.scales
                            if abs(abs(v.raw * vs) - abs(x)) <= max(tol, abs(x) * 1e-9)
                        ),
                        None,
                    )
                    sources.append(hit)
                found = sum(h is not None for h in sources)
                if found > best[0]:
                    best, tied = (found, s, kind, sources), [s]
                elif found == best[0] and found > 0 and kind == best[2]:
                    tied.append(s)  # unlabelled table: the unit is ambiguous
        found, scale, kind, sources = best
        for inp, src in zip(inputs, sources or [None] * len(inputs), strict=False):
            inp["source"] = src[0] if src else None
        # An input rounded from a more precise source ($0.39 for 0.385) can move the result a
        # long way (EPS growth 654 % vs 663.6 %; QA-D-01): keep the result from the source values.
        precise = [
            {**inp, "value": math.copysign(src[1], float(inp["value"]))} if src else inp
            for inp, src in zip(inputs, sources or [None] * len(inputs), strict=False)
        ]
        if any(p["value"] != inp["value"] for p, inp in zip(precise, inputs, strict=True)):
            with contextlib.suppress(ValueError, KeyError, TypeError):
                comp["precise_result"] = compute(comp.get("operation", ""), precise + counts)
        comp["scale"] = scale if found > 0 and kind == "amount" else 1.0
        comp["scales"] = tied if found > 0 and kind == "amount" else [1.0]
        comp["inputs_kind"] = kind if found > 0 else "amount"
        # Inputs that are earlier percentage results ("42.18 % − 34.66 %" after two margin
        # calls) make this a difference of percentages, i.e. percentage points.
        chained = [_earlier_percent(inp, computations[:n]) for inp in inputs]
        if (
            inputs
            and all(
                c is not None or inp.get("source") for c, inp in zip(chained, inputs, strict=True)
            )
            and any(c is not None for c in chained)
        ):
            for inp, c in zip(inputs, chained, strict=True):
                if c is not None and not inp.get("source"):
                    inp["source"] = f"compute:{c}"
            if all(c is not None for c in chained):
                comp["inputs_kind"] = "percent"
        comp["inputs_verified"] = bool(inputs) and all(i.get("source") for i in all_inputs)
    return computations


def _earlier_percent(inp: dict, earlier: list[dict]) -> int | None:
    """Index of an earlier percentage-valued computation whose result is this input."""
    x = float(inp["value"])
    for i, comp in enumerate(earlier):
        result = comp.get("result")
        if (
            comp.get("operation") in PERCENT_OPS
            and isinstance(result, int | float)
            and abs(float(result) - x) <= 0.005 + 1e-9
        ):
            return i
    return None
