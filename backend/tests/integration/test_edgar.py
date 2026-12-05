"""EDGAR parsing on real filings (uses the on-disk download cache; network on first run)."""

import os

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def apple_blocks():
    from app.core.config import settings
    from app.edgar import filings, lookup
    from app.edgar.client import EdgarClient, set_client
    from app.edgar.parser import parse_filing

    ua = settings.sec_user_agent or os.environ.get("SEC_USER_AGENT")
    if not ua:
        pytest.skip("SEC_USER_AGENT not set")
    set_client(EdgarClient(user_agent=ua))
    reg = lookup.find("AAPL")
    f = next(f for f in filings.annual_reports(reg.cik, 5) if f.period_end.year == 2024)
    from app.edgar.client import get_client

    yield parse_filing(get_client().get_bytes(f.url))
    set_client(None)


def test_items_detected_in_order(apple_blocks):
    items = list(dict.fromkeys(b.item for b in apple_blocks if b.item))
    for needed in ("1", "1A", "7", "7A", "8", "9A"):
        assert needed in items
    assert items.index("1") < items.index("7") < items.index("8")


def test_income_statement_table(apple_blocks):
    ops = [b for b in apple_blocks if b.kind == "table" and "OPERATIONS" in b.table_title.upper()]
    assert ops and ops[0].item == "8" and ops[0].unit == "in millions"
    assert "| Total net sales | 391,035 | 383,285 | 394,328 |" in ops[0].text


def test_chunks_carry_context_header(apple_blocks):
    from app.edgar.chunker import chunk_blocks, n_tokens

    chunks = chunk_blocks(apple_blocks, company="Apple Inc.", fiscal_year=2024)
    assert all(c.text.startswith("Apple Inc. · 10-K FY2024 · ") for c in chunks)
    assert max(n_tokens(c.text) for c in chunks if c.chunk_type == "prose") < 450
