from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.core.deps import CurrentUser, DB, require_business_access
from app.schemas.ai import DashboardStats
from app.services.analytics import AnalyticsService

router = APIRouter(prefix="/analytics", tags=["analytics"])


@router.get("/dashboard", response_model=DashboardStats)
def dashboard(db: DB, user: CurrentUser, business_id: uuid.UUID | None = None):
    service = AnalyticsService(db, user)
    if business_id:
        require_business_access(db, user, business_id)
        return service.dashboard([business_id])
    return service.dashboard()


@router.get("/ai-performance")
def ai_performance(db: DB, user: CurrentUser, business_id: uuid.UUID | None = None):
    service = AnalyticsService(db, user)
    if business_id:
        require_business_access(db, user, business_id)
        ids = [business_id]
    else:
        ids = service.accessible_business_ids()
    return service.ai_performance(ids)


@router.get("/content-performance")
def content_performance(db: DB, user: CurrentUser, business_id: uuid.UUID | None = None):
    service = AnalyticsService(db, user)
    if business_id:
        require_business_access(db, user, business_id)
        ids = [business_id]
    else:
        ids = service.accessible_business_ids()
    return service.content_performance(ids)
