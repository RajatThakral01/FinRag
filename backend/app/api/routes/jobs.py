from typing import Any

from fastapi import APIRouter, Query

from app import jobs
from app.api import schemas
from app.api.deps import AdminUser, MaybeUser
from app.api.errors import ApiError
from app.auth import AuthUser

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _visible(job: dict[str, Any], user: AuthUser | None) -> bool:
    """Company ingestion is public progress; upload jobs belong to their owner."""
    owner = job["payload"].get("owner_id")
    return owner is None or (user is not None and (user.id == owner or user.is_admin))


@router.get("", response_model=list[schemas.JobOut])
def list_jobs(user: MaybeUser, active: bool = Query(False)) -> list[dict[str, Any]]:
    return [j for j in jobs.list_jobs(active_only=active) if _visible(j, user)]


@router.get("/{job_id}", response_model=schemas.JobOut)
def get_job(job_id: int, user: MaybeUser) -> dict[str, Any]:
    job = jobs.get(job_id)
    if job is None or not _visible(job, user):
        raise ApiError(404, "not_found", f"Job {job_id} not found.")
    return job


@router.post("/{job_id}/retry", response_model=schemas.JobOut)
def retry_job(job_id: int, _: AdminUser) -> dict[str, Any]:
    """Re-queue a failed job (admins). Jobs that are queued, running or done can't be retried."""
    job = jobs.retry(job_id)
    if job is None:
        if jobs.get(job_id) is None:
            raise ApiError(404, "not_found", f"Job {job_id} not found.")
        raise ApiError(409, "conflict", f"Job {job_id} hasn't failed, so it can't be retried.")
    return job
