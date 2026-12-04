from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter
from sqlalchemy import select

from app.core.deps import CurrentUser, DB, PaginationDep, require_business_access
from app.core.errors import NotFoundError, ValidationError
from app.models.workflow import (
    ApprovalRequest,
    ScheduledJob,
    Task,
    TaskDependency,
    TaskLog,
    Workflow,
)
from app.schemas.common import MessageResponse
from app.schemas.workflow import (
    ApprovalDecision,
    ApprovalOut,
    ScheduledJobCreate,
    ScheduledJobOut,
    ScheduledJobUpdate,
    TaskCreate,
    TaskDetail,
    TaskLogOut,
    TaskOut,
    TaskUpdate,
)
from app.services.approvals import ApprovalService
from app.services.agent_registry import resolve_agent, role_for_task
from app.services.audit import record_audit
from app.services.autonomy import compute_next_run
from app.services.office_events import record_office_event

router = APIRouter(tags=["tasks"])


def _business_task(db, user, task_id: uuid.UUID) -> Task:
    task = db.get(Task, task_id)
    if not task:
        raise NotFoundError("Task not found")
    require_business_access(db, user, task.business_id)
    return task


@router.get("/businesses/{business_id}/tasks", response_model=list[TaskOut])
def list_tasks(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    status_filter: str | None = None,
    task_type: str | None = None,
    agent_id: uuid.UUID | None = None,
    workflow_run_id: uuid.UUID | None = None,
):
    require_business_access(db, user, business_id)
    query = select(Task).where(Task.business_id == business_id)
    if status_filter:
        query = query.where(Task.status == status_filter)
    if task_type:
        query = query.where(Task.task_type == task_type)
    if agent_id:
        query = query.where(Task.assigned_agent_id == agent_id)
    if workflow_run_id:
        query = query.where(Task.workflow_run_id == workflow_run_id)
    return db.scalars(
        query.order_by(Task.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()


@router.post("/businesses/{business_id}/tasks", response_model=TaskOut, status_code=201)
def create_task(business_id: uuid.UUID, payload: TaskCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    agent_id = payload.assigned_agent_id
    if not agent_id:
        platform = (payload.input or {}).get("platform")
        role_key = role_for_task(payload.task_type, str(platform) if platform else None)
        agent = resolve_agent(db, business_id, role_key)
        agent_id = agent.id if agent else None
    task = Task(
        business_id=business_id,
        title=payload.title,
        description=payload.description,
        task_type=payload.task_type,
        priority=payload.priority,
        assigned_agent_id=agent_id,
        input=payload.input,
        due_at=payload.due_at,
        max_retries=payload.max_retries,
        status="pending",
    )
    db.add(task)
    db.flush()
    for dependency_id in payload.depends_on_task_ids:
        dependency = db.get(Task, dependency_id)
        if not dependency or dependency.business_id != business_id:
            raise ValidationError("Dependency task does not belong to this business")
        db.add(TaskDependency(task_id=task.id, depends_on_task_id=dependency_id))
    record_audit(
        db,
        action="tasks.created",
        user_id=user.id,
        business_id=business_id,
        entity_type="task",
        entity_id=str(task.id),
    )
    db.commit()
    db.refresh(task)
    record_office_event(
        db,
        task.business_id,
        "agent.task.created",
        agent_id=task.assigned_agent_id,
        task_id=task.id,
        payload={
            "title": task.title,
            "task_type": task.task_type,
            "priority": task.priority,
            "status": task.status,
        },
    )
    return task


@router.get("/tasks/{task_id}", response_model=TaskDetail)
def get_task(task_id: uuid.UUID, db: DB, user: CurrentUser):
    task = _business_task(db, user, task_id)
    logs = db.scalars(
        select(TaskLog).where(TaskLog.task_id == task.id).order_by(TaskLog.created_at.asc())
    ).all()
    detail = TaskDetail.model_validate(task)
    detail.logs = [TaskLogOut.model_validate(log).model_dump() for log in logs]
    return detail


@router.patch("/tasks/{task_id}", response_model=TaskOut)
def update_task(task_id: uuid.UUID, payload: TaskUpdate, db: DB, user: CurrentUser):
    task = _business_task(db, user, task_id)
    require_business_access(db, user, task.business_id, minimum_role="manager")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(task, field, value)
    db.add(task)
    db.commit()
    db.refresh(task)
    return task


@router.post("/tasks/{task_id}/execute")
def execute_task(task_id: uuid.UUID, db: DB, user: CurrentUser, sync: bool = True):
    task = _business_task(db, user, task_id)
    require_business_access(db, user, task.business_id, minimum_role="manager")
    if task.status == "running":
        raise ValidationError("Task is already running")
    if task.status == "completed":
        raise ValidationError("Task is already completed")
    task.status = "pending"
    task.error = ""
    db.add(task)
    db.commit()

    if not sync:
        from app.workers.celery_app import celery_app

        try:
            result = celery_app.send_task("karyawan.execute_task", args=[str(task.id)])
            return {
                "task_id": task.id,
                "status": "queued",
                "celery_task_id": result.id,
                "note": "Queued to Celery. Requires a running worker and broker.",
            }
        except Exception as exc:
            task = db.get(Task, task.id)
            task.error = f"Queue unavailable, executing synchronously instead: {exc}"
            db.add(task)
            db.commit()

    from app.services.task_executor import TaskExecutor

    executed = TaskExecutor(db).execute(task.id)
    return {"task_id": executed.id, "status": executed.status, "error": executed.error}


@router.post("/tasks/{task_id}/retry")
def retry_task(task_id: uuid.UUID, db: DB, user: CurrentUser):
    task = _business_task(db, user, task_id)
    require_business_access(db, user, task.business_id, minimum_role="manager")
    if task.status not in {"failed", "blocked", "cancelled", "awaiting_approval"}:
        raise ValidationError(f"Task in status '{task.status}' cannot be retried")
    if task.retry_count >= task.max_retries:
        raise ValidationError("Retry limit reached for this task")
    task.status = "pending"
    task.error = ""
    task.retry_count += 1
    db.add(task)
    db.commit()
    from app.services.task_executor import TaskExecutor

    executed = TaskExecutor(db).execute(task.id)
    return {"task_id": executed.id, "status": executed.status, "error": executed.error}


@router.post("/tasks/{task_id}/cancel", response_model=TaskOut)
def cancel_task(task_id: uuid.UUID, db: DB, user: CurrentUser):
    task = _business_task(db, user, task_id)
    require_business_access(db, user, task.business_id, minimum_role="manager")
    if task.status in {"completed", "cancelled"}:
        raise ValidationError(f"Task in status '{task.status}' cannot be cancelled")
    task.status = "cancelled"
    task.error = "Cancelled by owner"
    db.add(task)
    record_audit(
        db,
        action="tasks.cancelled",
        user_id=user.id,
        business_id=task.business_id,
        entity_type="task",
        entity_id=str(task.id),
    )
    db.commit()
    db.refresh(task)
    return task


@router.get("/businesses/{business_id}/approvals", response_model=list[ApprovalOut])
def list_approvals(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    status_filter: str | None = "pending",
):
    require_business_access(db, user, business_id)
    query = select(ApprovalRequest).where(ApprovalRequest.business_id == business_id)
    if status_filter:
        query = query.where(ApprovalRequest.status == status_filter)
    return db.scalars(
        query.order_by(ApprovalRequest.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.post("/approvals/{approval_id}/decide", response_model=ApprovalOut)
def decide_approval(
    approval_id: uuid.UUID,
    payload: ApprovalDecision,
    db: DB,
    user: CurrentUser,
):
    approval = db.get(ApprovalRequest, approval_id)
    if not approval:
        raise NotFoundError("Approval not found")
    require_business_access(db, user, approval.business_id, minimum_role="admin")
    ApprovalService(db).decide(
        approval, user_id=user.id, decision=payload.decision, note=payload.note
    )
    db.refresh(approval)
    return approval


@router.get("/businesses/{business_id}/scheduled-jobs", response_model=list[ScheduledJobOut])
def list_scheduled_jobs(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(ScheduledJob).where(ScheduledJob.business_id == business_id)
    ).all()


@router.post("/businesses/{business_id}/scheduled-jobs", response_model=ScheduledJobOut, status_code=201)
def create_scheduled_job(business_id: uuid.UUID, payload: ScheduledJobCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    try:
        next_run = compute_next_run(payload.cron)
    except Exception as exc:
        raise ValidationError(f"Invalid cron expression: {exc}") from exc
    if payload.job_type not in {"daily_operations", "weekly_report", "executive_report", "workflow"}:
        raise ValidationError(
            "job_type must be daily_operations, weekly_report, executive_report or workflow"
        )
    if payload.job_type == "workflow":
        workflow_id = (payload.payload or {}).get("workflow_id")
        workflow = db.get(Workflow, uuid.UUID(str(workflow_id))) if workflow_id else None
        if not workflow or workflow.business_id != business_id:
            raise ValidationError("Workflow jobs require payload.workflow_id belonging to this business")
    job = ScheduledJob(
        business_id=business_id,
        name=payload.name,
        job_type=payload.job_type,
        cron=payload.cron,
        payload=payload.payload,
        enabled=payload.enabled,
        next_run_at=next_run,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


@router.patch("/scheduled-jobs/{job_id}", response_model=ScheduledJobOut)
def update_scheduled_job(job_id: uuid.UUID, payload: ScheduledJobUpdate, db: DB, user: CurrentUser):
    job = db.get(ScheduledJob, job_id)
    if not job:
        raise NotFoundError("Scheduled job not found")
    require_business_access(db, user, job.business_id, minimum_role="manager")
    if payload.cron is not None:
        try:
            job.next_run_at = compute_next_run(payload.cron)
        except Exception as exc:
            raise ValidationError(f"Invalid cron expression: {exc}") from exc
        job.cron = payload.cron
    if payload.name is not None:
        job.name = payload.name
    if payload.payload is not None:
        job.payload = payload.payload
    if payload.enabled is not None:
        job.enabled = payload.enabled
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


@router.delete("/scheduled-jobs/{job_id}", response_model=MessageResponse)
def delete_scheduled_job(job_id: uuid.UUID, db: DB, user: CurrentUser):
    job = db.get(ScheduledJob, job_id)
    if not job:
        raise NotFoundError("Scheduled job not found")
    require_business_access(db, user, job.business_id, minimum_role="manager")
    db.delete(job)
    db.commit()
    return MessageResponse(message="Scheduled job deleted")
