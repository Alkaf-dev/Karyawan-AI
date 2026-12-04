from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import BudgetExceededError
from app.models.business import BusinessBudget
from app.services.audit import notify


class BudgetService:
    """Enforces CEO-configured monthly budgets before discretionary AI spend."""

    THRESHOLDS = ((Decimal("100"), "critical"), (Decimal("90"), "critical"), (Decimal("75"), "warning"), (Decimal("50"), "info"))

    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def current_month() -> str:
        return datetime.now(timezone.utc).strftime("%Y-%m")

    def get_budget(self, business_id: uuid.UUID, month: str | None = None) -> BusinessBudget | None:
        month = month or self.current_month()
        return self.db.scalar(
            select(BusinessBudget).where(
                BusinessBudget.business_id == business_id, BusinessBudget.month == month
            )
        )

    def consumption(self, budget: BusinessBudget) -> Decimal:
        if budget.ai_budget <= 0:
            return Decimal("0")
        return (budget.ai_spent / budget.ai_budget * Decimal("100")).quantize(Decimal("0.01"))

    def check_can_spend(self, business_id: uuid.UUID, estimated_cost: Decimal) -> None:
        budget = self.get_budget(business_id)
        if budget is None:
            raise BudgetExceededError(
                "No budget configured for this business/month. The CEO must configure a budget before AI spend.",
                details={"month": self.current_month(), "status": "budget_not_configured"},
            )
        if budget.ai_budget <= 0:
            raise BudgetExceededError(
                "AI budget is zero for this business/month.", details={"month": budget.month}
            )
        projected = budget.ai_spent + estimated_cost
        if projected > budget.ai_budget:
            raise BudgetExceededError(
                "Estimated AI cost would exceed the monthly AI budget.",
                details={
                    "month": budget.month,
                    "ai_budget": str(budget.ai_budget),
                    "ai_spent": str(budget.ai_spent),
                    "estimated_cost": str(estimated_cost),
                },
            )

    def record_ai_spend(self, business_id: uuid.UUID, cost: Decimal, reason: str = "") -> None:
        if cost <= 0:
            return
        budget = self.get_budget(business_id)
        if budget is None:
            notify(
                self.db,
                title="AI spend outside budget",
                message=f"${cost} spent but no budget exists for {self.current_month()}.",
                severity="warning",
                business_id=business_id,
                meta={"reason": reason, "estimated_cost": str(cost)},
            )
            self.db.commit()
            return
        previous_pct = self.consumption(budget)
        budget.ai_spent = (budget.ai_spent or Decimal("0")) + cost
        budget.spent_amount = (budget.spent_amount or Decimal("0")) + cost
        current_pct = self.consumption(budget)
        for threshold, severity in self.THRESHOLDS:
            if previous_pct < threshold <= current_pct:
                notify(
                    self.db,
                    title=f"AI budget {threshold}% consumed",
                    message=(
                        f"Business budget for {budget.month} has reached {current_pct}% of the AI allocation."
                    ),
                    severity=severity,
                    business_id=business_id,
                    meta={"month": budget.month, "percent": str(current_pct)},
                )
        self.db.commit()

    def summary(self, business_id: uuid.UUID) -> dict:
        budget = self.get_budget(business_id)
        if not budget:
            return {
                "status": "budget_not_configured",
                "month": self.current_month(),
                "ai_budget": "0",
                "ai_spent": "0",
                "consumption_percent": "0",
            }
        pct = self.consumption(budget)
        state = "ok"
        if pct >= 100:
            state = "exhausted"
        elif pct >= 90:
            state = "critical"
        elif pct >= 75:
            state = "warning"
        elif pct >= 50:
            state = "watch"
        return {
            "status": state,
            "month": budget.month,
            "ai_budget": str(budget.ai_budget),
            "ai_spent": str(budget.ai_spent),
            "total_amount": str(budget.total_amount),
            "spent_amount": str(budget.spent_amount),
            "consumption_percent": str(pct),
        }
