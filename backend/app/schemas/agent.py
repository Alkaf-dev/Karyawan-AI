from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class DepartmentOut(ORMModel):
    id: uuid.UUID
    key: str
    name: str
    description: str
    order_index: int


class AgentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    role_key: str = Field(min_length=2, max_length=100)
    role_title: str = Field(min_length=2, max_length=160)
    business_id: uuid.UUID | None = None
    department_key: str | None = None
    description: str = Field(default="", max_length=2000)
    seniority: str = Field(default="specialist", max_length=40)
    permission_level: int = Field(default=1, ge=1, le=3)
    provider: str = Field(default="", max_length=40)
    model: str = Field(default="", max_length=120)
    temperature: Decimal = Field(default=Decimal("0.4"), ge=0, le=2)
    system_prompt: str = Field(default="", max_length=20000)
    capabilities: list[str] = Field(default_factory=list)
    config: dict = Field(default_factory=dict)
    reports_to_role_key: str | None = None


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    role_title: str | None = Field(default=None, max_length=160)
    description: str | None = Field(default=None, max_length=2000)
    status: str | None = Field(default=None, max_length=30)
    permission_level: int | None = Field(default=None, ge=1, le=3)
    provider: str | None = Field(default=None, max_length=40)
    model: str | None = Field(default=None, max_length=120)
    temperature: Decimal | None = Field(default=None, ge=0, le=2)
    system_prompt: str | None = Field(default=None, max_length=20000)
    capabilities: list[str] | None = None
    config: dict | None = None


class AgentOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID | None
    department_id: uuid.UUID | None
    name: str
    role_key: str
    role_title: str
    description: str
    seniority: str
    status: str
    permission_level: int
    reports_to_role_key: str | None
    provider: str
    model: str
    temperature: Decimal
    capabilities: list
    config: dict
    max_tasks_per_run: int
    created_at: datetime


class AssignmentCreate(BaseModel):
    business_id: uuid.UUID
    responsibility: str = Field(default="", max_length=500)


class AssignmentOut(ORMModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    business_id: uuid.UUID
    responsibility: str
    is_active: bool


class MemoryCreate(BaseModel):
    business_id: uuid.UUID | None = None
    layer: str = Field(default="long_term", max_length=30)
    memory_type: str = Field(default="insight", max_length=60)
    content: str = Field(min_length=2, max_length=20000)
    meta: dict = Field(default_factory=dict)
    importance: int = Field(default=1, ge=1, le=10)


class MemoryOut(ORMModel):
    id: uuid.UUID
    agent_id: uuid.UUID | None
    business_id: uuid.UUID | None
    layer: str
    memory_type: str
    content: str
    meta: dict
    importance: int
    created_at: datetime


class AgentMessageOut(ORMModel):
    id: uuid.UUID
    sender_agent_id: uuid.UUID | None
    recipient_agent_id: uuid.UUID | None
    business_id: uuid.UUID | None
    task_id: uuid.UUID | None
    message_type: str
    payload: dict
    execution_status: str
    created_at: datetime


class ExecutionLogOut(ORMModel):
    id: uuid.UUID
    agent_id: uuid.UUID | None
    business_id: uuid.UUID | None
    task_id: uuid.UUID | None
    workflow_run_id: uuid.UUID | None
    step: str
    status: str
    input_summary: str
    output_summary: str
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal
    error: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int
    meta: dict


class PerformanceOut(ORMModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    business_id: uuid.UUID | None
    period: str
    tasks_completed: int
    tasks_failed: int
    avg_duration_ms: int
    total_cost_usd: Decimal
    quality_score: Decimal
    business_impact_score: Decimal
    updated_at: datetime
