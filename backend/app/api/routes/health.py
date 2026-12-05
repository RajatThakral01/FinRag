import logging
from typing import Any

from fastapi import APIRouter, Response

from app.api import schemas
from app.db.engine import DatabaseError, check_database

logger = logging.getLogger(__name__)
router = APIRouter(tags=["health"])

VERSION = "0.5.0"


@router.get("/health", response_model=schemas.Health)
def health_check() -> dict[str, Any]:
    """Liveness probe: the process is up and serving. Never touches the database."""
    return {"status": "ok", "version": VERSION}


@router.get("/ready", response_model=schemas.Health)
def readiness_check(response: Response) -> dict[str, Any]:
    """Readiness probe: the database is reachable and migrated (send traffic here)."""
    try:
        check_database()
    except DatabaseError as e:
        logger.warning("readiness: %s", e)  # details stay in the log (QA F-11)
        response.status_code = 503
        return {"status": "degraded", "database": "unavailable", "version": VERSION}
    return {"status": "ok", "database": "ok", "version": VERSION}
