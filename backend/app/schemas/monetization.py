from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class PartnerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    website: str = Field(default="", max_length=500)
    program_url: str = Field(default="", max_length=1000)
    commission_note: str = Field(default="", max_length=500)
    cookie_days: int | None = Field(default=None, ge=0)


class PartnerOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    website: str
    program_url: str
    status: str
    commission_note: str
    cookie_days: int | None
    created_at: datetime


class LinkCreate(BaseModel):
    partner_id: uuid.UUID
    label: str = Field(min_length=2, max_length=200)
    destination_url: str = Field(min_length=5, max_length=1500)
    platform: str = Field(default="", max_length=60)
    content_project_id: uuid.UUID | None = None


class LinkOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    partner_id: uuid.UUID
    label: str
    destination_url: str
    tracking_url: str
    platform: str
    created_at: datetime


class ConversionCreate(BaseModel):
    external_id: str = Field(default="", max_length=200)
    amount: Decimal = Field(ge=0)
    commission: Decimal = Field(default=Decimal("0"), ge=0)
    currency: str = Field(default="USD", max_length=8)
    status: str = Field(default="pending", max_length=30)


class ConversionOut(ORMModel):
    id: uuid.UUID
    link_id: uuid.UUID
    external_id: str
    amount: Decimal
    commission: Decimal
    currency: str
    status: str
    converted_at: datetime
    recorded_at: datetime


class SponsorshipCreate(BaseModel):
    sponsor_name: str = Field(min_length=2, max_length=200)
    contact_name: str = Field(default="", max_length=200)
    contact_email: str = Field(default="", max_length=320)
    value_estimate: Decimal | None = Field(default=None, ge=0)
    currency: str = Field(default="USD", max_length=8)
    notes: str = Field(default="", max_length=10000)


class SponsorshipOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    sponsor_name: str
    contact_name: str
    contact_email: str
    proposal_status: str
    value_estimate: Decimal | None
    currency: str
    status: str
    notes: str
    requires_approval: bool
    created_at: datetime


class ProductCreate(BaseModel):
    name: str = Field(min_length=2, max_length=250)
    product_type: str = Field(default="ebook", max_length=60)
    description: str = Field(default="", max_length=10000)
    price: Decimal = Field(default=Decimal("0"), ge=0)
    currency: str = Field(default="USD", max_length=8)
    delivery_url: str = Field(default="", max_length=1000)


class ProductOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    product_type: str
    description: str
    price: Decimal
    currency: str
    status: str
    delivery_url: str
    created_at: datetime


class SaleCreate(BaseModel):
    buyer_email: str = Field(default="", max_length=320)
    amount: Decimal = Field(ge=0)
    currency: str = Field(default="USD", max_length=8)
    status: str = Field(default="pending", max_length=30)
    external_order_id: str = Field(default="", max_length=200)


class SaleOut(ORMModel):
    id: uuid.UUID
    digital_product_id: uuid.UUID
    business_id: uuid.UUID
    buyer_email: str
    amount: Decimal
    currency: str
    status: str
    external_order_id: str
    sold_at: datetime


class RevenueCreate(BaseModel):
    source_type: str = Field(pattern="^(advertising|affiliate|digital_product|sponsorship|other)$")
    source_id: uuid.UUID | None = None
    description: str = Field(default="", max_length=500)
    amount: Decimal = Field(ge=0)
    currency: str = Field(default="USD", max_length=8)
    status: str = Field(default="actual", pattern="^(actual|pending|estimated|projected)$")
    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    recognized_at: datetime | None = None
    meta: dict = Field(default_factory=dict)


class RevenueOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    source_type: str
    source_id: uuid.UUID | None
    description: str
    amount: Decimal
    currency: str
    status: str
    recognized_at: datetime | None
    period: str
    meta: dict
    created_at: datetime


class ExpenseCreate(BaseModel):
    category: str = Field(default="other", max_length=60)
    description: str = Field(default="", max_length=500)
    amount: Decimal = Field(ge=0)
    currency: str = Field(default="USD", max_length=8)
    status: str = Field(default="paid", pattern="^(paid|pending)$")
    period: str = Field(pattern=r"^\d{4}-\d{2}$")
    incurred_at: datetime | None = None
    meta: dict = Field(default_factory=dict)


class ExpenseOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    category: str
    description: str
    amount: Decimal
    currency: str
    status: str
    incurred_at: datetime
    period: str
    meta: dict
    created_at: datetime


class FinancialSummary(BaseModel):
    month: str
    currency: str
    actual_revenue: Decimal
    pending_revenue: Decimal
    projected_revenue: Decimal
    estimated_revenue: Decimal
    expenses_paid: Decimal
    expenses_pending: Decimal
    gross_profit: Decimal
    net_profit: Decimal
    roi_percent: Decimal | None
    by_source: dict
    by_business: dict
    by_status: dict
    note: str
