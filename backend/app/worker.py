"""
Ingestion worker.

    python -m app.worker            # run forever, polling the jobs table
    python -m app.worker --once     # drain the queue and exit

Or set WORKER_IN_PROCESS=true to run it as a thread inside the API (single-container deploys).
"""

from __future__ import annotations

import argparse
import logging
import signal
import threading
import time
from types import FrameType
from typing import Any

from app import alerts, jobs
from app.core.config import settings
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


def _ingest(payload: dict[str, Any], progress: Any) -> dict[str, Any]:
    from app.ingestion.pipeline import ingest_company

    result = ingest_company(
        payload["ticker"],
        int(payload.get("years") or settings.ingest_default_years),
        force=bool(payload.get("force")),
        progress=progress,
    )
    return result.to_dict()


def _upload(payload: dict[str, Any], progress: Any) -> dict[str, Any]:
    from app.ingestion.uploads import process

    return process(int(payload["document_id"]), progress)


HANDLERS: dict[str, jobs.Handler] = {"ingest_company": _ingest, "ingest_upload": _upload}


def run(stop: threading.Event | None = None, *, once: bool = False) -> None:
    stop = stop or threading.Event()
    logger.info("worker started (poll every %.1fs)", settings.worker_poll_seconds)
    next_purge = 0.0
    while not stop.is_set():
        if time.monotonic() >= next_purge:  # hourly housekeeping (QA F-05)
            next_purge = time.monotonic() + 3600
            try:
                from app.auth import purge_idle_visitors

                if purged := purge_idle_visitors(settings.visitor_retention_days):
                    logger.info("purged %d idle visitor identities", purged)
            except Exception:
                logger.exception("visitor purge failed")
        try:
            worked = jobs.run_one(HANDLERS)
        except Exception:  # DB hiccup: back off, keep the worker alive
            logger.exception("worker loop error")
            worked = False
        if not worked:
            if once:
                return
            stop.wait(settings.worker_poll_seconds)


def start_in_thread() -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=run, args=(stop,), name="ingest-worker", daemon=True).start()
    return stop


def install_shutdown(stop: threading.Event) -> None:
    """First SIGTERM/SIGINT: finish the current job, claim no more. Second: exit now.

    A job killed mid-way (e.g. the platform's grace period ran out) stays `running` and is
    re-claimed by the stale-job rule, so nothing is lost either way.
    """

    def handle(signum: int, _: FrameType | None) -> None:
        if stop.is_set():
            logger.warning("second %s: exiting now", signal.Signals(signum).name)
            raise SystemExit(1)
        logger.info("%s received: finishing the current job, then exiting",
                    signal.Signals(signum).name)  # fmt: skip
        stop.set()

    signal.signal(signal.SIGTERM, handle)
    signal.signal(signal.SIGINT, handle)


def main() -> None:
    ap = argparse.ArgumentParser(description="FinRAG ingestion worker")
    ap.add_argument("--once", action="store_true", help="drain the queue, then exit")
    args = ap.parse_args()
    configure_logging(settings.log_level, json_output=settings.environment == "production")
    alerts.init_sentry()
    stop = threading.Event()
    install_shutdown(stop)
    run(stop, once=args.once)
    logger.info("worker stopped")


if __name__ == "__main__":
    main()
