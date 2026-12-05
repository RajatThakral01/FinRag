"""
Ingest companies from SEC EDGAR directly (no worker needed).

    python -m app.ingestion                   # the demo set (SEED_TICKERS × SEED_YEARS)
    python -m app.ingestion NVDA INTC --years 5
    python -m app.ingestion AAPL --force      # re-parse and re-embed already indexed filings
    python -m app.ingestion --queue           # hand the work to the worker(s) and return

Already-indexed filings are skipped, so an interrupted seed resumes where it stopped.
"""

from __future__ import annotations

import argparse
import sys
import time

from app.core.config import settings
from app.core.logging import configure_logging
from app.edgar.client import EdgarConfigError
from app.ingestion.pipeline import IngestError, ingest_company


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("tickers", nargs="*", help=f"default: {' '.join(settings.seed_tickers)}")
    ap.add_argument(
        "--years", type=int, help="10-Ks per company (default: SEED_YEARS or INGEST_DEFAULT_YEARS)"
    )
    ap.add_argument("--force", action="store_true")
    ap.add_argument(
        "--queue", action="store_true", help="enqueue ingestion jobs for the worker instead"
    )
    args = ap.parse_args()
    configure_logging("WARNING", json_output=False)

    tickers = [t.upper() for t in (args.tickers or settings.seed_tickers)]
    years = args.years or (
        settings.seed_years if not args.tickers else settings.ingest_default_years
    )
    if args.queue:
        from app import jobs

        for t in tickers:
            job = jobs.enqueue("ingest_company", {"ticker": t, "years": years, "force": args.force},
                               dedupe_key="ticker")  # fmt: skip
            print(f"queued {t} (job {job['id']})")
        print("Follow progress in the app (Library) or GET /api/v1/jobs.")
        return 0
    started = time.perf_counter()
    failed = []
    for t in tickers:
        last = [-1.0]

        def progress(
            stage: str, frac: float, msg: str, _t: str = t, _last: list[float] = last
        ) -> None:
            if stage == "embed" and frac - _last[0] < 0.1:
                return
            _last[0] = frac
            print(f"  {_t:<6} {frac * 100:5.1f}%  {msg}", flush=True)

        try:
            r = ingest_company(t, years, force=args.force, progress=progress)
            print(f"✓ {r.ticker}: {r.name} — {len(r.filings)} filings, {r.chunks} new chunks, "
                  f"{r.facts} facts in {r.seconds}s")  # fmt: skip
        except EdgarConfigError as e:
            print(f"✗ {e}", file=sys.stderr)
            return 2
        except IngestError as e:
            print(f"✗ {t}: {e}", file=sys.stderr)
            failed.append(t)
    print(
        f"Done in {time.perf_counter() - started:.0f}s."
        + (f" Failed: {', '.join(failed)}" if failed else "")
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
