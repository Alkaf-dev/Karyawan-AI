from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, EmailStr, Field

from app.schemas.common import ORMModel


class PlanOut(ORMModel):
    key: str
    name: str
    description: str
    price: Decimal
    currency: str
    interval_days: int
    limits: dict
    is_active: bool
    sort_order: int


class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    price: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=8)
    interval_days: int | None = Field(default=None, ge=1, le=366)
    limits: dict | None = None
    is_active: bool | None = None


class EntitlementsOut(BaseModel):
    plan_key: str
    plan_name: str
    status: str
    current_period_end: datetime | None
    limits: dict
    unlimited: bool
    businesses_used: int
    payment_provider: str


class SubscriptionCheckout(BaseModel):
    plan_key: str = Field(min_length=2, max_length=40)


class ProductCheckout(BaseModel):
    buyer_name: str = Field(min_length=2, max_length=200)
    buyer_email: EmailStr


class OrderOut(ORMModel):
    id: uuid.UUID
    order_number: str
    kind: str
    business_id: uuid.UUID | None
    product_id: uuid.UUID | None
    user_id: uuid.UUID | None
    plan_key: str
    buyer_name: str
    buyer_email: str
    amount: Decimal
    currency: str
    status: str
    provider: str
    payment_url: str
    paid_at: datetime | None
    expires_at: datetime | None
    meta: dict
    created_at: datetime


class StoreSettings(BaseModel):
    enabled: bool = False
    headline: str = Field(default="", max_length=200)
    payment_instructions: str = Field(default="", max_length=2000)


class StoreSettingsOut(StoreSettings):
    store_url: str
    payment_provider: str


class ProductUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=250)
    product_type: str | None = Field(default=None, max_length=60)
    description: str | None = Field(default=None, max_length=10000)
    price: Decimal | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=8)
    status: str | None = Field(default=None, pattern="^(idea|draft|active|archived)$")
    delivery_url: str | None = Field(default=None, max_length=1000)


class BillingSummary(BaseModel):
    currency: str
    active_subscriptions: int
    trialing_subscriptions: int
    paid_this_month: Decimal
    paid_all_time: Decimal
    pending_orders: int
    by_plan: dict
