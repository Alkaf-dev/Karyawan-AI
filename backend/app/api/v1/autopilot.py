from __future__ import annotations

import uuid

from fastapi import APIRouter, Query

from app.core.config import settings
from app.core.deps import CurrentUser, DB, require_business_access
from app.core.errors import NotFoundError, ValidationError
from app.models.workflow import Workflow, WorkflowRun
from app.schemas.autopilot import AutopilotRunRequest
from app.schemas.workflow import WorkflowRunOut
from app.services.audit import record_audit
from app.models.user import User
from app.services.autopilot import AutopilotService
from app.services.billing import BillingService

router = APIRouter(tags=["autopilot"])


def _assert_owner_plan_allows_autopilot(db, business) -> None:
    owner = db.get(User, business.owner_id)
    if owner is not None:
        BillingService(db).assert_autopilot_allowed(owner)


@router.post(
    "/businesses/{business_id}/autopilot/runs",
    response_model=WorkflowRunOut,
    status_code=202,
)
def start_autopilot(
    business_id: uuid.UUID,
    payload: AutopilotRunRequest,
    db: DB,
    user: CurrentUser,
):
    business = require_business_access(db, user, business_id, minimum_role="manager")
    _assert_owner_plan_allows_autopilot(db, business)
    service = AutopilotService(db)
    run = service.create_run_for_business(business_id, payload, trigger="manual")
    record_audit(
        db,
        action="autopilot.started",
        user_id=user.id,
        business_id=business_id,
        entity_type="workflow_run",
        entity_id=str(run.id),
        details={"topic": payload.topic, "platforms": payload.platforms},
        commit=True,
    )
    if settings.celery_task_always_eager:
        run = service.execute(run)
    else:
        from app.workers.tasks import run_content_autopilot

        try:
            run_content_autopilot.delay(str(run.id))
        except Exception:
            run = service.execute(run)
    db.refresh(run)
    return run


@router.get(
    "/businesses/{business_id}/autopilot/runs",
    response_model=list[WorkflowRunOut],
)
def list_autopilot_runs(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    limit: int = Query(default=25, ge=1, le=100),
):
    require_business_access(db, user, business_id)
    return AutopilotService(db).list_runs(business_id, limit=limit)


@router.get("/autopilot/runs/{run_id}", response_model=WorkflowRunOut)
def get_autopilot_run(run_id: uuid.UUID, db: DB, user: CurrentUser):
    run = db.get(WorkflowRun, run_id)
    if not run or not run.business_id:
        raise NotFoundError("Autopilot run not found")
    require_business_access(db, user, run.business_id)
    return run


@router.post("/autopilot/runs/{run_id}/retry", response_model=WorkflowRunOut)
def retry_autopilot_run(run_id: uuid.UUID, db: DB, user: CurrentUser):
    run = db.get(WorkflowRun, run_id)
    if not run or not run.business_id:
        raise NotFoundError("Autopilot run not found")
    business = require_business_access(db, user, run.business_id, minimum_role="manager")
    _assert_owner_plan_allows_autopilot(db, business)
    if run.status not in {"failed", "queued"}:
        raise ValidationError(f"Run in status '{run.status}' cannot be retried")
    workflow = db.get(Workflow, run.workflow_id) if run.workflow_id else None
    if not workflow or workflow.business_id != run.business_id:
        raise NotFoundError("Workflow for this run no longer exists")
    service = AutopilotService(db)
    new_run = service.create_run(workflow, run.input, trigger="retry")
    record_audit(
        db,
        action="autopilot.retried",
        user_id=user.id,
        business_id=new_run.business_id,
        entity_type="workflow_run",
        entity_id=str(new_run.id),
        details={"source_run_id": str(run.id)},
        commit=True,
    )
    if settings.celery_task_always_eager:
        new_run = service.execute(new_run)
    else:
        from app.workers.tasks import run_content_autopilot

        try:
            run_content_autopilot.delay(str(new_run.id))
        except Exception:
            new_run = service.execute(new_run)
    db.refresh(new_run)
    return new_run
