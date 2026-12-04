from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.core.deps import CurrentUser, DB, PaginationDep, require_business_access
from app.core.errors import NotFoundError, PermissionDeniedError, ValidationError
from app.models.workflow import Workflow, WorkflowRun, WorkflowStep
from app.schemas.common import MessageResponse
from app.schemas.workflow import (
    WorkflowCreate,
    WorkflowOut,
    WorkflowRunOut,
    WorkflowRunRequest,
)
from app.services.audit import record_audit
from app.services.workflows import WORKFLOW_TEMPLATES, WorkflowService

router = APIRouter(tags=["workflows"])


@router.get("/workflows/templates")
def list_templates(user: CurrentUser):
    return [
        {
            "key": key,
            "name": spec["name"],
            "description": spec["description"],
            "steps": len(spec["steps"]),
        }
        for key, spec in WORKFLOW_TEMPLATES.items()
    ]


@router.get("/businesses/{business_id}/workflows", response_model=list[WorkflowOut])
def list_workflows(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(Workflow).where(Workflow.business_id == business_id).order_by(Workflow.created_at.asc())
    ).all()


@router.post("/businesses/{business_id}/workflows/from-template", response_model=WorkflowOut, status_code=201)
def create_from_template(
    business_id: uuid.UUID,
    template_key: str,
    db: DB,
    user: CurrentUser,
    name: str | None = None,
):
    require_business_access(db, user, business_id, minimum_role="manager")
    workflow = WorkflowService(db).create_from_template(business_id, template_key, name_override=name)
    record_audit(
        db,
        action="workflows.created",
        user_id=user.id,
        business_id=business_id,
        entity_type="workflow",
        entity_id=str(workflow.id),
        details={"template": template_key},
    )
    return workflow


@router.post("/businesses/{business_id}/workflows", response_model=WorkflowOut, status_code=201)
def create_workflow(business_id: uuid.UUID, payload: WorkflowCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    workflow = Workflow(
        business_id=business_id,
        name=payload.name,
        description=payload.description,
        workflow_type=payload.workflow_type,
        definition=payload.definition,
        schedule_cron=payload.schedule_cron,
        status="active",
    )
    db.add(workflow)
    db.flush()
    raw_steps = (payload.definition or {}).get("steps") or []
    for index, step in enumerate(raw_steps):
        if not isinstance(step, dict) or not step.get("name"):
            continue
        db.add(
            WorkflowStep(
                workflow_id=workflow.id,
                step_key=str(step.get("step_key") or step.get("name"))[:100],
                name=str(step["name"])[:200],
                agent_role_key=step.get("agent_role_key"),
                order_index=index,
                config=step.get("config") or {},
                depends_on=step.get("depends_on") or [],
            )
        )
    record_audit(
        db,
        action="workflows.created",
        user_id=user.id,
        business_id=business_id,
        entity_type="workflow",
        entity_id=str(workflow.id),
    )
    db.commit()
    db.refresh(workflow)
    return workflow


def _workflow_access(db, user, workflow_id: uuid.UUID) -> Workflow:
    workflow = db.get(Workflow, workflow_id)
    if not workflow or not workflow.business_id:
        raise NotFoundError("Workflow not found")
    require_business_access(db, user, workflow.business_id)
    return workflow


@router.get("/workflows/{workflow_id}", response_model=WorkflowOut)
def get_workflow(workflow_id: uuid.UUID, db: DB, user: CurrentUser):
    return _workflow_access(db, user, workflow_id)


@router.get("/workflows/{workflow_id}/steps")
def list_steps(workflow_id: uuid.UUID, db: DB, user: CurrentUser):
    _workflow_access(db, user, workflow_id)
    steps = db.scalars(
        select(WorkflowStep)
        .where(WorkflowStep.workflow_id == workflow_id)
        .order_by(WorkflowStep.order_index.asc())
    ).all()
    return [
        {
            "id": step.id,
            "step_key": step.step_key,
            "name": step.name,
            "agent_role_key": step.agent_role_key,
            "order_index": step.order_index,
            "config": step.config,
        }
        for step in steps
    ]


@router.post("/workflows/{workflow_id}/run", response_model=WorkflowRunOut)
def run_workflow(
    workflow_id: uuid.UUID,
    payload: WorkflowRunRequest,
    db: DB,
    user: CurrentUser,
):
    workflow = _workflow_access(db, user, workflow_id)
    require_business_access(db, user, workflow.business_id, minimum_role="manager")
    if not db.scalars(select(WorkflowStep).where(WorkflowStep.workflow_id == workflow.id)).first():
        raise ValidationError("Workflow has no steps to run")
    run = WorkflowService(db).run(workflow, trigger="manual", run_input=payload.input)
    record_audit(
        db,
        action="workflows.run",
        user_id=user.id,
        business_id=workflow.business_id,
        entity_type="workflow_run",
        entity_id=str(run.id),
        details={"workflow_id": str(workflow.id), "status": run.status},
    )
    return run


@router.get("/workflows/{workflow_id}/runs", response_model=list[WorkflowRunOut])
def list_runs(
    workflow_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
):
    _workflow_access(db, user, workflow_id)
    return db.scalars(
        select(WorkflowRun)
        .where(WorkflowRun.workflow_id == workflow_id)
        .order_by(WorkflowRun.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.get("/workflow-runs/{run_id}", response_model=WorkflowRunOut)
def get_run(run_id: uuid.UUID, db: DB, user: CurrentUser):
    run = db.get(WorkflowRun, run_id)
    if not run or not run.business_id:
        raise NotFoundError("Workflow run not found")
    require_business_access(db, user, run.business_id)
    return run


@router.post("/workflow-runs/{run_id}/resume", response_model=WorkflowRunOut)
def resume_run(run_id: uuid.UUID, db: DB, user: CurrentUser):
    run = db.get(WorkflowRun, run_id)
    if not run or not run.business_id:
        raise NotFoundError("Workflow run not found")
    require_business_access(db, user, run.business_id, minimum_role="manager")
    if run.status not in {"awaiting_approval", "failed"}:
        raise ValidationError(f"Run in status '{run.status}' cannot be resumed")
    return WorkflowService(db).resume(run)
