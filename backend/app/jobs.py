"""
Background job queue on Postgres.

enqueue() inserts a row; workers claim the oldest queued job with
SELECT … FOR UPDATE SKIP LOCKED (safe with many workers), report stage/progress
while running, and either finish it or re-queue it until max_attempts.
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from threading import Event, Thread
from typing import Any

from sqlalchemy import func, or_, select, update

from app.db.engine import session_scope
from app.db.models import Job

logger = logging.getLogger(__name__)

ACTIVE = ("queued", "running")
STALE_AFTER = timedelta(minutes=2)  # no heartbeat for this long: the worker died (QA F-06)
HEARTBEAT_SECONDS = 15.0


def job_dict(j: Job) -> dict[str, Any]:
    return {
        "id": j.id,
        "kind": j.kind,
        "payload": j.payload,
        "status": j.status,
        "stage": j.stage,
        "progress": round(j.progress, 3),
        "message": j.message,
        "error": j.error,
        "result": j.result,
        "attempts": j.attempts,
        "created_at": j.created_at.isoformat() if j.created_at else None,
        "started_at": j.started_at.isoformat() if j.started_at else None,
        "finished_at": j.finished_at.isoformat() if j.finished_at else None,
    }


def enqueue(kind: str, payload: dict[str, Any], *, dedupe_key: str | None = None) -> dict[str, Any]:
    """Queue a job. With `dedupe_key`, an active job with the same payload[key] is returned instead."""
    with session_scope() as s:
        if dedupe_key:
            existing = s.scalars(
                select(Job).where(
                    Job.kind == kind,
                    Job.status.in_(ACTIVE),
                    Job.payload[dedupe_key].astext == str(payload[dedupe_key]),
                )
            ).first()
            if existing:
                return job_dict(existing)
        job = Job(kind=kind, payload=payload, message="Waiting for a worker")
        s.add(job)
        s.flush()
        return job_dict(job)


def get(job_id: int) -> dict[str, Any] | None:
    with session_scope() as s:
        j = s.get(Job, job_id)
        return job_dict(j) if j else None


def list_jobs(*, active_only: bool = False, limit: int = 50) -> list[dict[str, Any]]:
    with session_scope() as s:
        q = select(Job).order_by(Job.created_at.desc()).limit(limit)
        if active_only:
            q = q.where(Job.status.in_(ACTIVE))
        return [job_dict(j) for j in s.scalars(q).all()]


def claim(kinds: list[str] | None = None) -> dict[str, Any] | None:
    """Atomically take the oldest queued job (or a stale running one)."""
    stale = datetime.now(UTC) - STALE_AFTER
    with session_scope() as s:
        q = (
            select(Job)
            .where(
                or_(
                    Job.status == "queued",
                    (Job.status == "running")
                    & (func.coalesce(Job.heartbeat_at, Job.started_at) < stale),
                )
            )
            .order_by(Job.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if kinds:
            q = q.where(Job.kind.in_(kinds))
        job = s.scalars(q).first()
        if job is None:
            return None
        job.status, job.stage, job.attempts = "running", "starting", job.attempts + 1
        job.started_at, job.message, job.error = datetime.now(UTC), "Starting", None
        job.heartbeat_at = job.started_at
        s.flush()
        return job_dict(job)


def report(job_id: int, stage: str, progress: float, message: str) -> None:
    with session_scope() as s:
        s.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(
                stage=stage,
                progress=max(0.0, min(1.0, progress)),
                message=message[:500],
                heartbeat_at=datetime.now(UTC),
            )
        )


def heartbeat(job_id: int) -> None:
    with session_scope() as s:
        s.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == "running")
            .values(heartbeat_at=datetime.now(UTC))
        )


def finish(job_id: int, result: dict[str, Any]) -> None:
    with session_scope() as s:
        s.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(status="succeeded", stage="done", progress=1.0, result=result,
                    finished_at=datetime.now(UTC))
        )  # fmt: skip


def fail(job_id: int, error: str, *, retry: bool) -> bool:
    """Record a failure; returns True if the job is now permanently failed."""
    with session_scope() as s:
        job = s.get(Job, job_id, with_for_update=True)
        if job is None:
            return False
        job.error = error[:4000]
        if retry and job.attempts < job.max_attempts:
            job.status, job.stage, job.message = (
                "queued",
                "retrying",
                f"Retrying after error: {error[:200]}",
            )
            return False
        job.status, job.finished_at = "failed", datetime.now(UTC)
        job.message = error.splitlines()[0][:500] if error else "Failed"
        return True


def retry(job_id: int) -> dict[str, Any] | None:
    """Re-queue a failed job from scratch (admin action). None if it isn't failed."""
    with session_scope() as s:
        job = s.get(Job, job_id, with_for_update=True)
        if job is None or job.status != "failed":
            return None
        job.status, job.stage, job.progress = "queued", "queued", 0.0
        job.attempts, job.error, job.finished_at = 0, None, None
        job.message = "Retry requested"
        s.flush()
        return job_dict(job)


Handler = Callable[[dict[str, Any], Callable[[str, float, str], None]], dict[str, Any]]


def run_one(handlers: dict[str, Handler]) -> bool:
    """Claim and run one job. Returns False when the queue is empty."""
    job = claim(list(handlers))
    if job is None:
        return False
    job_id = job["id"]
    logger.info("job %s (%s) started: %s", job_id, job["kind"], job["payload"])

    def progress(stage: str, frac: float, message: str) -> None:
        report(job_id, stage, frac, message)

    done = Event()

    def beat() -> None:  # long steps (embedding a big filing) report no progress for minutes
        while not done.wait(HEARTBEAT_SECONDS):
            try:
                heartbeat(job_id)
            except Exception:  # a DB hiccup must not kill the job
                logger.warning("job %s heartbeat failed", job_id, exc_info=True)

    Thread(target=beat, name=f"job-{job_id}-heartbeat", daemon=True).start()
    try:
        result = handlers[job["kind"]](job["payload"], progress)
    except Exception as e:
        done.set()
        from app.edgar.client import EdgarConfigError
        from app.ingestion.pipeline import IngestError
        from app.ingestion.uploads import UploadError

        permanent = isinstance(e, (IngestError, EdgarConfigError, UploadError))
        logger.exception("job %s failed", job_id)
        dead = fail(job_id, str(e) if permanent else f"{type(e).__name__}: {e}\n{traceback.format_exc()}",
                    retry=not permanent)  # fmt: skip
        if dead:
            from app import alerts

            alerts.job_failed(job, str(e))
        return True
    done.set()
    finish(job_id, result)
    logger.info("job %s succeeded", job_id)
    return True
