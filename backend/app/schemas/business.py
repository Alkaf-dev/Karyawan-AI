from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class BusinessCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=2000)
    niche: str = Field(default="", max_length=200)
    currency: str = Field(default="USD", max_length=8)
    timezone: str = Field(default="UTC", max_length=64)
    status: str = Field(default="draft", max_length=30)


class BusinessUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    niche: str | None = Field(default=None, max_length=200)
    status: str | None = Field(default=None, max_length=30)
    currency: str | None = Field(default=None, max_length=8)
    timezone: str | None = Field(default=None, max_length=64)
    policy: dict | None = None


class BusinessOut(ORMModel):
    id: uuid.UUID
    name: str
    slug: str
    description: str
    niche: str
    status: str
    currency: str
    timezone: str
    owner_id: uuid.UUID
    policy: dict
    created_at: datetime
    updated_at: datetime


class MemberCreate(BaseModel):
    user_id: uuid.UUID
    member_role: str = Field(default="viewer", max_length=30)


class MemberOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    user_id: uuid.UUID
    member_role: str
    created_at: datetime


class GoalCreate(BaseModel):
    title: str = Field(min_length=2, max_length=250)
    description: str = Field(default="", max_length=2000)
    goal_type: str = Field(default="growth", max_length=50)
    target_value: Decimal | None = None
    unit: str = Field(default="count", max_length=40)
    period: str = Field(default="monthly", max_length=20)
    due_date: date | None = None


class GoalUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    target_value: Decimal | None = None
    current_value: Decimal | None = None
    status: str | None = None
    due_date: date | None = None


class GoalOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    title: str
    description: str
    goal_type: str
    target_value: Decimal | None
    current_value: Decimal
    unit: str
    period: str
    due_date: date | None
    status: str
    created_at: datetime


class BudgetUpsert(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    total_amount: Decimal = Field(default=Decimal("0"), ge=0)
    ai_budget: Decimal = Field(default=Decimal("0"), ge=0)
    content_budget: Decimal = Field(default=Decimal("0"), ge=0)
    ads_budget: Decimal = Field(default=Decimal("0"), ge=0)
    currency: str = Field(default="USD", max_length=8)


class BudgetOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    month: str
    currency: str
    total_amount: Decimal
    ai_budget: Decimal
    content_budget: Decimal
    ads_budget: Decimal
    spent_amount: Decimal
    ai_spent: Decimal
    status: str
    created_at: datetime


class BrandCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    tagline: str = Field(default="", max_length=300)
    description: str = Field(default="", max_length=3000)
    tone_of_voice: str = Field(default="", max_length=1000)
    target_audience: str = Field(default="", max_length=1000)
    visual_identity: dict = Field(default_factory=dict)
    guidelines: str = Field(default="", max_length=5000)
    is_primary: bool = True


class BrandOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    tagline: str
    description: str
    tone_of_voice: str
    target_audience: str
    visual_identity: dict
    guidelines: str
    is_primary: bool
    created_at: datetime


class SettingUpsert(BaseModel):
    value: dict = Field(default_factory=dict)
