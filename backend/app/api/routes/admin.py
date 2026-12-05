"""Admin-only operations views."""

from typing import Any

from fastapi import APIRouter, Query

from app import metrics
from app.api import schemas
from app.api.deps import AdminUser
from app.core.config import settings
from app.limits import cost_today

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/metrics", response_model=schemas.Metrics)
def get_metrics(_: AdminUser, days: int = Query(14, ge=1, le=90)) -> dict[str, Any]:
    """Questions, answer quality, latency, cost and job outcomes per day."""
    return {
        **metrics.collect(days),
        "budget": {
            "daily_usd": settings.daily_budget_usd,
            "spent_today_usd": round(cost_today(), 4),
        },
    }
