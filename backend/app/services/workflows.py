from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.models.workflow import Task, Workflow, WorkflowRun, WorkflowStep
from app.services.agent_registry import resolve_agent
from app.services.task_executor import TaskExecutor

WORKFLOW_TEMPLATES: dict[str, dict] = {
    "research_to_strategy": {
        "name": "Research → Opportunity → Strategy",
        "description": "Market research, opportunity scoring, then an actionable business strategy.",
        "steps": [
            {
                "step_key": "market_research",
                "name": "Market research",
                "agent_role_key": "market_researcher",
                "config": {"objective": "Map the market, demand signals, gaps and risks for the stated business objective."},
            },
            {
                "step_key": "opportunity_analysis",
                "name": "Opportunity analysis",
                "agent_role_key": "business_opportunity_analyst",
                "config": {"objective": "Score and rank the opportunities identified by research."},
            },
            {
                "step_key": "strategy",
                "name": "Strategy",
                "agent_role_key": "business_strategist",
                "config": {"objective": "Create a concrete 90-day strategy with monetization validation steps."},
            },
        ],
    },
    "youtube_video_pipeline": {
        "name": "YouTube Video Pipeline",
        "description": "Idea validation, script, SEO metadata and QA gate for a YouTube video.",
        "steps": [
            {
                "step_key": "content_ideas",
                "name": "Content ideation",
                "agent_role_key": "content_strategist",
                "config": {"task_type": "content_ideas", "count": 5, "platform": "youtube"},
            },
            {
                "step_key": "script",
                "name": "Script writing",
                "agent_role_key": "scriptwriter",
                "config": {"task_type": "script", "duration_minutes": 8},
            },
            {
                "step_key": "seo",
                "name": "SEO metadata",
                "agent_role_key": "seo_specialist",
                "config": {"task_type": "seo"},
            },
            {
                "step_key": "qa",
                "name": "Quality review",
                "agent_role_key": "content_quality_reviewer",
                "config": {"task_type": "quality_review", "requires_approval": False},
            },
        ],
    },
    "content_autopilot": {
        "name": "Content Autopilot",
        "description": "End-to-end idea, script, SEO, media, QA, platform adaptation and publishing workflow.",
        "steps": [
            {
                "step_key": "ideas",
                "name": "Content ideation",
                "agent_role_key": "content_strategist",
            },
            {
                "step_key": "script",
                "name": "Script writing",
                "agent_role_key": "scriptwriter",
            },
            {
                "step_key": "seo",
                "name": "SEO metadata",
                "agent_role_key": "seo_specialist",
            },
            {
                "step_key": "media",
                "name": "Media production",
                "agent_role_key": "content_quality_reviewer",
            },
            {
                "step_key": "qa",
                "name": "Quality gate",
                "agent_role_key": "content_quality_reviewer",
            },
            {
                "step_key": "repurpose",
                "name": "Platform adaptation",
                "agent_role_key": "copywriter",
            },
            {
                "step_key": "publish",
                "name": "Schedule or request approval",
                "agent_role_key": "social_media_manager",
            },
        ],
    },
    "weekly_executive_report": {
        "name": "Weekly Executive Report",
        "description": "Grounded executive report from ledger, tasks, budget and goals.",
        "steps": [
            {
                "step_key": "executive_report",
                "name": "Executive report",
                "agent_role_key": "ceo",
                "config": {"task_type": "executive_report"},
            }
        ],
    },
    "content_calendar": {
        "name": "Monthly Content Calendar",
        "description": "LLM-generated monthly calendar persisted to Content Studio.",
        "steps": [
            {
                "step_key": "calendar",
                "name": "Calendar generation",
                "agent_role_key": "content_strategist",
                "config": {"task_type": "content_calendar"},
            }
        ],
    },
}


class WorkflowService:
    def __init__(self, db: Session):
        self.db = db

    def create_from_template(
        self, business_id: uuid.UUID, template_key: str, name_override: str | None = None
    ) -> Workflow:
        template = WORKFLOW_TEMPLATES.get(template_key)
        if not template:
            raise ValidationError(f"Unknown workflow template '{template_key}'")
        workflow = Workflow(
            business_id=business_id,
            name=name_override or template["name"],
            description=template["description"],
            workflow_type=template_key,
            definition={"template": template_key, "steps": template["steps"]},
            status="active",
        )
        self.db.add(workflow)
        self.db.flush()
        for index, step in enumerate(template["steps"]):
            self.db.add(
                WorkflowStep(
                    workflow_id=workflow.id,
                    step_key=step["step_key"],
                    name=step["name"],
                    agent_role_key=step.get("agent_role_key"),
                    order_index=index,
                    config=step.get("config") or {},
                    depends_on=[],
                )
            )
        self.db.commit()
        self.db.refresh(workflow)
        return workflow

    def run(self, workflow: Workflow, *, trigger: str = "manual", run_input: dict | None = None) -> WorkflowRun:
        if workflow.status != "active":
            raise ValidationError(f"Workflow is {workflow.status}, not active")
        if workflow.workflow_type == "content_autopilot":
            from app.services.autopilot import AutopilotService

            return AutopilotService(self.db).run_from_workflow(
                workflow, trigger=trigger, run_input=run_input or {}
            )
        run_input = run_input or {}
        run = WorkflowRun(
            workflow_id=workflow.id,
            business_id=workflow.business_id,
            status="running",
            trigger=trigger,
            input=run_input,
            state={},
            started_at=datetime.now(timezone.utc),
        )
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        return self._continue(run, workflow, start_index=0, upstream={})

    def resume(self, run: WorkflowRun) -> WorkflowRun:
        workflow = self.db.get(Workflow, run.workflow_id) if run.workflow_id else None
        if not workflow:
            raise NotFoundError("Workflow for this run no longer exists")
        tasks = self.db.scalars(
            select(Task).where(Task.workflow_run_id == run.id).order_by(Task.created_at.asc())
        ).all()
        completed = [t for t in tasks if t.status == "completed"]
        start_index = len(completed)
        upstream = completed[-1].output if completed else {}
        run.status = "running"
        self.db.add(run)
        self.db.commit()
        return self._continue(run, workflow, start_index=start_index, upstream=upstream or {})

    def _continue(
        self, run: WorkflowRun, workflow: Workflow, *, start_index: int, upstream: dict
    ) -> WorkflowRun:
        steps = self.db.scalars(
            select(WorkflowStep)
            .where(WorkflowStep.workflow_id == workflow.id)
            .order_by(WorkflowStep.order_index.asc())
        ).all()
        executor = TaskExecutor(self.db)
        task_ids = list((run.state or {}).get("task_ids", []))
        for step in steps[start_index:]:
            config = dict(step.config or {})
            task_type = str(config.pop("task_type", step.step_key))
            input_payload = {
                **(run.input or {}),
                **config,
                "workflow_step": step.step_key,
                "upstream_context": {
                    "summary": str((upstream or {}).get("summary", ""))[:2000],
                    "deliverable": str((upstream or {}).get("deliverable", ""))[:6000],
                },
            }
            agent = (
                resolve_agent(self.db, workflow.business_id, step.agent_role_key)
                if workflow.business_id and step.agent_role_key
                else None
            )
            task = Task(
                business_id=workflow.business_id,
                workflow_run_id=run.id,
                title=step.name,
                description=f"Workflow step '{step.step_key}' of '{workflow.name}'.",
                task_type=task_type,
                priority="normal",
                status="pending",
                assigned_agent_id=agent.id if agent else None,
                input=input_payload,
            )
            self.db.add(task)
            self.db.commit()
            self.db.refresh(task)
            task_ids.append(str(task.id))
            run.state = {**(run.state or {}), "task_ids": task_ids, "current_step": step.step_key}
            self.db.add(run)
            self.db.commit()

            executed = executor.execute(task.id)
            upstream = executed.output or {}
            run.state = {
                **(run.state or {}),
                "task_ids": task_ids,
                f"task:{task.id}": {
                    "status": executed.status,
                    "quality_score": str(executed.quality_score) if executed.quality_score else None,
                    "error": executed.error[:1000],
                },
            }
            self.db.add(run)
            self.db.commit()
            if executed.status == "awaiting_approval":
                run.status = "awaiting_approval"
                self.db.add(run)
                self.db.commit()
                return run
            if executed.status in {"failed", "blocked", "cancelled"}:
                run.status = "failed"
                run.error = f"Step '{step.step_key}' ended with {executed.status}: {executed.error[:1000]}"
                run.finished_at = datetime.now(timezone.utc)
                self.db.add(run)
                self.db.commit()
                return run
        run.status = "completed"
        run.finished_at = datetime.now(timezone.utc)
        self.db.add(run)
        self.db.commit()
        return run
