from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import NotFoundError, ValidationError
from app.models.business import Business, BusinessBudget, BusinessGoal
from app.models.research import ResearchProject
from app.models.user import User
from app.models.workflow import Task, Workflow, WorkflowRun
from app.services.agent_registry import assign_agents_to_business
from app.services.ai import provider_is_configured
from app.services.research import ResearchService
from app.services.task_executor import TaskExecutor
from app.services.workflows import WorkflowService


class CommandCenter:
    """Converts natural-language commands into persisted tasks/workflows.

    Deterministic intent parsing is prioritized. An LLM classifier is used only
    when a provider is configured; otherwise unrecognised commands are queued for
    COO triage rather than hallucinated answers.
    """

    def __init__(self, db: Session, user: User):
        self.db = db
        self.user = user

    def _business(self, business_id: uuid.UUID | None) -> Business:
        if business_id:
            business = self.db.get(Business, business_id)
            if not business or business.deleted_at is not None:
                raise NotFoundError("Business not found")
            return business
        businesses = self.db.scalars(
            select(Business).where(Business.deleted_at.is_(None)).order_by(Business.created_at.asc())
        ).all()
        if not businesses:
            raise ValidationError("Create a business before issuing commands.")
        if len(businesses) == 1:
            return businesses[0]
        named = self._match_business_by_name(businesses)
        if named:
            return named
        raise ValidationError(
            "Multiple businesses exist; pass business_id or include the business name in the command."
        )

    def _match_business_by_name(self, businesses: list[Business]) -> Business | None:
        command = self._last_command.lower()
        for business in businesses:
            if business.name.lower() in command:
                return business
        return None

    def _create_task(
        self,
        business: Business,
        *,
        title: str,
        task_type: str,
        description: str = "",
        payload: dict | None = None,
        priority: str = "normal",
    ) -> Task:
        task = Task(
            business_id=business.id,
            title=title[:300],
            description=description,
            task_type=task_type,
            priority=priority,
            status="pending",
            input=payload or {},
        )
        self.db.add(task)
        self.db.commit()
        self.db.refresh(task)
        return task

    def _execute(self, task: Task) -> Task:
        return TaskExecutor(self.db).execute(task.id)

    def handle(self, command: str, business_id: uuid.UUID | None = None, auto_execute: bool = True) -> dict:
        self._last_command = command
        text = command.strip()
        lowered = text.lower()

        if any(phrase in lowered for phrase in ["executive report", "ceo report", "weekly report"]):
            business = self._business(business_id)
            task = self._create_task(
                business,
                title=f"Executive report — {datetime.now(timezone.utc).strftime('%Y-%m-%d')}",
                task_type="executive_report",
                description=text,
                payload={"month": datetime.now(timezone.utc).strftime("%Y-%m")},
            )
            if auto_execute:
                self._execute(task)
            return self._response("executive_report", [task], text)

        if "research" in lowered and any(
            word in lowered for word in ["opportunit", "business idea", "niche", "market"]
        ):
            business = self._business(business_id)
            task = self._create_task(
                business,
                title="Market opportunity research",
                task_type="opportunity_analysis",
                description=text,
                payload={
                    "objective": text,
                    "research_type": "opportunity",
                    "title": "Opportunity research from Command Center",
                },
                priority="high",
            )
            if auto_execute:
                self._execute(task)
            return self._response("research", [task], text)

        if "affiliate" in lowered:
            business = self._business(business_id)
            task = self._create_task(
                business,
                title="Affiliate opportunity research",
                task_type="affiliate_research",
                description=text,
                payload={"objective": text},
            )
            if auto_execute:
                self._execute(task)
            return self._response("affiliate", [task], text)

        if "calendar" in lowered and ("content" in lowered or "youtube" in lowered):
            business = self._business(business_id)
            platform = "tiktok" if "tiktok" in lowered else "instagram" if "instagram" in lowered else "youtube"
            month_match = re.search(r"(20\d{2}-\d{2})", text)
            month = month_match.group(1) if month_match else datetime.now(timezone.utc).strftime("%Y-%m")
            task = self._create_task(
                business,
                title=f"{month} {platform} content calendar",
                task_type="content_calendar",
                description=text,
                payload={"month": month, "platform": platform, "posts_per_week": 3},
            )
            if auto_execute:
                self._execute(task)
            return self._response("content_calendar", [task], text)

        if re.search(r"\b(shorts?|reels?|videos?|ideas?)\b", lowered) and any(
            word in lowered for word in ["prepare", "generate", "create", "brainstorm"]
        ):
            business = self._business(business_id)
            count_match = re.search(r"\b(\d{1,2})\b", text)
            count = int(count_match.group(1)) if count_match else 5
            count = max(1, min(count, 20))
            platform = "youtube" if ("shorts" in lowered or "youtube" in lowered) else "tiktok" if "tiktok" in lowered else "instagram" if "instagram" in lowered else "youtube"
            task = self._create_task(
                business,
                title=f"Generate {count} {platform} content ideas",
                task_type="content_ideas",
                description=text,
                payload={"topic": text, "platform": platform, "count": count},
            )
            if auto_execute:
                self._execute(task)
            return self._response("content_ideas", [task], text)

        if "analy" in lowered and ("performance" in lowered or "account" in lowered):
            business = self._business(business_id)
            task = self._create_task(
                business,
                title="Social performance analysis",
                task_type="analytics_review",
                description=text,
                payload={},
            )
            if auto_execute:
                self._execute(task)
            return self._response("analytics_review", [task], text)

        if "launch" in lowered and "business" in lowered:
            return self._launch_business(text, business_id)

        if "budget" in lowered and any(word in lowered for word in ["check", "status", "report"]):
            business = self._business(business_id)
            task = self._create_task(
                business, title="Budget status check", task_type="budget_check", description=text
            )
            if auto_execute:
                self._execute(task)
            return self._response("budget_check", [task], text)

        if "operations" in lowered or "bottleneck" in lowered:
            business = self._business(business_id)
            task = self._create_task(
                business, title="Operations review", task_type="operations", description=text
            )
            if auto_execute:
                self._execute(task)
            return self._response("operations", [task], text)

        if provider_is_configured(self.db, settings.default_llm_provider) and auto_execute:
            business = self._business(business_id)
            task = self._create_task(
                business,
                title="Command Center triage",
                task_type="general",
                description=text,
                priority="normal",
            )
            self._execute(task)
            return self._response("general", [task], text)

        business = self._business(business_id)
        task = self._create_task(
            business,
            title="COO triage: unclassified command",
            task_type="operations",
            description=f"Unrecognised command queued for COO triage:\n\n{text}",
            payload={},
        )
        if auto_execute:
            self._execute(task)
        return self._response("coo_triage", [task], text)

    def _launch_business(self, command: str, business_id: uuid.UUID | None) -> dict:
        if business_id:
            raise ValidationError("Launch commands create a new business; do not pass business_id.")
        match = re.search(r"launch (?:a |an )?new (.+?) (?:content |video |youtube )?business", command, re.IGNORECASE)
        niche = match.group(1).strip() if match else "unspecified"
        base_slug = re.sub(r"[^a-z0-9]+", "-", niche.lower()).strip("-") or "new-business"
        slug = f"{base_slug}-{uuid.uuid4().hex[:6]}"
        business = Business(
            name=f"{niche.title()} Business",
            slug=slug,
            description=f"Created from Command Center: {command}",
            niche=niche.title(),
            status="draft",
            currency="USD",
            timezone="UTC",
            owner_id=self.user.id,
            policy={"autonomy": {"publishing_enabled": False}, "max_cost_per_item": "0.10"},
        )
        self.db.add(business)
        self.db.flush()
        self.db.add(BusinessGoal(
            business_id=business.id,
            title=f"Validate the {niche} business opportunity",
            description="Complete research and strategy, then configure budget and accounts.",
            goal_type="validation",
            period="monthly",
            unit="milestone",
        ))
        assign_agents_to_business(self.db, business.id)
        self.db.commit()
        self.db.refresh(business)

        tasks: list[Task] = []
        tasks.append(
            self._create_task(
                business,
                title=f"Research the {niche} opportunity",
                task_type="market_research",
                description=command,
                payload={"objective": command, "title": f"{niche} market research", "research_type": "market"},
                priority="high",
            )
        )
        tasks.append(
            self._create_task(
                business,
                title=f"Draft initial {niche} strategy",
                task_type="strategy",
                description=command,
                payload={"objective": command, "requires_approval": False},
            )
        )
        if not provider_is_configured(self.db, settings.default_llm_provider):
            for task in tasks:
                task.status = "blocked"
                task.error = "AI provider not configured; business created in draft and tasks queued."
                self.db.add(task)
            self.db.commit()
        else:
            executor = TaskExecutor(self.db)
            for task in tasks:
                executor.execute(task.id)
        task_list = [self.db.get(Task, task.id) for task in tasks]
        response = self._response("launch_business", task_list, command)
        response["business_id"] = business.id
        response["summary"] = (
            f"Business '{business.name}' created in draft with {len(tasks)} tasks and a monthly budget requirement. "
            "Configure a monthly budget to authorize AI operations."
        )
        return response

    @staticmethod
    def _response(interpreted_type: str, tasks: list[Task], command: str) -> dict:
        statuses = [task.status for task in tasks if task]
        status = "completed" if statuses and all(s == "completed" for s in statuses) else "pending"
        if any(s == "awaiting_approval" for s in statuses):
            status = "awaiting_approval"
        if any(s in {"failed", "blocked"} for s in statuses) and not any(s == "completed" for s in statuses):
            status = "blocked" if any(s == "blocked" for s in statuses) else "failed"
        summaries = []
        for task in tasks:
            if not task:
                continue
            summary = (task.output or {}).get("summary") if isinstance(task.output, dict) else None
            summaries.append(summary or task.error or task.status)
        return {
            "command_id": uuid.uuid4(),
            "interpreted_type": interpreted_type,
            "task_ids": [task.id for task in tasks if task],
            "workflow_run_id": None,
            "status": status,
            "summary": " | ".join(str(s) for s in summaries)[:2000],
        }
