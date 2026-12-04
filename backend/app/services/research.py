from __future__ import annotations

import json
import uuid
from decimal import Decimal

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ProviderNotConfiguredError
from app.models.agent import AgentExecutionLog, AgentMessage
from app.models.business import Business
from app.models.research import BusinessOpportunity, KeywordResearch, ResearchProject, ResearchReport
from app.services.ai import LLMService
from app.services.agent_registry import resolve_agent
from app.services.budget import BudgetService
from app.services.research_sources import WebSearchClient

RESEARCH_SYSTEM = (
    "You are a rigorous market research analyst for a digital business portfolio. "
    "Use only the provided web research sources for external facts; cite their URLs. "
    "Anything not backed by a source must be listed as an assumption or hypothesis. "
    "Do not fabricate statistics, market sizes or competitor metrics. "
    "Return ONLY JSON with keys: executive_summary, methodology, findings "
    "(array of {claim, evidence, source_url, verified}), sources (array of {title,url}), "
    "assumptions (array of strings), confidence ('low'|'medium'|'high'), "
    "opportunities (array of {title, niche, description, monetization_paths, "
    "competition_level, estimated_effort, risk_level, score, rationale})."
)


class ResearchService:
    def __init__(self, db: Session):
        self.db = db

    def run_project(self, project: ResearchProject, *, budget_override: bool = False) -> ResearchReport:
        business = self.db.get(Business, project.business_id)
        if not business:
            raise ValueError("Business not found for research project")

        sources = WebSearchClient().search(project.objective, max_results=6)
        sources_block = json.dumps(sources, indent=2) if sources else "NO EXTERNAL SOURCES AVAILABLE"

        estimate = Decimal("0.03")
        budget = BudgetService(self.db)
        if not budget_override:
            budget.check_can_spend(project.business_id, estimate)

        agent = resolve_agent(self.db, project.business_id, "market_researcher")
        llm = LLMService(self.db)
        result = llm.complete(
            [
                {
                    "role": "user",
                    "content": (
                        f"Business: {business.name} (niche: {business.niche or 'unspecified'})\n"
                        f"Research objective: {project.objective}\n"
                        f"Research type: {project.research_type}\n\n"
                        f"WEB RESEARCH SOURCES:\n{sources_block}\n\n"
                        "Produce a decision-grade research report. If source data is missing, say so explicitly "
                        "and label every unverified statement as an assumption."
                    ),
                }
            ],
            system=RESEARCH_SYSTEM,
            provider=agent.provider if agent and agent.provider else None,
            model=agent.model if agent and agent.model else settings.strategy_llm_model,
            json_mode=True,
            business_id=business.id,
            agent_id=agent.id if agent else None,
            request_type="research",
            max_tokens=4000,
        )
        budget.record_ai_spend(business.id, result.cost_usd, reason="research_report")

        data = result.try_json()
        if not isinstance(data, dict):
            data = {
                "executive_summary": result.text[:3000],
                "methodology": "Model returned unstructured output; review required.",
                "findings": [],
                "sources": sources,
                "assumptions": ["Structured research output could not be parsed."],
                "confidence": "low",
                "opportunities": [],
            }

        stored_sources = data.get("sources") or []
        if not isinstance(stored_sources, list):
            stored_sources = []
        assumed = [str(a) for a in (data.get("assumptions") or [])]
        if not sources:
            assumed.append(
                "No external web research provider is configured; external facts were not retrieved or verified."
            )

        findings = data.get("findings") or []
        verified_count = 0
        if isinstance(findings, list):
            for finding in findings:
                if isinstance(finding, dict) and finding.get("source_url"):
                    verified_count += 1
        verified_count += len([s for s in stored_sources if isinstance(s, dict) and s.get("url")]) if not findings else 0

        report = ResearchReport(
            project_id=project.id,
            business_id=business.id,
            title=project.title,
            executive_summary=str(data.get("executive_summary") or "")[:10000],
            methodology=str(
                data.get("methodology")
                or ("LLM synthesis over retrieved web sources." if sources else "LLM synthesis without external retrieval.")
            )[:5000],
            findings=findings if isinstance(findings, list) else [],
            sources=stored_sources,
            assumptions=assumed,
            confidence=str(data.get("confidence") or ("medium" if sources else "low"))[:20],
            verified_facts_count=verified_count,
            status="completed",
        )
        self.db.add(report)
        project.status = "completed"
        self.db.add(project)

        for opportunity in data.get("opportunities") or []:
            if not isinstance(opportunity, dict) or not opportunity.get("title"):
                continue
            score = opportunity.get("score")
            try:
                score_value = Decimal(str(score)) if score is not None else None
            except Exception:
                score_value = None
            self.db.add(
                BusinessOpportunity(
                    business_id=business.id,
                    title=str(opportunity["title"])[:300],
                    niche=str(opportunity.get("niche") or business.niche)[:200],
                    description=str(opportunity.get("description") or "")[:10000],
                    competition_level=str(opportunity.get("competition_level") or "unknown")[:40],
                    monetization_paths=opportunity.get("monetization_paths") or [],
                    estimated_effort=str(opportunity.get("estimated_effort") or "medium")[:40],
                    risk_level=str(opportunity.get("risk_level") or "medium")[:40],
                    score=score_value,
                    rationale=str(opportunity.get("rationale") or "")[:10000],
                    assumptions=assumed,
                    status="proposed",
                )
            )

        if agent:
            self.db.add(
                AgentExecutionLog(
                    agent_id=agent.id,
                    business_id=business.id,
                    step="research_report",
                    status="success",
                    input_summary=project.objective[:2000],
                    output_summary=report.executive_summary[:4000],
                    tokens_in=result.input_tokens,
                    tokens_out=result.output_tokens,
                    cost_usd=result.cost_usd,
                    duration_ms=result.latency_ms,
                    meta={"project_id": str(project.id), "sources": len(stored_sources)},
                )
            )
            self.db.add(
                AgentMessage(
                    sender_agent_id=agent.id,
                    recipient_agent_id=None,
                    business_id=business.id,
                    message_type="research_completed",
                    payload={"project_id": str(project.id), "report_id": str(report.id)},
                    execution_status="completed",
                )
            )
        self.db.commit()
        self.db.refresh(report)
        return report

    def create_project(
        self,
        business_id: uuid.UUID,
        title: str,
        objective: str,
        research_type: str,
    ) -> ResearchProject:
        project = ResearchProject(
            business_id=business_id,
            title=title,
            objective=objective,
            research_type=research_type,
            status="running",
        )
        self.db.add(project)
        self.db.commit()
        self.db.refresh(project)
        return project

    def create_report_from_task(self, task, output: dict) -> ResearchReport | None:
        """Used by the agent executor so research tasks leave durable report records."""
        task_input = task.input or {}
        objective = str(task_input.get("objective") or task.description or task.title)
        if not objective:
            return None
        project = None
        if task_input.get("research_project_id"):
            try:
                project = self.db.get(ResearchProject, uuid.UUID(str(task_input["research_project_id"])))
            except (ValueError, TypeError):
                project = None
            if project and (project.business_id != task.business_id or project.status == "completed"):
                project = None
        if project is None:
            project = self.create_project(
                task.business_id,
                title=str(task_input.get("title") or task.title)[:300],
                objective=objective,
                research_type=str(task_input.get("research_type") or "market"),
            )
        report = ResearchReport(
            project_id=project.id,
            business_id=task.business_id,
            title=project.title,
            executive_summary=str(output.get("summary") or "")[:10000],
            methodology="Generated by assigned AI employee during task execution.",
            findings=[{"claim": point} for point in (output.get("key_points") or []) if isinstance(point, str)],
            sources=output.get("sources") or [],
            assumptions=output.get("assumptions") or [],
            confidence=str(output.get("confidence") or "low")[:20],
            verified_facts_count=len(
                [s for s in (output.get("sources") or []) if isinstance(s, dict) and s.get("url")]
            ),
            status="completed",
        )
        self.db.add(report)
        project.status = "completed"
        self.db.add(project)
        self.db.commit()
        self.db.refresh(report)
        return report


def try_provider_configured(db: Session) -> bool:
    from app.services.ai import provider_is_configured

    return provider_is_configured(db, settings.default_llm_provider)


def ensure_provider(db: Session) -> None:
    from app.services.ai import provider_is_configured

    if not provider_is_configured(db, settings.default_llm_provider):
        raise ProviderNotConfiguredError(
            "No AI provider is configured. Research generation requires an active LLM provider.",
            details={"status": "awaiting_credentials"},
        )
