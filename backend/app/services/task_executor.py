from __future__ import annotations

import operator
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Annotated, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.prompts import build_system_prompt, build_task_prompt
from app.agents.tools import DETERMINISTIC_TASK_TYPES, run_deterministic_tool
from app.core.errors import (
    AppError,
    BudgetExceededError,
    ExternalServiceError,
    ProviderNotConfiguredError,
    ValidationError,
)
from app.models.agent import (
    AgentExecutionLog,
    AgentMemory,
    AgentMessage,
    AgentPerformance,
    AIAgent,
)
from app.models.business import Business, BusinessBrand, BusinessGoal, BusinessSetting
from app.models.content import ContentReview
from app.models.user import Notification
from app.models.workflow import ApprovalRequest, Task, TaskLog, WorkflowRun
from app.services.agent_registry import resolve_agent, role_for_task, touch_agent_last_active
from app.services.ai import LLMService, ModelRouter
from app.services.budget import BudgetService
from app.services.office_events import record_office_event
from app.services.research import ResearchService

QA_TASK_TYPES = {
    "strategy",
    "business_plan",
    "market_research",
    "opportunity_analysis",
    "trend_research",
    "competitor_analysis",
    "audience_research",
    "content_plan",
    "ideation",
    "script",
    "copy",
    "seo",
    "storytelling",
    "brand_identity",
}

APPROVAL_TASK_TYPES = {
    "purchase",
    "ad_spend",
    "delete_content",
    "delete_account",
    "security_change",
    "external_commitment",
    "sponsorship_outreach",
}

BANNED_CLAIMS = [
    "guaranteed income",
    "guaranteed profit",
    "risk-free investment",
    "get rich quick",
    "100% guaranteed",
]

PLACEHOLDERS = ["lorem ipsum", "[insert", "as an ai language model", "todo:"]


class AgentState(TypedDict, total=False):
    task_id: str
    business_id: str
    agent_id: str
    task_type: str
    title: str
    description: str
    task_input: dict
    context: dict
    role_key: str
    output: dict
    output_text: str
    qa_status: str
    qa_findings: Annotated[list, operator.add]
    approval_required: bool
    approval_id: str | None
    status: str
    error: str
    steps: Annotated[list, operator.add]
    cost_usd: float
    tokens_in: int
    tokens_out: int
    duration_ms: int


class TaskExecutor:
    def __init__(self, db: Session):
        self.db = db
        self._graph = self._build_graph()

    # ------------------------------------------------------------------- graph
    def _build_graph(self):
        graph = StateGraph(AgentState)
        graph.add_node("initialize", self._initialize)
        graph.add_node("execute", self._execute)
        graph.add_node("validate", self._validate)
        graph.add_node("qa", self._qa)
        graph.add_node("approval_gate", self._approval_gate)
        graph.add_node("finalize", self._finalize)
        graph.add_node("pause", self._pause)
        graph.add_node("fail", self._fail)

        graph.set_entry_point("initialize")
        graph.add_conditional_edges(
            "initialize", lambda s: "fail" if s.get("error") else "execute", {"execute": "execute", "fail": "fail"}
        )
        graph.add_conditional_edges(
            "execute",
            self._route_after_execute,
            {"validate": "validate", "pause": "pause", "fail": "fail"},
        )
        graph.add_conditional_edges(
            "validate", lambda s: "qa" if s.get("status") == "running" else "fail", {"qa": "qa", "fail": "fail"}
        )
        graph.add_conditional_edges(
            "qa",
            lambda s: "fail" if s.get("status") == "blocked_qa" else "approval_gate",
            {"approval_gate": "approval_gate", "fail": "fail"},
        )
        graph.add_conditional_edges(
            "approval_gate",
            self._route_after_approval,
            {"finalize": "finalize", "pause": "pause", "fail": "fail"},
        )
        graph.add_edge("finalize", END)
        graph.add_edge("pause", END)
        graph.add_edge("fail", END)
        return graph.compile()

    @staticmethod
    def _route_after_execute(state: AgentState) -> str:
        status = state.get("status")
        if status in {"failed", "blocked", "retry_scheduled"}:
            return "fail"
        if status == "awaiting_approval":
            return "pause"
        return "validate"

    @staticmethod
    def _route_after_approval(state: AgentState) -> str:
        status = state.get("status")
        if status == "completed":
            return "finalize"
        if status == "awaiting_approval":
            return "pause"
        return "fail"

    def _pause(self, state: AgentState) -> dict:
        task = self._task(state)
        self.db.add(
            TaskLog(
                task_id=task.id,
                level="warning",
                message=f"Execution paused for approval: {state.get('error', '')}"[:2000],
            )
        )
        self.db.commit()
        return {"status": "awaiting_approval", "steps": [*state.get("steps", []), "paused_for_approval"]}

    # ---------------------------------------------------------------- lifecycle
    def execute(self, task_id: uuid.UUID) -> Task:
        task = self.db.get(Task, task_id)
        if not task:
            raise ValidationError("Task not found")
        if task.status in {"completed", "cancelled"}:
            raise ValidationError(f"Task is already {task.status}")
        if task.status == "running":
            raise ValidationError("Task is already running")

        task.status = "running"
        task.started_at = datetime.now(timezone.utc)
        task.error = ""
        self.db.add(task)
        self.db.add(TaskLog(task_id=task.id, message="Execution started", level="info"))
        self.db.commit()

        initial: AgentState = {
            "task_id": str(task.id),
            "business_id": str(task.business_id),
            "task_type": task.task_type,
            "title": task.title,
            "description": task.description,
            "task_input": task.input or {},
            "context": {},
            "output": {},
            "output_text": "",
            "qa_status": "",
            "qa_findings": [],
            "approval_required": False,
            "approval_id": None,
            "status": "running",
            "error": "",
            "steps": [],
            "cost_usd": 0.0,
            "tokens_in": 0,
            "tokens_out": 0,
            "duration_ms": 0,
        }
        try:
            final_state: AgentState = self._graph.invoke(initial)
        except Exception as exc:  # pragma: no cover - safety net
            final_state = {**initial, "status": "failed", "error": f"Executor crashed: {exc}"}

        self._persist(task, final_state)
        self.db.refresh(task)
        return task

    def _persist(self, task: Task, state: AgentState) -> None:
        task = self.db.get(Task, task.id)
        if not task:
            return
        status = state.get("status", "failed")
        mapping = {
            "completed": "completed",
            "awaiting_approval": "awaiting_approval",
            "failed": "failed",
            "blocked": "blocked",
            "blocked_qa": "failed",
            "retry_scheduled": "pending",
            "running": "running",
        }
        task.status = mapping.get(status, "failed")
        task.error = state.get("error", "")[:3000]
        if task.status == "completed":
            task.completed_at = datetime.now(timezone.utc)
        output = dict(state.get("output") or {})
        output["runtime"] = {
            "steps": state.get("steps", []),
            "qa_status": state.get("qa_status", ""),
            "qa_findings": state.get("qa_findings", []),
            "cost_usd": state.get("cost_usd", 0.0),
            "tokens_in": state.get("tokens_in", 0),
            "tokens_out": state.get("tokens_out", 0),
            "duration_ms": state.get("duration_ms", 0),
            "approval_id": state.get("approval_id"),
        }
        task.output = output
        task.quality_score = (
            Decimal(str(state.get("output", {}).get("_qa_score")))
            if isinstance(state.get("output"), dict) and state["output"].get("_qa_score") is not None
            else task.quality_score
        )
        self.db.add(task)
        self.db.add(
            TaskLog(
                task_id=task.id,
                level="info" if status in {"completed", "awaiting_approval", "retry_scheduled"} else "error",
                message=f"Execution finished with status '{status}'",
                data={"error": state.get("error", "")[:500], "approval_id": state.get("approval_id")},
            )
        )
        if task.workflow_run_id:
            run = self.db.get(WorkflowRun, task.workflow_run_id)
            if run:
                run.state = {
                    **(run.state or {}),
                    f"task:{task.id}": {
                        "status": status,
                        "error": state.get("error", "")[:1000],
                        "steps": state.get("steps", []),
                    },
                }
                if status in {"completed", "failed", "blocked", "blocked_qa"}:
                    run.status = "completed" if status == "completed" else "failed"
                    run.finished_at = datetime.now(timezone.utc)
                elif status == "awaiting_approval":
                    run.status = "awaiting_approval"
                self.db.add(run)
        self._update_performance(task, status, state)
        self.db.commit()
        if task.status == "completed":
            self._emit(
                task,
                "agent.task.completed",
                agent_id=task.assigned_agent_id,
                quality_score=float(task.quality_score) if task.quality_score is not None else None,
                cost_usd=float(state.get("cost_usd") or 0),
                duration_ms=int(state.get("duration_ms") or 0),
                qa_status=state.get("qa_status", ""),
            )
        elif task.status in {"failed", "blocked"}:
            self._emit(
                task,
                "agent.task.failed",
                agent_id=task.assigned_agent_id,
                execution_status=status,
                qa_status=state.get("qa_status", ""),
                error=str(state.get("error", ""))[:2000],
            )

    def _update_performance(self, task: Task, status: str, state: AgentState) -> None:
        if not task.assigned_agent_id:
            return
        performance = self.db.scalar(
            select(AgentPerformance).where(
                AgentPerformance.agent_id == task.assigned_agent_id,
                AgentPerformance.business_id == task.business_id,
                AgentPerformance.period == "all_time",
            )
        )
        if not performance:
            performance = AgentPerformance(
                agent_id=task.assigned_agent_id,
                business_id=task.business_id,
                period="all_time",
            )
            self.db.add(performance)
            self.db.flush()
        duration_ms = int(state.get("duration_ms") or 0)
        total = performance.tasks_completed + performance.tasks_failed or 0
        if status == "completed":
            performance.tasks_completed += 1
        elif status in {"failed", "blocked", "blocked_qa"}:
            performance.tasks_failed += 1
        if total > 0:
            performance.avg_duration_ms = int(
                (performance.avg_duration_ms * total + duration_ms) / (total + 1)
            )
        performance.total_cost_usd = (performance.total_cost_usd or Decimal("0")) + Decimal(
            str(state.get("cost_usd") or 0)
        )
        if state.get("qa_status") == "passed":
            performance.quality_score = Decimal("85")
        self.db.add(performance)

    def _task(self, state: AgentState) -> Task:
        task = self.db.get(Task, uuid.UUID(state["task_id"]))
        if not task:
            raise ValidationError("Task disappeared during execution")
        return task

    def _emit(self, task: Task, event_type: str, *, agent_id: uuid.UUID | None = None, **payload) -> None:
        record_office_event(
            self.db,
            task.business_id,
            event_type,
            agent_id=agent_id or task.assigned_agent_id,
            task_id=task.id,
            payload={"title": task.title, "task_type": task.task_type, **payload},
        )

    # ------------------------------------------------------------------- nodes
    def _initialize(self, state: AgentState) -> dict:
        task = self._task(state)
        business = self.db.get(Business, task.business_id)
        if not business or business.deleted_at is not None:
            return {"error": "Business not found or archived", "status": "failed", "steps": ["initialize_failed"]}
        role_key = role_for_task(task.task_type, (task.input or {}).get("platform"))
        agent = (
            self.db.get(AIAgent, task.assigned_agent_id)
            if task.assigned_agent_id
            else resolve_agent(self.db, task.business_id, role_key)
        )
        if not agent:
            return {
                "error": f"No AI employee with role '{role_key}' is assigned to this business.",
                "status": "failed",
                "steps": ["initialize_failed"],
            }
        if agent.status != "active":
            return {"error": f"Assigned employee '{agent.name}' is inactive.", "status": "failed", "steps": ["initialize_failed"]}
        if agent.business_id and agent.business_id != task.business_id:
            return {
                "error": "Assigned employee belongs to a different business; cross-business execution denied.",
                "status": "failed",
                "steps": ["initialize_failed"],
            }
        if not task.assigned_agent_id:
            task.assigned_agent_id = agent.id
            self.db.add(task)

        brand = self.db.scalar(select(BusinessBrand).where(BusinessBrand.business_id == business.id))
        goals = self.db.scalars(
            select(BusinessGoal).where(BusinessGoal.business_id == business.id, BusinessGoal.status == "active")
        ).all()
        memories = self.db.scalars(
            select(AgentMemory)
            .where(
                AgentMemory.business_id == business.id,
                AgentMemory.agent_id == agent.id,
                AgentMemory.layer.in_(["long_term", "knowledge"]),
            )
            .order_by(AgentMemory.importance.desc(), AgentMemory.created_at.desc())
            .limit(5)
        ).all()
        settings_rows = self.db.scalars(
            select(BusinessSetting).where(BusinessSetting.business_id == business.id)
        ).all()
        context = {
            "business": business.name,
            "niche": business.niche,
            "description": business.description[:500],
            "goals": "; ".join(f"{g.title}" for g in goals[:5]),
            "brand": f"{brand.name}: {brand.tagline}" if brand else "",
            "agent": f"{agent.name} ({agent.role_title})",
            "memories": " | ".join(m.content[:200] for m in memories),
            "settings": {row.key: str(row.value)[:120] for row in settings_rows},
            "budget": BudgetService(self.db).summary(business.id),
        }
        touch_agent_last_active(self.db, agent)
        self._emit(task, "agent.task.started", agent_id=agent.id)
        return {
            "agent_id": str(agent.id),
            "role_key": agent.role_key,
            "context": context,
            "status": "running",
            "steps": [f"initialized agent={agent.name} role={agent.role_key}"],
        }

    def _execute(self, state: AgentState) -> dict:
        task = self._task(state)
        business = self.db.get(Business, task.business_id)
        agent = self.db.get(AIAgent, uuid.UUID(state["agent_id"]))
        started = datetime.now(timezone.utc)
        task_input = dict(task.input or {})

        deterministic = run_deterministic_tool(self.db, task, task_input)
        if deterministic is not None:
            output = deterministic
            self.db.add(
                AgentExecutionLog(
                    agent_id=agent.id,
                    business_id=business.id,
                    task_id=task.id,
                    workflow_run_id=task.workflow_run_id,
                    step="deterministic_tool",
                    status="success",
                    input_summary=task.title[:2000],
                    output_summary=str(output.get("summary", ""))[:4000],
                    started_at=started,
                    finished_at=datetime.now(timezone.utc),
                    duration_ms=int((datetime.now(timezone.utc) - started).total_seconds() * 1000),
                    meta={"task_type": task.task_type},
                )
            )
            self.db.add(TaskLog(task_id=task.id, message=f"Deterministic tool '{task.task_type}' executed", level="info"))
            self.db.commit()
            self._emit(task, "agent.task.progress", phase="deterministic_tool", progress=50)
            return {
                "output": output,
                "output_text": str(output.get("deliverable") or ""),
                "status": "running",
                "steps": [f"executed deterministic_tool={task.task_type}"],
                "cost_usd": 0.0,
            }

        if task.task_type in {"content_calendar", "content_ideas", "content_repurpose"}:
            from app.services.content_factory import ContentFactory

            factory = ContentFactory(self.db)
            try:
                if task.task_type == "content_calendar":
                    month = str(task_input.get("month") or datetime.now(timezone.utc).strftime("%Y-%m"))
                    calendar = factory.generate_calendar(
                        business,
                        name=str(task_input.get("name") or f"{month} content calendar"),
                        month=month,
                        platform=str(task_input.get("platform") or "youtube"),
                        posts_per_week=int(task_input.get("posts_per_week") or 3),
                        topics=task_input.get("topics") or [],
                    )
                    output = {
                        "summary": f"Content calendar '{calendar.name}' created for {month}.",
                        "deliverable": f"Calendar {calendar.id} ({calendar.name}) is available in Content Studio.",
                        "key_points": [f"calendar_id={calendar.id}", f"platform={task_input.get('platform', 'youtube')}"],
                        "recommendations": ["Review the planned calendar and approve topics."],
                        "assumptions": [],
                        "sources": [],
                        "confidence": "medium",
                        "_calendar_id": str(calendar.id),
                    }
                elif task.task_type == "content_ideas":
                    ideas = factory.generate_ideas(
                        business,
                        project_id=(
                            uuid.UUID(str(task_input["project_id"]))
                            if task_input.get("project_id")
                            else None
                        ),
                        topic=str(task_input.get("topic") or task.title),
                        platform=str(task_input.get("platform") or "youtube"),
                        count=int(task_input.get("count") or 5),
                        objective=str(task_input.get("objective") or ""),
                    )
                    output = {
                        "summary": f"{len(ideas)} content ideas generated.",
                        "deliverable": "\n".join(f"- {idea.title}: {idea.hook}" for idea in ideas),
                        "key_points": [idea.title for idea in ideas],
                        "recommendations": ["Approve ideas to start script production."],
                        "assumptions": [],
                        "sources": [],
                        "confidence": "medium",
                        "_idea_ids": [str(idea.id) for idea in ideas],
                    }
                else:
                    project_id = task_input.get("project_id")
                    if not project_id:
                        raise ValidationError("content_repurpose requires project_id")
                    from app.models.content import ContentProject

                    project = self.db.get(ContentProject, uuid.UUID(str(project_id)))
                    if not project or project.business_id != business.id:
                        raise ValidationError("Content project not found for this business")
                    posts = factory.repurpose(
                        business, project, [str(p) for p in (task_input.get("platforms") or ["youtube", "tiktok", "instagram"])]
                    )
                    output = {
                        "summary": f"{len(posts)} platform-adapted drafts created.",
                        "deliverable": "Draft social posts: " + ", ".join(str(p.id) for p in posts),
                        "key_points": [f"post_id={p.id}" for p in posts],
                        "recommendations": ["Review drafts and run QA before publishing."],
                        "assumptions": [],
                        "sources": [],
                        "confidence": "medium",
                        "_social_post_ids": [str(p.id) for p in posts],
                    }
            except AppError:
                raise
            except Exception as exc:
                raise ValidationError(f"Content operation failed: {exc}") from exc
            self.db.add(TaskLog(task_id=task.id, message=f"{task.task_type} completed via content factory", level="info"))
            self.db.commit()
            self._emit(task, "agent.task.progress", phase="content_factory", progress=50)
            return {
                "output": output,
                "output_text": str(output["deliverable"]),
                "status": "running",
                "steps": [f"content_factory={task.task_type}"],
            }

        if task.task_type.endswith("_publish") or task.task_type in APPROVAL_TASK_TYPES:
            self.db.add(
                TaskLog(
                    task_id=task.id,
                    level="warning",
                    message=(
                        "External actions are executed through the publishing/approval engine, not the generic "
                        "agent runner. Create a publish workflow instead."
                    ),
                )
            )
            self.db.commit()
            return {
                "error": "External action tasks must use the dedicated publishing engine with approval.",
                "status": "blocked",
                "steps": ["blocked external action"],
            }

        policy_max = Decimal(str((business.policy or {}).get("max_cost_per_item", "0.10")))
        if policy_max <= 0:
            policy_max = Decimal("0.10")
        budget = BudgetService(self.db)
        override = bool(task_input.get("_budget_override"))
        try:
            if not override:
                budget.check_can_spend(business.id, policy_max)
        except BudgetExceededError as exc:
            approval = ApprovalRequest(
                business_id=business.id,
                task_id=task.id,
                requested_by_agent_id=agent.id,
                action_type="budget_override",
                risk_level="high",
                title=f"Budget approval required for task: {task.title}"[:300],
                description=exc.message,
                payload={"estimated_cost": str(policy_max), "details": exc.details},
            )
            self.db.add(approval)
            self.db.add(TaskLog(task_id=task.id, level="warning", message=f"Paused: {exc.message}"))
            self.db.add(
                Notification(
                    business_id=business.id,
                    severity="warning",
                    title="Task paused by budget policy",
                    message=exc.message,
                    meta={"task_id": str(task.id)},
                    created_at=datetime.now(timezone.utc),
                )
            )
            self.db.commit()
            self._emit(
                task,
                "approval.created",
                agent_id=agent.id,
                approval_id=str(approval.id),
                action_type="budget_override",
                risk_level="high",
            )
            return {
                "error": exc.message,
                "status": "awaiting_approval",
                "approval_id": str(approval.id),
                "steps": ["budget_check_failed_pending_approval"],
            }

        router = ModelRouter()
        provider, model = router.resolve_agent_model(agent.provider, agent.model, task.task_type)
        system_prompt = build_system_prompt(agent, business, self.db.scalar(
            select(BusinessBrand).where(BusinessBrand.business_id == business.id)
        ))
        prompt = build_task_prompt(
            task.title, task.description, task.task_type, state.get("context", {}), task_input
        )
        try:
            result = LLMService(self.db).complete(
                [{"role": "user", "content": prompt}],
                system=system_prompt,
                provider=provider,
                model=model,
                temperature=float(agent.temperature or 0.4),
                json_mode=True,
                business_id=business.id,
                agent_id=agent.id,
                task_id=task.id,
                request_type=task.task_type,
                max_tokens=2200,
            )
        except ProviderNotConfiguredError as exc:
            self.db.add(
                AgentExecutionLog(
                    agent_id=agent.id,
                    business_id=business.id,
                    task_id=task.id,
                    step="execute",
                    status="blocked",
                    input_summary=prompt[:2000],
                    error=exc.message[:2000],
                    started_at=started,
                    finished_at=datetime.now(timezone.utc),
                )
            )
            self.db.add(TaskLog(task_id=task.id, level="error", message=f"Provider not configured: {exc.message}"))
            self.db.add(
                Notification(
                    business_id=business.id,
                    severity="warning",
                    title="AI provider required",
                    message=f"Task '{task.title}' cannot run: {exc.message}",
                    meta={"task_id": str(task.id)},
                    created_at=datetime.now(timezone.utc),
                )
            )
            self.db.commit()
            return {"error": exc.message, "status": "blocked", "steps": ["blocked provider_not_configured"]}
        except ExternalServiceError as exc:
            task.retry_count += 1
            self.db.add(task)
            if task.retry_count <= task.max_retries:
                self.db.add(
                    TaskLog(
                        task_id=task.id,
                        level="warning",
                        message=f"Transient provider failure (attempt {task.retry_count}/{task.max_retries}): {exc.message}",
                    )
                )
                self.db.commit()
                return {
                    "error": exc.message,
                    "status": "retry_scheduled",
                    "steps": [f"retry_scheduled attempt={task.retry_count}"],
                }
            self.db.add(TaskLog(task_id=task.id, level="error", message=f"Provider failed after retries: {exc.message}"))
            self.db.commit()
            return {"error": exc.message, "status": "failed", "steps": ["failed provider after retries"]}

        budget.record_ai_spend(business.id, result.cost_usd, reason=task.task_type)
        parsed = result.try_json()
        if not isinstance(parsed, dict):
            parsed = {
                "summary": result.text[:500],
                "deliverable": result.text,
                "key_points": [],
                "recommendations": [],
                "assumptions": ["Provider returned non-JSON output; structure unavailable."],
                "sources": [],
                "confidence": "low",
            }
        duration_ms = int((datetime.now(timezone.utc) - started).total_seconds() * 1000)
        self.db.add(
            AgentExecutionLog(
                agent_id=agent.id,
                business_id=business.id,
                task_id=task.id,
                workflow_run_id=task.workflow_run_id,
                step="execute",
                status="success",
                input_summary=prompt[:2000],
                output_summary=str(parsed.get("summary", ""))[:4000],
                tokens_in=result.input_tokens,
                tokens_out=result.output_tokens,
                cost_usd=result.cost_usd,
                started_at=started,
                finished_at=datetime.now(timezone.utc),
                duration_ms=duration_ms,
                meta={"provider": result.provider, "model": result.model},
            )
        )
        self.db.add(
            AgentMessage(
                sender_agent_id=agent.id,
                business_id=business.id,
                task_id=task.id,
                message_type="task_result",
                payload={"summary": str(parsed.get("summary", ""))[:1500], "confidence": parsed.get("confidence")},
                execution_status="delivered",
            )
        )
        self.db.add(TaskLog(task_id=task.id, message="LLM execution completed and logged", level="info"))
        self.db.commit()
        self._emit(
            task,
            "agent.task.progress",
            agent_id=agent.id,
            phase="llm",
            progress=70,
            provider=result.provider,
            model=result.model,
        )

        if task.task_type in {
            "market_research",
            "research",
            "opportunity_analysis",
            "trend_research",
            "competitor_analysis",
        }:
            try:
                report = ResearchService(self.db).create_report_from_task(task, parsed)
                if report:
                    parsed["_research_report_id"] = str(report.id)
            except Exception as exc:
                self.db.add(TaskLog(task_id=task.id, level="warning", message=f"Could not persist research report: {exc}"))

        return {
            "output": parsed,
            "output_text": str(parsed.get("deliverable") or parsed.get("summary") or ""),
            "status": "running",
            "cost_usd": float(result.cost_usd),
            "tokens_in": result.input_tokens,
            "tokens_out": result.output_tokens,
            "duration_ms": duration_ms,
            "steps": [f"llm_executed provider={result.provider} model={result.model}"],
        }

    def _validate(self, state: AgentState) -> dict:
        output = state.get("output") or {}
        errors = []
        if not isinstance(output, dict) or not output:
            errors.append("Empty output")
        elif not output.get("deliverable") and not output.get("summary"):
            errors.append("Output has neither deliverable nor summary")
        text = str(state.get("output_text") or "")
        task_input = state.get("task_input") or {}
        if task_input.get("min_length") and len(text) < int(task_input["min_length"]):
            errors.append("Output shorter than required min_length")
        if errors:
            self.db.add(TaskLog(task_id=uuid.UUID(state["task_id"]), level="error", message="; ".join(errors)))
            self.db.commit()
            return {"error": "; ".join(errors), "status": "failed", "steps": ["validation_failed"]}
        return {"status": "running", "steps": ["validated"]}

    def _qa(self, state: AgentState) -> dict:
        task = self._task(state)
        output = state.get("output") or {}
        task_type = task.task_type
        if task_type not in QA_TASK_TYPES:
            return {"qa_status": "not_required", "status": "running", "steps": ["qa_skipped"]}

        text = f"{output.get('deliverable', '')} {output.get('summary', '')}".lower()
        findings: list[str] = []
        if len(text.strip()) < 60:
            findings.append("Deliverable is too short for the requested task type.")
        for phrase in BANNED_CLAIMS:
            if phrase in text:
                findings.append(f"Misleading claim pattern: '{phrase}'.")
        for placeholder in PLACEHOLDERS:
            if placeholder in text:
                findings.append(f"Placeholder text detected: '{placeholder}'.")
        if task_type in {"market_research", "opportunity_analysis", "trend_research", "competitor_analysis"}:
            if "assumptions" not in output:
                findings.append("Research output must include explicit assumptions.")
            if not output.get("sources"):
                findings.append("No sources attached; external facts remain unverified.")
        score = 92 if not findings else 60
        blocked = any("Misleading" in f or "Placeholder" in f for f in findings)

        project_id = (task.input or {}).get("project_id")
        if project_id:
            from app.models.content import ContentProject

            project = self.db.get(ContentProject, uuid.UUID(str(project_id)))
            if project and project.business_id == task.business_id:
                self.db.add(
                    ContentReview(
                        project_id=project.id,
                        business_id=task.business_id,
                        reviewer_agent_id=uuid.UUID(state["agent_id"]) if state.get("agent_id") else None,
                        review_type="quality",
                        status="failed" if blocked else "passed",
                        score=Decimal(str(score)),
                        findings=findings,
                        notes="Task-level QA gate.",
                    )
                )
                if blocked:
                    project.status = "qa_failed"
                else:
                    project.status = "qa_passed"
                self.db.add(project)
        qa_agent = resolve_agent(self.db, task.business_id, "content_quality_reviewer")
        if qa_agent:
            self.db.add(
                AgentExecutionLog(
                    agent_id=qa_agent.id,
                    business_id=task.business_id,
                    task_id=task.id,
                    step="qa_review",
                    status="success",
                    input_summary=task.title[:2000],
                    output_summary="; ".join(findings)[:4000] if findings else "QA passed with no findings.",
                    meta={"score": score, "task_type": task_type},
                )
            )
        self.db.add(
            TaskLog(
                task_id=task.id,
                level="warning" if findings else "info",
                message="QA " + ("blocked publication" if blocked else "completed"),
                data={"findings": findings, "score": score},
            )
        )
        self.db.commit()
        if blocked:
            return {
                "qa_status": "failed",
                "qa_findings": findings,
                "status": "blocked_qa",
                "error": "Blocked by QA: " + "; ".join(findings),
                "steps": ["qa_blocked"],
                "output": {**output, "_qa_score": score},
            }
        return {
            "qa_status": "passed" if not findings else "passed_with_findings",
            "qa_findings": findings,
            "status": "running",
            "steps": ["qa_passed" if not findings else "qa_passed_with_findings"],
            "output": {**output, "_qa_score": score},
        }

    def _approval_gate(self, state: AgentState) -> dict:
        task = self._task(state)
        task_input = task.input or {}
        explicit = bool(task_input.get("requires_approval"))
        if explicit or task.task_type in APPROVAL_TASK_TYPES:
            existing = self.db.scalar(
                select(ApprovalRequest).where(
                    ApprovalRequest.task_id == task.id, ApprovalRequest.status == "pending"
                )
            )
            created = False
            if not existing:
                existing = ApprovalRequest(
                    business_id=task.business_id,
                    task_id=task.id,
                    requested_by_agent_id=uuid.UUID(state["agent_id"]) if state.get("agent_id") else None,
                    action_type=str(task_input.get("approval_action") or "task_execution"),
                    risk_level=str(task_input.get("risk_level") or "high"),
                    title=f"Owner approval required: {task.title}"[:300],
                    description=task.description or "Agent output awaiting owner authorization.",
                    payload={"task_id": str(task.id), "summary": str((state.get("output") or {}).get("summary", ""))[:1000]},
                )
                self.db.add(existing)
                self.db.commit()
                created = True
            if created:
                self._emit(
                    task,
                    "approval.created",
                    agent_id=uuid.UUID(state["agent_id"]) if state.get("agent_id") else None,
                    approval_id=str(existing.id),
                    action_type=existing.action_type,
                    risk_level=existing.risk_level,
                )
            task.status = "awaiting_approval"
            self.db.add(task)
            self.db.add(TaskLog(task_id=task.id, message="Awaiting owner approval", level="warning"))
            self.db.commit()
            return {
                "status": "awaiting_approval",
                "approval_id": str(existing.id),
                "approval_required": True,
                "steps": ["approval_requested"],
            }
        return {"status": "completed", "steps": ["approval_not_required"]}

    def _finalize(self, state: AgentState) -> dict:
        task = self._task(state)
        output = state.get("output") or {}
        agent = self.db.get(AIAgent, uuid.UUID(state["agent_id"])) if state.get("agent_id") else None
        if agent:
            self.db.add(
                AgentMessage(
                    sender_agent_id=agent.id,
                    business_id=task.business_id,
                    task_id=task.id,
                    message_type="task_completed",
                    payload={"summary": str(output.get("summary", ""))[:1500]},
                    execution_status="completed",
                )
            )
            summary = f"{task.task_type}: {str(output.get('summary', ''))[:2000]}"
            self.db.add(
                AgentMemory(
                    agent_id=agent.id,
                    business_id=task.business_id,
                    layer="long_term",
                    memory_type="task_result",
                    content=summary,
                    meta={"task_id": str(task.id), "task_type": task.task_type},
                    importance=3 if task.task_type in QA_TASK_TYPES else 2,
                )
            )
        self.db.add(TaskLog(task_id=task.id, message="Task completed successfully", level="info"))
        self.db.commit()
        return {"status": "completed", "steps": ["finalized"]}

    def _fail(self, state: AgentState) -> dict:
        task = self._task(state)
        agent_id = state.get("agent_id")
        if agent_id:
            self.db.add(
                AgentExecutionLog(
                    agent_id=uuid.UUID(agent_id),
                    business_id=task.business_id,
                    task_id=task.id,
                    step="execution_failed",
                    status="failed",
                    input_summary=task.title[:2000],
                    error=str(state.get("error", ""))[:2000],
                    finished_at=datetime.now(timezone.utc),
                )
            )
        if agent_id and state.get("status") not in {"awaiting_approval"}:
            self.db.add(
                AgentMessage(
                    sender_agent_id=uuid.UUID(agent_id),
                    business_id=task.business_id,
                    task_id=task.id,
                    message_type="task_failed",
                    payload={"error": str(state.get("error", ""))[:1500]},
                    execution_status="failed",
                )
            )
        self.db.add(
            TaskLog(
                task_id=task.id,
                level="error",
                message=f"Task stopped: {state.get('status')} — {state.get('error', '')}"[:2000],
            )
        )
        self.db.commit()
        return {"steps": ["failure_recorded"]}
