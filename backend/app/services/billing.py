"""SaaS plans, subscriptions and plan-limit enforcement."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import PermissionDeniedError
from app.models.billing import Plan, Subscription
from app.models.business import Business
from app.models.user import User
from app.services.audit import notify

DEFAULT_PLANS: list[dict] = [
    {
        "key": "free",
        "name": "Free",
        "description": "Try one business with a small AI budget. Manual runs only.",
        "price": Decimal("0"),
        "limits": {"max_businesses": 1, "max_ai_budget_usd": "1", "autopilot": False},
        "sort_order": 0,
    },
    {
        "key": "starter",
        "name": "Starter",
        "description": "Daily content autopilot for up to 3 businesses.",
        "price": Decimal("99000"),
        "limits": {"max_businesses": 3, "max_ai_budget_usd": "10", "autopilot": True},
        "sort_order": 1,
    },
    {
        "key": "pro",
        "name": "Pro",
        "description": "Up to 10 businesses with a larger monthly AI budget.",
        "price": Decimal("299000"),
        "limits": {"max_businesses": 10, "max_ai_budget_usd": "40", "autopilot": True},
        "sort_order": 2,
    },
]

UNLIMITED = {"max_businesses": None, "max_ai_budget_usd": None, "autopilot": True}


def ensure_plans(db: Session) -> None:
    """Create default plans once. Existing rows are never overwritten (admins may edit them)."""
    for spec in DEFAULT_PLANS:
        if db.scalar(select(Plan).where(Plan.key == spec["key"])):
            continue
        db.add(Plan(currency="IDR", interval_days=30, is_active=True, **spec))
    db.commit()


@dataclass
class Entitlements:
    plan_key: str
    plan_name: str
    status: str
    current_period_end: datetime | None
    limits: dict
    unlimited: bool = False

    @property
    def max_businesses(self) -> int | None:
        value = self.limits.get("max_businesses")
        return None if value is None else int(value)

    @property
    def max_ai_budget(self) -> Decimal | None:
        value = self.limits.get("max_ai_budget_usd")
        return None if value is None else Decimal(str(value))

    @property
    def autopilot(self) -> bool:
        return bool(self.limits.get("autopilot", False))


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class BillingService:
    def __init__(self, db: Session):
        self.db = db

    # ----- plans -----
    def plans(self, *, active_only: bool = True) -> list[Plan]:
        stmt = select(Plan).order_by(Plan.sort_order.asc(), Plan.price.asc())
        if active_only:
            stmt = stmt.where(Plan.is_active.is_(True))
        return list(self.db.scalars(stmt).all())

    def plan(self, key: str) -> Plan | None:
        return self.db.scalar(select(Plan).where(Plan.key == key))

    # ----- subscriptions -----
    def subscription(self, user: User, *, create: bool = True) -> Subscription | None:
        sub = self.db.scalar(select(Subscription).where(Subscription.user_id == user.id))
        if sub is None and create:
            sub = Subscription(user_id=user.id, plan_key="free", status="active")
            self.db.add(sub)
            self.db.commit()
            self.db.refresh(sub)
        return sub

    def start_trial(self, user: User) -> Subscription:
        sub = self.subscription(user)
        plan = self.plan(settings.trial_plan_key)
        if plan and settings.trial_days > 0:
            sub.plan_key = plan.key
            sub.status = "trialing"
            sub.current_period_end = datetime.now(timezone.utc) + timedelta(days=settings.trial_days)
            self.db.add(sub)
            self.db.commit()
            self.db.refresh(sub)
        return sub

    def entitlements(self, user: User) -> Entitlements:
        if user.is_superuser:
            return Entitlements("unlimited", "Platform owner", "active", None, dict(UNLIMITED), True)
        sub = self.subscription(user)
        now = datetime.now(timezone.utc)
        period_end = _aware(sub.current_period_end)
        live = sub.status in {"active", "trialing"} and (period_end is None or period_end > now)
        plan_key = sub.plan_key if live else "free"
        plan = self.plan(plan_key) or self.plan("free")
        limits = dict(plan.limits or {}) if plan else {"max_businesses": 1, "autopilot": False}
        return Entitlements(
            plan_key=plan.key if plan else "free",
            plan_name=plan.name if plan else "Free",
            status=sub.status if live else "expired" if sub.plan_key != "free" else "active",
            current_period_end=period_end,
            limits=limits,
        )

    def activate(self, user_id, plan_key: str, *, days: int) -> Subscription:
        """Extend (or start) a paid period. Called only after a verified payment."""
        sub = self.db.scalar(select(Subscription).where(Subscription.user_id == user_id))
        if sub is None:
            sub = Subscription(user_id=user_id, plan_key=plan_key, status="active")
            self.db.add(sub)
        now = datetime.now(timezone.utc)
        period_end = _aware(sub.current_period_end)
        same_paid_plan = sub.plan_key == plan_key and sub.status in {"active", "trialing"}
        start = period_end if same_paid_plan and period_end and period_end > now else now
        sub.plan_key = plan_key
        sub.status = "active"
        sub.current_period_end = start + timedelta(days=days)
        sub.reminder_sent_at = None
        self.db.add(sub)
        self.db.flush()
        return sub

    # ----- enforcement -----
    def owned_business_count(self, user: User) -> int:
        return int(
            self.db.scalar(
                select(func.count(Business.id)).where(
                    Business.owner_id == user.id, Business.deleted_at.is_(None)
                )
            )
            or 0
        )

    def assert_can_create_business(self, user: User) -> None:
        ent = self.entitlements(user)
        limit = ent.max_businesses
        if limit is not None and self.owned_business_count(user) >= limit:
            raise PermissionDeniedError(
                f"Your {ent.plan_name} plan allows {limit} business(es). Upgrade to add more.",
                details={"reason": "plan_limit", "limit": "max_businesses", "plan": ent.plan_key},
            )

    def assert_ai_budget_allowed(self, user: User, ai_budget: Decimal) -> None:
        ent = self.entitlements(user)
        cap = ent.max_ai_budget
        if cap is not None and ai_budget > cap:
            raise PermissionDeniedError(
                f"Your {ent.plan_name} plan allows a monthly AI budget up to ${cap}. Upgrade for more.",
                details={"reason": "plan_limit", "limit": "max_ai_budget_usd", "plan": ent.plan_key},
            )

    def assert_autopilot_allowed(self, user: User) -> None:
        ent = self.entitlements(user)
        if not ent.autopilot:
            raise PermissionDeniedError(
                f"Content autopilot is not included in the {ent.plan_name} plan. Upgrade to enable it.",
                details={"reason": "plan_limit", "limit": "autopilot", "plan": ent.plan_key},
            )

    def business_owner_has_autopilot(self, business: Business) -> bool:
        owner = self.db.get(User, business.owner_id)
        return bool(owner and owner.is_active and self.entitlements(owner).autopilot)

    # ----- maintenance (scheduled) -----
    def expire_and_remind(self) -> dict:
        now = datetime.now(timezone.utc)
        expired = 0
        reminded = 0
        subs = self.db.scalars(
            select(Subscription).where(
                Subscription.status.in_(["active", "trialing"]),
                Subscription.current_period_end.is_not(None),
            )
        ).all()
        for sub in subs:
            period_end = _aware(sub.current_period_end)
            if period_end <= now:
                sub.status = "expired"
                expired += 1
                notify(
                    self.db,
                    user_id=sub.user_id,
                    severity="warning",
                    title="Your subscription has ended",
                    message="Your workspace is now on the Free plan. Renew from the Billing page to restore limits.",
                    meta={"plan": sub.plan_key},
                )
            elif period_end - now <= timedelta(days=3) and sub.reminder_sent_at is None:
                sub.reminder_sent_at = now
                reminded += 1
                notify(
                    self.db,
                    user_id=sub.user_id,
                    severity="info",
                    title="Your subscription renews soon",
                    message=f"Your {sub.plan_key} plan ends on {period_end:%Y-%m-%d}. Renew from the Billing page.",
                    meta={"plan": sub.plan_key},
                )
            self.db.add(sub)
        self.db.commit()
        return {"expired": expired, "reminded": reminded}
