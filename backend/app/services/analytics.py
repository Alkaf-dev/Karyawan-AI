from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.agent import AgentExecutionLog, AIAgent
from app.models.business import Business, BusinessBudget, BusinessMember
from app.models.content import ContentProject
from app.models.monetization import ExpenseRecord, RevenueRecord
from app.models.social import SocialAccount, SocialPost, SocialPostPlatform
from app.models.workflow import ApprovalRequest, Task
from app.services.finance import FinanceService


class AnalyticsService:
    def __init__(self, db: Session, user):
        self.db = db
        self.user = user

    def accessible_business_ids(self) -> list[uuid.UUID]:
        if self.user.is_superuser:
            return list(
                self.db.scalars(select(Business.id).where(Business.deleted_at.is_(None))).all()
            )
        owned = set(self.db.scalars(select(Business.id).where(Business.owner_id == self.user.id)).all())
        member = set(
            self.db.scalars(
                select(BusinessMember.business_id).where(BusinessMember.user_id == self.user.id)
            ).all()
        )
        return list({b for b in owned.union(member) if self.db.get(Business, b) and self.db.get(Business, b).deleted_at is None})

    def dashboard(self, business_ids: list[uuid.UUID] | None = None) -> dict:
        business_ids = business_ids if business_ids is not None else self.accessible_business_ids()
        month = datetime.now(timezone.utc).strftime("%Y-%m")
        now = datetime.now(timezone.utc)

        businesses_total = len(business_ids)
        businesses_active = len(
            self.db.scalars(
                select(Business.id).where(Business.id.in_(business_ids), Business.status == "active")
            ).all()
        ) if business_ids else 0

        agents_total = len(
            self.db.scalars(
                select(AIAgent.id).where(
                    (AIAgent.business_id.is_(None)) | (AIAgent.business_id.in_(business_ids))
                )
            ).all()
        ) if business_ids else len(self.db.scalars(select(AIAgent.id)).all())
        agents_busy = len(
            self.db.scalars(
                select(Task.assigned_agent_id).where(
                    Task.business_id.in_(business_ids),
                    Task.status.in_(["running", "assigned", "awaiting_approval"]),
                    Task.assigned_agent_id.isnot(None),
                )
            ).all()
        ) if business_ids else 0

        def task_count(status: str) -> int:
            if not business_ids:
                return 0
            return int(
                self.db.scalar(
                    select(func.count(Task.id)).where(Task.business_id.in_(business_ids), Task.status == status)
                )
                or 0
            )

        connected_accounts = int(
            self.db.scalar(
                select(func.count(SocialAccount.id)).where(
                    SocialAccount.business_id.in_(business_ids), SocialAccount.status == "connected"
                )
            )
            or 0
        ) if business_ids else 0
        from app.models.social import SocialPost

        published_content = int(
            self.db.scalar(
                select(func.count(SocialPostPlatform.id))
                .join(SocialPost, SocialPost.id == SocialPostPlatform.social_post_id)
                .where(
                    SocialPostPlatform.status == "published",
                    SocialPost.business_id.in_(business_ids),
                )
            )
            or 0
        ) if business_ids else 0
        followers_total = int(
            self.db.scalar(
                select(func.coalesce(func.sum(SocialAccount.followers), 0)).where(
                    SocialAccount.business_id.in_(business_ids)
                )
            )
            or 0
        ) if business_ids else 0

        finance = FinanceService(self.db).summary(business_ids, month) if business_ids else None
        budget_consumption = None
        if business_ids:
            budgets = self.db.scalars(
                select(BusinessBudget).where(
                    BusinessBudget.business_id.in_(business_ids), BusinessBudget.month == month
                )
            ).all()
            total_budget = sum((b.ai_budget for b in budgets), Decimal("0"))
            total_spent = sum((b.ai_spent for b in budgets), Decimal("0"))
            if total_budget > 0:
                budget_consumption = (total_spent / total_budget * Decimal("100")).quantize(Decimal("0.01"))

        approvals_pending = int(
            self.db.scalar(
                select(func.count(ApprovalRequest.id)).where(
                    ApprovalRequest.business_id.in_(business_ids), ApprovalRequest.status == "pending"
                )
            )
            or 0
        ) if business_ids else 0

        recent_logs = self.db.execute(
            select(AgentExecutionLog, AIAgent.name)
            .join(AIAgent, AIAgent.id == AgentExecutionLog.agent_id)
            .where(AgentExecutionLog.business_id.in_(business_ids))
            .order_by(AgentExecutionLog.started_at.desc())
            .limit(12)
        ).all() if business_ids else []
        recent_activity = [
            {
                "agent": name,
                "step": log.step,
                "status": log.status,
                "summary": log.output_summary[:200],
                "at": log.started_at.isoformat(),
            }
            for log, name in recent_logs
        ]

        return {
            "businesses_total": businesses_total,
            "businesses_active": businesses_active,
            "agents_total": agents_total,
            "agents_busy": agents_busy,
            "tasks_completed": task_count("completed"),
            "tasks_failed": task_count("failed"),
            "tasks_running": task_count("running"),
            "connected_accounts": connected_accounts,
            "published_content": published_content,
            "followers_total": followers_total,
            "actual_revenue": finance["actual_revenue"] if finance else Decimal("0"),
            "estimated_revenue": finance["estimated_revenue"] if finance else Decimal("0"),
            "pending_revenue": finance["pending_revenue"] if finance else Decimal("0"),
            "expenses": finance["expenses_paid"] if finance else Decimal("0"),
            "net_profit": finance["net_profit"] if finance else Decimal("0"),
            "budget_consumption_percent": budget_consumption,
            "approvals_pending": approvals_pending,
            "recent_activity": recent_activity,
            "currency_note": finance["note"] if finance else "No businesses yet.",
        }

    def ai_performance(self, business_ids: list[uuid.UUID]) -> list[dict]:
        if not business_ids:
            return []
        rows = self.db.execute(
            select(
                AIAgent.id,
                AIAgent.name,
                AIAgent.role_title,
                func.count(AgentExecutionLog.id),
                func.coalesce(func.sum(AgentExecutionLog.cost_usd), 0),
                func.coalesce(func.avg(AgentExecutionLog.duration_ms), 0),
                func.sum(case((AgentExecutionLog.status == "success", 1), else_=0)),
            )
            .join(AgentExecutionLog, AgentExecutionLog.agent_id == AIAgent.id)
            .where(AgentExecutionLog.business_id.in_(business_ids))
            .group_by(AIAgent.id, AIAgent.name, AIAgent.role_title)
            .order_by(func.count(AgentExecutionLog.id).desc())
            .limit(50)
        ).all()
        return [
            {
                "agent_id": str(agent_id),
                "name": name,
                "role": role,
                "executions": executions,
                "cost_usd": str(Decimal(str(cost))),
                "avg_duration_ms": int(avg_duration or 0),
                "success_rate": round((successes or 0) / executions * 100, 2) if executions else 0,
            }
            for agent_id, name, role, executions, cost, avg_duration, successes in rows
        ]

    def content_performance(self, business_ids: list[uuid.UUID]) -> dict:
        if not business_ids:
            return {"projects": 0, "by_status": {}, "published_posts": 0}
        by_status = {
            status: count
            for status, count in self.db.execute(
                select(ContentProject.status, func.count(ContentProject.id))
                .where(ContentProject.business_id.in_(business_ids))
                .group_by(ContentProject.status)
            ).all()
        }
        from app.models.social import SocialPost

        published = int(
            self.db.scalar(
                select(func.count(SocialPostPlatform.id))
                .join(SocialPost, SocialPost.id == SocialPostPlatform.social_post_id)
                .where(
                    SocialPostPlatform.status == "published",
                    SocialPost.business_id.in_(business_ids),
                )
            )
            or 0
        )
        return {"projects": sum(by_status.values()), "by_status": by_status, "published_posts": published}
