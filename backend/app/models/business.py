from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, JSON, Numeric, String, Uuid, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, SoftDeleteMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Business(UUIDPrimaryKeyMixin, TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "businesses"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(2000), default="")
    niche: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(30), default="draft", index=True)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    owner_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    policy: Mapped[dict] = mapped_column(JSON, default=dict)


class BusinessMember(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "business_members"
    __table_args__ = (UniqueConstraint("business_id", "user_id", name="uq_business_member"),)

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    member_role: Mapped[str] = mapped_column(String(30), default="viewer")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)


class BusinessGoal(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "business_goals"

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(250), nullable=False)
    description: Mapped[str] = mapped_column(String(2000), default="")
    goal_type: Mapped[str] = mapped_column(String(50), default="growth")
    target_value: Mapped[Decimal | None] = mapped_column(Numeric(16, 2), nullable=True)
    current_value: Mapped[Decimal] = mapped_column(Numeric(16, 2), default=Decimal("0"))
    unit: Mapped[str] = mapped_column(String(40), default="count")
    period: Mapped[str] = mapped_column(String(20), default="monthly")
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="active", index=True)


class BusinessBudget(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "business_budgets"
    __table_args__ = (UniqueConstraint("business_id", "month", name="uq_business_budget_month"),)

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    month: Mapped[str] = mapped_column(String(7), nullable=False, index=True)
    currency: Mapped[str] = mapped_column(String(8), default="USD")
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    ai_budget: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    content_budget: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    ads_budget: Mapped[Decimal] = mapped_column(Numeric(14, 2), default=Decimal("0"))
    # 6 decimals: per-call AI costs are fractions of a cent and must not round to zero.
    spent_amount: Mapped[Decimal] = mapped_column(Numeric(14, 6), default=Decimal("0"))
    ai_spent: Mapped[Decimal] = mapped_column(Numeric(14, 6), default=Decimal("0"))
    status: Mapped[str] = mapped_column(String(30), default="active")


class BusinessSetting(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "business_settings"
    __table_args__ = (UniqueConstraint("business_id", "key", name="uq_business_setting"),)

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[dict] = mapped_column(JSON, default=dict)


class BusinessBrand(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "business_brands"

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    tagline: Mapped[str] = mapped_column(String(300), default="")
    description: Mapped[str] = mapped_column(String(3000), default="")
    tone_of_voice: Mapped[str] = mapped_column(String(1000), default="")
    target_audience: Mapped[str] = mapped_column(String(1000), default="")
    visual_identity: Mapped[dict] = mapped_column(JSON, default=dict)
    guidelines: Mapped[str] = mapped_column(String(5000), default="")
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True)
