from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class ProviderOut(ORMModel):
    id: uuid.UUID
    key: str
    name: str
    base_url: str
    is_enabled: bool
    priority: int


class ModelOut(ORMModel):
    id: uuid.UUID
    provider_id: uuid.UUID
    name: str
    display_name: str
    capabilities: list
    input_cost_per_1k: Decimal
    output_cost_per_1k: Decimal
    context_window: int
    is_default: bool
    enabled: bool


class UsageOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID | None
    agent_id: uuid.UUID | None
    task_id: uuid.UUID | None
    provider: str
    model: str
    request_type: str
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    latency_ms: int
    status: str
    error: str
    created_at: datetime


class IntegrationOut(ORMModel):
    id: uuid.UUID
    key: str
    name: str
    category: str
    status: str
    config: dict
    last_checked_at: datetime | None
    notes: str


class IntegrationLogOut(ORMModel):
    id: uuid.UUID
    integration_key: str
    business_id: uuid.UUID | None
    action: str
    status: str
    message: str
    response_summary: dict
    created_at: datetime


class ProviderKeyUpdate(BaseModel):
    api_key: str = Field(min_length=8, max_length=500)


class ProviderTestRequest(BaseModel):
    provider: str = Field(default="", max_length=60)
    model: str = Field(default="", max_length=160)
    prompt: str = Field(default="Reply with the single word: ok", max_length=500)


class CommandRequest(BaseModel):
    command: str = Field(min_length=3, max_length=4000)
    business_id: uuid.UUID | None = None
    auto_execute: bool = True


class CommandResponse(BaseModel):
    command_id: uuid.UUID
    interpreted_type: str
    task_ids: list[uuid.UUID]
    workflow_run_id: uuid.UUID | None
    status: str
    summary: str
    business_id: uuid.UUID | None = None


class DashboardStats(BaseModel):
    businesses_total: int
    businesses_active: int
    agents_total: int
    agents_busy: int
    tasks_completed: int
    tasks_failed: int
    tasks_running: int
    connected_accounts: int
    published_content: int
    followers_total: int
    actual_revenue: Decimal
    estimated_revenue: Decimal
    pending_revenue: Decimal
    expenses: Decimal
    net_profit: Decimal
    budget_consumption_percent: Decimal | None
    approvals_pending: int
    recent_activity: list[dict]
    currency_note: str
