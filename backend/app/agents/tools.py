"""Deterministic internal tools. These produce grounded outputs from database
records without any LLM and are therefore safe to run when providers are absent."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.agent import AIAgent, AgentExecutionLog
from app.models.business import BusinessBudget, BusinessGoal
from app.models.monetization import ExpenseRecord
from app.models.social import SocialAccount
from app.models.workflow import ApprovalRequest, Task
from app.models.youtube import YouTubeChannel, YouTubeVideoAnalytics, YouTubeVideo
from app.services.budget import BudgetService
from app.services.finance import FinanceService

DETERMINISTIC_TASK_TYPES = {
    "budget_check",
    "operations",
    "financial_report",
    "profitability",
    "revenue_analysis",
    "expense_analysis",
    "executive_report",
    "youtube_analytics",
    "platform_policy",
    "compliance",
    "technical_qa",
    "analytics_review",
}


def _result(summary: str, deliverable: str, key_points: list[str], recommendations: list[str], assumptions: list[str] | None = None) -> dict:
    return {
        "summary": summary,
        "deliverable": deliverable,
        "key_points": key_points,
        "recommendations": recommendations,
        "assumptions": assumptions or [],
        "sources": [],
        "confidence": "high",
        "tool": "deterministic_internal",
    }


def run_deterministic_tool(db: Session, task: Task, task_input: dict) -> dict | None:
    task_type = task.task_type
    business_id = task.business_id
    month = task_input.get("month") or datetime.now(timezone.utc).strftime("%Y-%m")
    finance = FinanceService(db)

    if task_type == "budget_check":
        summary = BudgetService(db).summary(business_id)
        deliverable = (
            f"Budget month {summary['month']}: AI budget {summary['ai_budget']}, spent {summary['ai_spent']} "
            f"({summary['consumption_percent']}%). Status: {summary['status']}."
        )
        recs = ["Pause discretionary AI spend."] if summary["status"] in {"critical", "exhausted"} else ["Continue within current allocation."]
        return _result("Budget status", deliverable, [f"status={summary['status']}"], recs)

    if task_type in {"financial_report", "profitability", "revenue_analysis", "expense_analysis"}:
        summary = finance.summary([business_id], month)
        expense_categories = dict(
            db.execute(
                select(ExpenseRecord.category, func.coalesce(func.sum(ExpenseRecord.amount), 0))
                .where(ExpenseRecord.business_id == business_id, ExpenseRecord.period == month)
                .group_by(ExpenseRecord.category)
            ).all()
        )
        deliverable = (
            f"Financial summary for {month}:\n"
            f"- Actual revenue: {summary['actual_revenue']} {summary['currency']}\n"
            f"- Pending revenue: {summary['pending_revenue']}\n"
            f"- Estimated revenue (not income): {summary['estimated_revenue']}\n"
            f"- Projected revenue (not income): {summary['projected_revenue']}\n"
            f"- Paid expenses: {summary['expenses_paid']}\n"
            f"- Pending expenses: {summary['expenses_pending']}\n"
            f"- Gross profit: {summary['gross_profit']}\n"
            f"- Net profit: {summary['net_profit']}\n"
            f"- ROI: {summary['roi_percent']}%\n"
            f"- Revenue by source: {summary['by_source']}\n"
            f"- Expenses by category: { {k: str(v) for k, v in expense_categories.items()} }"
        )
        recs = []
        if summary["actual_revenue"] == 0:
            recs.append("No actual revenue recorded this month; prioritize monetization validation.")
        if summary["expenses_paid"] > summary["actual_revenue"]:
            recs.append("Expenses exceed actual revenue; review discretionary costs.")
        if not recs:
            recs.append("Maintain current cost discipline and continue monitoring pending revenue.")
        return _result(
            f"Financial report for {month}",
            deliverable,
            [f"net_profit={summary['net_profit']}", f"actual_revenue={summary['actual_revenue']}"],
            recs,
        )

    if task_type == "operations":
        counts = dict(
            db.execute(
                select(Task.status, func.count(Task.id))
                .where(Task.business_id == business_id)
                .group_by(Task.status)
            ).all()
        )
        overdue = int(
            db.scalar(
                select(func.count(Task.id)).where(
                    Task.business_id == business_id,
                    Task.status.in_(["pending", "assigned", "running"]),
                    Task.due_at.isnot(None),
                    Task.due_at < datetime.now(timezone.utc),
                )
            )
            or 0
        )
        pending_approvals = int(
            db.scalar(
                select(func.count(ApprovalRequest.id)).where(
                    ApprovalRequest.business_id == business_id, ApprovalRequest.status == "pending"
                )
            )
            or 0
        )
        busy_agents = int(
            db.scalar(
                select(func.count(func.distinct(Task.assigned_agent_id))).where(
                    Task.business_id == business_id, Task.status.in_(["running", "assigned"])
                )
            )
            or 0
        )
        deliverable = (
            f"Operations snapshot: task statuses {counts}; overdue tasks {overdue}; "
            f"pending approvals {pending_approvals}; agents with active work {busy_agents}."
        )
        recs = []
        if overdue:
            recs.append(f"Resolve {overdue} overdue task(s).")
        if pending_approvals:
            recs.append(f"CEO action needed on {pending_approvals} approval request(s).")
        if not recs:
            recs.append("Operations are within normal parameters.")
        return _result("Operations status", deliverable, [f"task_counts={counts}"], recs)

    if task_type == "executive_report":
        finance_summary = finance.summary([business_id], month)
        counts = dict(
            db.execute(
                select(Task.status, func.count(Task.id))
                .where(Task.business_id == business_id)
                .group_by(Task.status)
            ).all()
        )
        goals = db.scalars(
            select(BusinessGoal).where(BusinessGoal.business_id == business_id, BusinessGoal.status == "active")
        ).all()
        budget = BudgetService(db).summary(business_id)
        connected = db.scalar(
            select(func.count(SocialAccount.id)).where(
                SocialAccount.business_id == business_id, SocialAccount.status == "connected"
            )
        )
        deliverable = (
            f"Executive report — {month}\n\n"
            f"TASKS: {counts}\n"
            f"BUDGET: {budget}\n"
            f"FINANCE: actual {finance_summary['actual_revenue']}, pending {finance_summary['pending_revenue']}, "
            f"estimated (not income) {finance_summary['estimated_revenue']}, expenses {finance_summary['expenses_paid']}, "
            f"net profit {finance_summary['net_profit']}, ROI {finance_summary['roi_percent']}%.\n"
            f"CONNECTED ACCOUNTS: {connected or 0}\n"
            f"ACTIVE GOALS: " + "; ".join(f"{g.title} ({g.current_value}/{g.target_value or 'n/a'})" for g in goals)
        )
        recs = []
        if (connected or 0) == 0:
            recs.append("Connect at least one authorized social account to enable publishing and analytics.")
        if finance_summary["actual_revenue"] == 0:
            recs.append("Validate one monetization path before scaling content volume.")
        if counts.get("failed"):
            recs.append(f"Investigate {counts['failed']} failed task(s).")
        if not recs:
            recs.append("Continue executing the approved operating plan.")
        return _result(
            "Executive report",
            deliverable,
            [f"tasks={counts}", f"net_profit={finance_summary['net_profit']}", f"budget={budget['status']}"],
            recs,
            ["Financial values reflect recorded ledger entries only; no forecast is treated as income."],
        )

    if task_type == "youtube_analytics":
        channel = db.scalar(select(YouTubeChannel).where(YouTubeChannel.business_id == business_id))
        if not channel:
            return _result(
                "YouTube analytics unavailable",
                "No connected YouTube channel exists for this business. Connect an authorized channel first.",
                ["no_channel"],
                ["Connect YouTube OAuth in Integrations, then sync analytics."],
            )
        videos = db.scalars(
            select(YouTubeVideo).where(YouTubeVideo.channel_id == channel.id).limit(20)
        ).all()
        lines = [f"Channel: {channel.title} ({channel.channel_id}); subscribers {channel.subscriber_count}; views {channel.view_count}; videos {channel.video_count}."]
        for video in videos:
            latest = db.scalar(
                select(YouTubeVideoAnalytics)
                .where(YouTubeVideoAnalytics.youtube_video_id == video.id)
                .order_by(YouTubeVideoAnalytics.captured_at.desc())
            )
            if latest:
                lines.append(
                    f"- {video.title}: views {latest.views}, avg view {latest.average_view_duration_seconds}s, "
                    f"CTR {latest.ctr or 'n/a'}, subscribers gained {latest.subscribers_gained}."
                )
        deliverable = "\n".join(lines) if len(lines) > 1 else lines[0] + " No synced video analytics yet."
        return _result(
            "YouTube analytics snapshot",
            deliverable,
            [f"videos={len(videos)}"],
            ["Sync YouTube analytics after publishing to ground optimization decisions."] if len(lines) == 1 else [],
            ["Only stored analytics rows are reported; no values are inferred."],
        )

    if task_type == "analytics_review":
        from app.models.social import SocialAnalytics

        accounts = db.scalars(
            select(SocialAccount).where(SocialAccount.business_id == business_id)
        ).all()
        if not accounts:
            return _result(
                "No social accounts connected",
                "This business has no social accounts. Connect an authorized account to enable analytics.",
                ["accounts=0"],
                ["Connect accounts in Social Media Manager."],
            )
        lines = []
        for account in accounts:
            latest = db.scalar(
                select(SocialAnalytics)
                .where(SocialAnalytics.social_account_id == account.id)
                .order_by(SocialAnalytics.captured_at.desc())
            )
            lines.append(
                f"- {account.platform_key} {account.account_name or account.external_id}: status={account.status}, "
                f"followers={account.followers}, last_sync={account.last_synced_at}, "
                f"latest_snapshot={'yes' if latest else 'no'}"
            )
        deliverable = (
            "Account analytics summary (stored data only):\n" + "\n".join(lines) +
            "\nTrigger a sync on the Social Media page to refresh available platform metrics."
        )
        return _result(
            "Social account analytics review",
            deliverable,
            [f"accounts={len(accounts)}"],
            ["Sync connected accounts and compare platform performance before adjusting content strategy."],
            ["Live metrics are unavailable until an account is connected and synced."],
        )

    if task_type in {"platform_policy", "compliance", "technical_qa"}:
        text = str(task_input.get("content") or task_description)
        findings = []
        lowered = text.lower()
        risky = ["guaranteed income", "get rich", "100% profit", "risk-free", "clickbait", "subscribe to win"]
        findings.extend([f"Risky claim phrase detected: '{phrase}'" for phrase in risky if phrase in lowered])
        if "ai-generated" in lowered or "ai assisted" in lowered:
            findings.append("AI content disclosure mentioned; ensure it follows platform disclosure rules.")
        if not text.strip():
            return _result("QA blocked: empty content", "No content was provided for review.", [], ["Provide content before requesting review."], ["none"])
        verdict = "pass" if not findings else "needs_revision"
        deliverable = f"Policy review verdict: {verdict}\n" + ("\n".join(f"- {f}" for f in findings) if findings else "- No keyword-level policy risks detected.")
        return _result(
            "Policy/compliance review",
            deliverable,
            [f"verdict={verdict}"],
            ["Revise flagged claims before publishing."] if findings else ["Proceed to publication workflow."],
            ["Keyword screening is not a legal review; platform decisions remain authoritative."],
        )

    return None
