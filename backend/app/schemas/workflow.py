from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class TaskCreate(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    description: str = Field(default="", max_length=4000)
    task_type: str = Field(default="general", max_length=80)
    priority: str = Field(default="normal", max_length=20)
    assigned_agent_id: uuid.UUID | None = None
    input: dict = Field(default_factory=dict)
    due_at: datetime | None = None
    max_retries: int = Field(default=3, ge=0, le=10)
    depends_on_task_ids: list[uuid.UUID] = Field(default_factory=list)


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    priority: str | None = None
    status: str | None = None
    assigned_agent_id: uuid.UUID | None = None


class TaskOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    workflow_run_id: uuid.UUID | None
    parent_task_id: uuid.UUID | None
    title: str
    description: str
    task_type: str
    priority: str
    status: str
    assigned_agent_id: uuid.UUID | None
    input: dict
    output: dict
    quality_score: Decimal | None
    due_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    error: str
    retry_count: int
    max_retries: int
    created_at: datetime
    updated_at: datetime


class TaskDetail(TaskOut):
    logs: list[dict] = Field(default_factory=list)


class TaskLogOut(ORMModel):
    id: uuid.UUID
    task_id: uuid.UUID
    level: str
    message: str
    data: dict
    created_at: datetime


class ApprovalOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    task_id: uuid.UUID | None
    requested_by_agent_id: uuid.UUID | None
    action_type: str
    risk_level: str
    title: str
    description: str
    payload: dict
    status: str
    decision_note: str
    created_at: datetime
    decided_at: datetime | None


class ApprovalDecision(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    note: str = Field(default="", max_length=2000)


class WorkflowCreate(BaseModel):
    business_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=2000)
    workflow_type: str = Field(min_length=2, max_length=80)
    definition: dict = Field(default_factory=dict)
    schedule_cron: str | None = None


class WorkflowOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID | None
    name: str
    description: str
    workflow_type: str
    definition: dict
    status: str
    schedule_cron: str | None
    created_at: datetime


class WorkflowRunOut(ORMModel):
    id: uuid.UUID
    workflow_id: uuid.UUID | None
    business_id: uuid.UUID | None
    status: str
    trigger: str
    input: dict
    state: dict
    started_at: datetime | None
    finished_at: datetime | None
    error: str
    created_at: datetime


class WorkflowRunRequest(BaseModel):
    input: dict = Field(default_factory=dict)


class ScheduledJobCreate(BaseModel):
    business_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=200)
    job_type: str = Field(min_length=2, max_length=80)
    cron: str = Field(pattern=r"^[\d\*/,\- ]+$", max_length=80)
    payload: dict = Field(default_factory=dict)
    enabled: bool = True


class ScheduledJobUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    cron: str | None = Field(default=None, pattern=r"^[\d\*/,\- ]+$", max_length=80)
    payload: dict | None = None
    enabled: bool | None = None


class ScheduledJobOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID | None
    name: str
    job_type: str
    cron: str
    payload: dict
    enabled: bool
    last_run_at: datetime | None
    next_run_at: datetime | None
    created_at: datetime
