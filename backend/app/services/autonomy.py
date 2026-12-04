from __future__ import annotations

import uuid
from datetime import datetime, timezone

from croniter import croniter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.business import Business
from app.models.user import Notification
from app.models.workflow import ScheduledJob, Task, Workflow
from app.services.task_executor import TaskExecutor
from app.services.workflows import WorkflowService


class AutonomyService:
    """Scheduled business operations. Disabled unless AUTONOMY_ENABLED=true.

    The service still requires configured AI budgets and provider keys; it never
    bypasses approval or spending controls."""

    def __init__(self, db: Session):
        self.db = db

    def _active_businesses(self) -> list[Business]:
        return list(
            self.db.scalars(
                select(Business).where(
                    Business.status == "active", Business.deleted_at.is_(None)
                )
            ).all()
        )

    def daily_operations_tick(self) -> list[dict]:
        if not settings.autonomy_enabled:
            return [{"status": "disabled", "reason": "AUTONOMY_ENABLED is false"}]
        results = []
        executor = TaskExecutor(self.db)
        for business in self._active_businesses():
            if not (business.policy or {}).get("autonomy", {}).get("enabled", True):
                results.append({"business_id": str(business.id), "status": "autonomy_disabled_by_policy"})
                continue
            for task_type, title in (
                ("budget_check", "Daily budget check"),
                ("operations", "Daily operations review"),
            ):
                task = Task(
                    business_id=business.id,
                    title=title,
                    description="Scheduled autonomous operations tick.",
                    task_type=task_type,
                    status="pending",
                    input={},
                )
                self.db.add(task)
                self.db.commit()
                self.db.refresh(task)
                executed = executor.execute(task.id)
                results.append(
                    {
                        "business_id": str(business.id),
                        "task_id": str(task.id),
                        "task_type": task_type,
                        "status": executed.status,
                    }
                )
        return results

    def weekly_executive_reports(self) -> list[dict]:
        if not settings.autonomy_enabled:
            return [{"status": "disabled", "reason": "AUTONOMY_ENABLED is false"}]
        results = []
        executor = TaskExecutor(self.db)
        for business in self._active_businesses():
            task = Task(
                business_id=business.id,
                title=f"Weekly executive report — {datetime.now(timezone.utc).strftime('%Y-%m-%d')}",
                description="Scheduled weekly executive report.",
                task_type="executive_report",
                status="pending",
                input={"month": datetime.now(timezone.utc).strftime("%Y-%m")},
            )
            self.db.add(task)
            self.db.commit()
            self.db.refresh(task)
            executed = executor.execute(task.id)
            results.append(
                {"business_id": str(business.id), "task_id": str(task.id), "status": executed.status}
            )
        return results

    def process_due_scheduled_jobs(self) -> list[dict]:
        now = datetime.now(timezone.utc)
        jobs = self.db.scalars(
            select(ScheduledJob).where(
                ScheduledJob.enabled.is_(True),
                ScheduledJob.next_run_at.isnot(None),
                ScheduledJob.next_run_at <= now,
            )
        ).all()
        results = []
        for job in jobs:
            business = self.db.get(Business, job.business_id) if job.business_id else None
            if not business or business.deleted_at is not None:
                job.enabled = False
                self.db.add(job)
                self.db.commit()
                results.append({"job_id": str(job.id), "status": "disabled_missing_business"})
                continue
            if not settings.autonomy_enabled:
                results.append({"job_id": str(job.id), "status": "autonomy_disabled"})
                continue
            try:
                if job.job_type in {"daily_operations", "weekly_report", "executive_report"}:
                    task = Task(
                        business_id=business.id,
                        title=f"Scheduled: {job.name}",
                        description=f"Triggered by scheduled job '{job.name}'.",
                        task_type="executive_report" if job.job_type in {"weekly_report", "executive_report"} else "operations",
                        status="pending",
                        input=job.payload or {},
                    )
                    self.db.add(task)
                    self.db.commit()
                    self.db.refresh(task)
                    executed = TaskExecutor(self.db).execute(task.id)
                    status = executed.status
                elif job.job_type == "workflow":
                    workflow_id = (job.payload or {}).get("workflow_id")
                    workflow = self.db.get(Workflow, uuid.UUID(str(workflow_id))) if workflow_id else None
                    if not workflow:
                        raise ValueError("Workflow id missing or invalid")
                    run = WorkflowService(self.db).run(workflow, trigger="schedule", run_input=job.payload or {})
                    status = run.status
                else:
                    status = f"unsupported_job_type:{job.job_type}"
                job.last_run_at = now
                job.next_run_at = croniter(job.cron, now).get_next(datetime)
                self.db.add(job)
                self.db.commit()
                results.append({"job_id": str(job.id), "status": status})
            except Exception as exc:
                job.last_run_at = now
                try:
                    job.next_run_at = croniter(job.cron, now).get_next(datetime)
                except Exception:
                    job.enabled = False
                self.db.add(job)
                self.db.add(
                    Notification(
                        business_id=business.id,
                        severity="error",
                        title=f"Scheduled job failed: {job.name}",
                        message=str(exc)[:1500],
                        created_at=datetime.now(timezone.utc),
                    )
                )
                self.db.commit()
                results.append({"job_id": str(job.id), "status": "error", "error": str(exc)[:300]})
        return results


def compute_next_run(cron: str, base: datetime | None = None) -> datetime:
    base = base or datetime.now(timezone.utc)
    return croniter(cron, base).get_next(datetime)
