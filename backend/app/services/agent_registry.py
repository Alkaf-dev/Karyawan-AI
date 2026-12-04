from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.agent import AgentAssignment, AgentDepartment, AIAgent
from app.seeds.org import AGENT_ROLES, DEPARTMENTS

# Deterministic mapping from operational task types to the employee who owns them.
TASK_ROLE_MAP: dict[str, str] = {
    "market_research": "market_researcher",
    "research": "market_researcher",
    "trend_research": "trend_researcher",
    "competitor_analysis": "competitor_analyst",
    "audience_research": "audience_researcher",
    "opportunity_analysis": "business_opportunity_analyst",
    "strategy": "business_strategist",
    "business_plan": "business_strategist",
    "brand_identity": "brand_manager",
    "product_research": "product_researcher",
    "growth_strategy": "growth_strategist",
    "content_plan": "content_strategist",
    "ideation": "content_strategist",
    "calendar_planning": "content_strategist",
    "script": "scriptwriter",
    "copy": "copywriter",
    "seo": "seo_specialist",
    "storytelling": "storytelling_specialist",
    "fact_check": "fact_checker",
    "thumbnail": "thumbnail_designer",
    "image_generation": "graphic_designer",
    "video_production": "video_producer",
    "video_editing": "video_editor",
    "tts": "voiceover_producer",
    "subtitles": "subtitle_specialist",
    "youtube_publish": "youtube_manager",
    "youtube_analytics": "youtube_manager",
    "tiktok_publish": "tiktok_manager",
    "instagram_publish": "instagram_manager",
    "facebook_publish": "facebook_manager",
    "x_publish": "x_manager",
    "pinterest_publish": "pinterest_manager",
    "affiliate": "affiliate_manager",
    "affiliate_research": "affiliate_manager",
    "sponsorship": "sponsorship_manager",
    "digital_product": "digital_product_manager",
    "conversion": "conversion_optimizer",
    "revenue_analysis": "revenue_analyst",
    "financial_report": "financial_controller",
    "expense_analysis": "expense_analyst",
    "budget_check": "budget_manager",
    "profitability": "profitability_analyst",
    "quality_review": "content_quality_reviewer",
    "qa": "content_quality_reviewer",
    "compliance": "copyright_compliance_reviewer",
    "platform_policy": "platform_policy_reviewer",
    "technical_qa": "technical_qa_agent",
    "executive_report": "ceo",
    "operations": "coo",
    "analytics_review": "growth_strategist",
    "content_calendar": "content_strategist",
    "content_ideas": "content_strategist",
    "content_repurpose": "copywriter",
    "general": "coo",
}

PLATFORM_MANAGER_MAP = {
    "youtube": "youtube_manager",
    "tiktok": "tiktok_manager",
    "instagram": "instagram_manager",
    "facebook": "facebook_manager",
    "x": "x_manager",
    "pinterest": "pinterest_manager",
}


def ensure_departments(db: Session) -> dict[str, AgentDepartment]:
    departments: dict[str, AgentDepartment] = {}
    created = False
    for spec in DEPARTMENTS:
        department = db.scalar(select(AgentDepartment).where(AgentDepartment.key == spec["key"]))
        if not department:
            department = AgentDepartment(**spec)
            db.add(department)
            created = True
        departments[spec["key"]] = department
    if created:
        db.commit()
        for department in departments.values():
            db.refresh(department)
    return departments


def ensure_global_agents(db: Session, departments: dict[str, AgentDepartment] | None = None) -> list[AIAgent]:
    departments = departments or ensure_departments(db)
    created = False
    agents: list[AIAgent] = []
    for spec in AGENT_ROLES:
        agent = db.scalar(
            select(AIAgent).where(AIAgent.role_key == spec["role_key"], AIAgent.business_id.is_(None))
        )
        if not agent:
            department = departments.get(spec["department"])
            agent = AIAgent(
                business_id=None,
                department_id=department.id if department else None,
                name=spec["name"],
                role_key=spec["role_key"],
                role_title=spec["role_title"],
                description=spec["description"],
                seniority=spec["seniority"],
                permission_level=spec["permission_level"],
                reports_to_role_key=spec.get("reports_to"),
                status="active",
                capabilities=spec["capabilities"],
                system_prompt=spec["system_prompt"],
                config={"platform": spec.get("platform")} if spec.get("platform") else {},
            )
            db.add(agent)
            created = True
        agents.append(agent)
    if created:
        db.commit()
        for agent in agents:
            db.refresh(agent)
    return agents


def assign_agents_to_business(db: Session, business_id: uuid.UUID) -> int:
    """Assign every active shared employee to a business (idempotent)."""
    ensure_global_agents(db)
    existing = {
        row.agent_id
        for row in db.scalars(
            select(AgentAssignment).where(AgentAssignment.business_id == business_id)
        ).all()
    }
    agents = db.scalars(
        select(AIAgent).where(
            AIAgent.status == "active",
            or_(AIAgent.business_id.is_(None), AIAgent.business_id == business_id),
        )
    ).all()
    added = 0
    for agent in agents:
        if agent.id not in existing:
            db.add(
                AgentAssignment(
                    agent_id=agent.id,
                    business_id=business_id,
                    responsibility=agent.role_title,
                    is_active=True,
                )
            )
            added += 1
    if added:
        db.commit()
    return added


def role_for_task(task_type: str, platform: str | None = None) -> str:
    if platform and task_type.endswith("publish") and platform in PLATFORM_MANAGER_MAP:
        return PLATFORM_MANAGER_MAP[platform]
    return TASK_ROLE_MAP.get(task_type, "coo")


def resolve_agent(
    db: Session, business_id: uuid.UUID, role_key: str
) -> AIAgent | None:
    """Prefer a business-specific clone, then a shared employee assigned to the business."""
    business_specific = db.scalar(
        select(AIAgent).where(
            AIAgent.role_key == role_key,
            AIAgent.business_id == business_id,
            AIAgent.status == "active",
        )
    )
    if business_specific:
        return business_specific
    shared = db.scalar(
        select(AIAgent).where(
            AIAgent.role_key == role_key,
            AIAgent.business_id.is_(None),
            AIAgent.status == "active",
        )
    )
    if not shared:
        return None
    assignment = db.scalar(
        select(AgentAssignment).where(
            AgentAssignment.agent_id == shared.id,
            AgentAssignment.business_id == business_id,
            AgentAssignment.is_active.is_(True),
        )
    )
    return shared if assignment else None


def get_agents_for_business(db: Session, business_id: uuid.UUID, include_shared: bool = True) -> list[AIAgent]:
    assigned_ids = {
        a.agent_id
        for a in db.scalars(
            select(AgentAssignment).where(AgentAssignment.business_id == business_id, AgentAssignment.is_active.is_(True))
        ).all()
    }
    conditions = [AIAgent.business_id == business_id]
    if include_shared:
        conditions.append(AIAgent.business_id.is_(None))
    agents = db.scalars(select(AIAgent).where(or_(*conditions))).all()
    if include_shared:
        agents = [a for a in agents if a.business_id == business_id or a.id in assigned_ids]
    return sorted(agents, key=lambda a: a.name)


def touch_agent_last_active(db: Session, agent: AIAgent) -> None:
    config = dict(agent.config or {})
    config["last_active_at"] = datetime.now(timezone.utc).isoformat()
    agent.config = config
    db.add(agent)
    db.commit()
