"""
Small, real fixture data for end-to-end tests (no SEC or model access needed).

    PYTHONPATH=. python scripts/e2e_fixtures.py dump AAPL MSFT   # from a seeded database
    PYTHONPATH=. python scripts/e2e_fixtures.py load             # into DATABASE_URL (migrated)

Keeps every XBRL fact, every 10-K document row and a few passages per filing. Embeddings are
not stored (passages are loaded with zero vectors; e2e tests never run retrieval).
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select

from app.core.config import settings
from app.db.engine import session_scope
from app.db.models import Chunk, Company, Document, FinancialFact

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "e2e" / "fixtures.json"
PASSAGES_PER_FILING = 6


def _row(obj: Any, skip: set[str] = frozenset()) -> dict[str, Any]:  # type: ignore[assignment]
    out = {}
    for col in obj.__table__.columns:
        if col.name in skip or col.computed is not None:
            continue
        v = getattr(obj, col.key)
        out[col.key] = v.isoformat() if isinstance(v, date | datetime) else v
    return out


def dump(tickers: list[str]) -> None:
    data: dict[str, list[dict[str, Any]]] = {
        "companies": [],
        "documents": [],
        "chunks": [],
        "facts": [],
    }
    with session_scope() as s:
        for t in tickers:
            data["companies"] += [
                _row(c) for c in s.scalars(select(Company).where(Company.ticker == t))
            ]
            docs = s.scalars(select(Document).where(Document.ticker == t)).all()
            data["documents"] += [_row(d) for d in docs]
            for d in docs:
                chunks = s.scalars(
                    select(Chunk).where(Chunk.document_id == d.id).order_by(Chunk.position)
                    .limit(PASSAGES_PER_FILING)
                ).all()  # fmt: skip
                data["chunks"] += [_row(c, {"embedding"}) for c in chunks]
            data["facts"] += [
                _row(f, {"id"})
                for f in s.scalars(select(FinancialFact).where(FinancialFact.ticker == t))
            ]
    FIXTURE.write_text(json.dumps(data, indent=1, default=str))
    print(f"wrote {FIXTURE} ({', '.join(f'{len(v)} {k}' for k, v in data.items())})")


def _parse(model: Any, row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    for col in model.__table__.columns:
        v = out.get(col.key)
        if isinstance(v, str) and col.type.python_type in (date, datetime):
            out[col.key] = (datetime if col.type.python_type is datetime else date).fromisoformat(v)
    return out


def load() -> None:
    data = json.loads(FIXTURE.read_text())
    zero = [0.0] * settings.embedding_dim
    with session_scope() as s:
        tickers = [c["ticker"] for c in data["companies"]]
        s.execute(delete(Company).where(Company.ticker.in_(tickers)))  # cascades
        s.flush()
        s.add_all(Company(**_parse(Company, c)) for c in data["companies"])
        s.flush()
        s.add_all(Document(**_parse(Document, d)) for d in data["documents"])
        s.flush()
        s.add_all(Chunk(**_parse(Chunk, c), embedding=zero) for c in data["chunks"])
        s.add_all(FinancialFact(**_parse(FinancialFact, f)) for f in data["facts"])
    print(f"loaded {', '.join(f'{len(v)} {k}' for k, v in data.items())}")


if __name__ == "__main__":
    cmd, *rest = sys.argv[1:] or ["load"]
    dump([t.upper() for t in rest]) if cmd == "dump" else load()
