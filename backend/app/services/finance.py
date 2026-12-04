from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.business import Business
from app.models.monetization import ExpenseRecord, FinancialTransaction, RevenueRecord


ZERO = Decimal("0")


def _sum_records(db: Session, model, business_ids: list[uuid.UUID] | None, **filters) -> Decimal:
    stmt = select(func.coalesce(func.sum(model.amount), 0))
    if business_ids is not None:
        stmt = stmt.where(model.business_id.in_(business_ids))
    for key, value in filters.items():
        stmt = stmt.where(getattr(model, key) == value)
    return Decimal(str(db.scalar(stmt) or 0))


class FinanceService:
    """Financial aggregation. Revenue is always segregated by its real status."""

    def __init__(self, db: Session):
        self.db = db

    def record_revenue(self, record: RevenueRecord) -> RevenueRecord:
        self.db.add(record)
        self.db.flush()
        self.db.add(
            FinancialTransaction(
                business_id=record.business_id,
                transaction_type="revenue",
                reference_id=record.id,
                amount=record.amount,
                currency=record.currency,
                occurred_at=record.recognized_at or datetime.now(timezone.utc),
                description=record.description or f"{record.source_type} revenue ({record.status})",
                created_at=datetime.now(timezone.utc),
            )
        )
        self.db.commit()
        self.db.refresh(record)
        return record

    def record_expense(self, record: ExpenseRecord) -> ExpenseRecord:
        self.db.add(record)
        self.db.flush()
        self.db.add(
            FinancialTransaction(
                business_id=record.business_id,
                transaction_type="expense",
                reference_id=record.id,
                amount=record.amount,
                currency=record.currency,
                occurred_at=record.incurred_at,
                description=record.description or f"{record.category} expense",
                created_at=datetime.now(timezone.utc),
            )
        )
        self.db.commit()
        self.db.refresh(record)
        return record

    def summary(self, business_ids: list[uuid.UUID], month: str) -> dict:
        actual = _sum_records(self.db, RevenueRecord, business_ids, status="actual", period=month)
        pending = _sum_records(self.db, RevenueRecord, business_ids, status="pending", period=month)
        estimated = _sum_records(self.db, RevenueRecord, business_ids, status="estimated", period=month)
        projected = _sum_records(self.db, RevenueRecord, business_ids, status="projected", period=month)
        expenses_paid = _sum_records(self.db, ExpenseRecord, business_ids, status="paid", period=month)
        expenses_pending = _sum_records(self.db, ExpenseRecord, business_ids, status="pending", period=month)

        gross_profit = actual - expenses_paid
        net_profit = actual - expenses_paid - expenses_pending
        roi = None
        total_cost = expenses_paid + expenses_pending
        if total_cost > 0:
            roi = ((net_profit / total_cost) * Decimal("100")).quantize(Decimal("0.01"))

        by_source: dict[str, dict] = {}
        source_rows = self.db.execute(
            select(
                RevenueRecord.source_type,
                RevenueRecord.status,
                func.coalesce(func.sum(RevenueRecord.amount), 0),
            )
            .where(RevenueRecord.business_id.in_(business_ids), RevenueRecord.period == month)
            .group_by(RevenueRecord.source_type, RevenueRecord.status)
        ).all()
        for source_type, status, amount in source_rows:
            bucket = by_source.setdefault(source_type, {"actual": "0", "pending": "0", "estimated": "0", "projected": "0"})
            bucket[status] = str(Decimal(str(amount)))

        by_status = {
            "actual": str(actual),
            "pending": str(pending),
            "estimated": str(estimated),
            "projected": str(projected),
        }

        businesses = self.db.scalars(select(Business).where(Business.id.in_(business_ids))).all()
        by_business = {}
        for business in businesses:
            business_actual = _sum_records(self.db, RevenueRecord, [business.id], status="actual", period=month)
            business_expense = _sum_records(self.db, ExpenseRecord, [business.id], status="paid", period=month)
            by_business[business.name] = {
                "currency": business.currency,
                "actual_revenue": str(business_actual),
                "expenses_paid": str(business_expense),
                "net_profit": str(business_actual - business_expense),
            }

        currencies = {b.currency for b in businesses} or {"USD"}
        currency_note = (
            "All businesses share one currency."
            if len(currencies) == 1
            else f"Amounts span multiple currencies ({', '.join(sorted(currencies))}) and are not FX-converted."
        )

        return {
            "month": month,
            "currency": ",".join(sorted(currencies)),
            "actual_revenue": actual,
            "pending_revenue": pending,
            "projected_revenue": projected,
            "estimated_revenue": estimated,
            "expenses_paid": expenses_paid,
            "expenses_pending": expenses_pending,
            "gross_profit": gross_profit,
            "net_profit": net_profit,
            "roi_percent": roi,
            "by_source": by_source,
            "by_business": by_business,
            "by_status": by_status,
            "note": (
                "Actual revenue includes only records marked 'actual'. Estimated/projected amounts are "
                "never treated as income. " + currency_note
            ),
        }

    def trend(self, business_ids: list[uuid.UUID], months: int = 12) -> list[dict]:
        rows = self.db.execute(
            select(
                RevenueRecord.period,
                RevenueRecord.status,
                func.coalesce(func.sum(RevenueRecord.amount), 0),
            )
            .where(RevenueRecord.business_id.in_(business_ids))
            .group_by(RevenueRecord.period, RevenueRecord.status)
            .order_by(RevenueRecord.period.desc())
            .limit(months * 4)
        ).all()
        expense_rows = dict(
            self.db.execute(
                select(ExpenseRecord.period, func.coalesce(func.sum(ExpenseRecord.amount), 0))
                .where(ExpenseRecord.business_id.in_(business_ids), ExpenseRecord.status == "paid")
                .group_by(ExpenseRecord.period)
            ).all()
        )
        buckets: dict[str, dict] = {}
        for period, status, amount in rows:
            bucket = buckets.setdefault(
                period,
                {"period": period, "actual": "0", "pending": "0", "estimated": "0", "projected": "0", "expenses": "0"},
            )
            bucket[status] = str(Decimal(str(amount)))
        for period, bucket in buckets.items():
            bucket["expenses"] = str(Decimal(str(expense_rows.get(period, 0))))
            bucket["net_profit"] = str(
                Decimal(bucket["actual"]) - Decimal(bucket["expenses"])
            )
        return sorted(buckets.values(), key=lambda b: b["period"], reverse=True)[:months]
