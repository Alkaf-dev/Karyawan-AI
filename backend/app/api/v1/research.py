from __future__ import annotations

import uuid

from fastapi import APIRouter
from sqlalchemy import select

from app.core.deps import CurrentUser, DB, PaginationDep, require_business_access
from app.core.errors import NotFoundError
from app.models.research import (
    BusinessOpportunity,
    CompetitorProfile,
    KeywordResearch,
    MarketTrend,
    ResearchProject,
    ResearchReport,
)
from app.models.workflow import Task
from app.schemas.research import (
    CompetitorCreate,
    CompetitorOut,
    KeywordCreate,
    KeywordOut,
    OpportunityCreate,
    OpportunityOut,
    ResearchProjectOut,
    ResearchReportOut,
    ResearchRequest,
    TrendCreate,
    TrendOut,
)
from app.services.agent_registry import resolve_agent
from app.services.audit import record_audit

router = APIRouter(tags=["research"])

_RESEARCH_TASK_TYPES = {
    "market": "market_research",
    "opportunity": "opportunity_analysis",
    "trend": "trend_research",
    "competitor": "competitor_analysis",
    "audience": "audience_research",
    "keyword": "keyword_research",
}


def _task_type(research_type: str) -> str:
    return _RESEARCH_TASK_TYPES.get(research_type, "market_research")


def _project(db, user, project_id: uuid.UUID) -> ResearchProject:
    project = db.get(ResearchProject, project_id)
    if not project:
        raise NotFoundError("Research project not found")
    require_business_access(db, user, project.business_id)
    return project


def _run_project(db, user, project: ResearchProject) -> Task:
    agent = resolve_agent(db, project.business_id, "market_researcher")
    task = Task(
        business_id=project.business_id,
        title=project.title,
        description=project.objective,
        task_type=_task_type(project.research_type),
        priority="normal",
        status="pending",
        assigned_agent_id=agent.id if agent else None,
        input={
            "objective": project.objective,
            "title": project.title,
            "research_type": project.research_type,
            "research_project_id": str(project.id),
        },
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    from app.services.task_executor import TaskExecutor

    executed = TaskExecutor(db).execute(task.id)
    if executed.status in {"blocked", "failed", "cancelled", "awaiting_approval"}:
        project.status = executed.status
        db.add(project)
        db.commit()
        db.refresh(project)
    record_audit(
        db,
        action="research.run",
        user_id=user.id,
        business_id=project.business_id,
        entity_type="research_project",
        entity_id=str(project.id),
        details={"task_status": executed.status},
        commit=True,
    )
    return executed


@router.get("/businesses/{business_id}/research/projects", response_model=list[ResearchProjectOut])
def list_projects(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    status_filter: str | None = None,
):
    require_business_access(db, user, business_id)
    query = select(ResearchProject).where(ResearchProject.business_id == business_id)
    if status_filter:
        query = query.where(ResearchProject.status == status_filter)
    return db.scalars(
        query.order_by(ResearchProject.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.post("/businesses/{business_id}/research/projects", status_code=201)
def create_project(business_id: uuid.UUID, payload: ResearchRequest, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    project = ResearchProject(
        business_id=business_id,
        title=payload.title,
        objective=payload.objective,
        research_type=payload.research_type,
        status="running" if payload.run_now else "pending",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    task = None
    report = None
    if payload.run_now:
        task = _run_project(db, user, project)
        db.refresh(project)
        report = db.scalar(
            select(ResearchReport)
            .where(ResearchReport.project_id == project.id)
            .order_by(ResearchReport.created_at.desc())
        )
    return {
        "project": ResearchProjectOut.model_validate(project),
        "task_status": task.status if task else "not_started",
        "task_error": task.error if task else "",
        "report": ResearchReportOut.model_validate(report) if report else None,
    }


@router.get("/research/projects/{project_id}", response_model=ResearchProjectOut)
def get_project(project_id: uuid.UUID, db: DB, user: CurrentUser):
    return _project(db, user, project_id)


@router.post("/research/projects/{project_id}/run")
def run_project(project_id: uuid.UUID, db: DB, user: CurrentUser):
    project = _project(db, user, project_id)
    require_business_access(db, user, project.business_id, minimum_role="manager")
    project.status = "running"
    db.add(project)
    db.commit()
    task = _run_project(db, user, project)
    db.refresh(project)
    report = db.scalar(
        select(ResearchReport)
        .where(ResearchReport.project_id == project.id)
        .order_by(ResearchReport.created_at.desc())
    )
    return {
        "project": ResearchProjectOut.model_validate(project),
        "task_status": task.status,
        "task_error": task.error,
        "report": ResearchReportOut.model_validate(report) if report else None,
    }


@router.get("/businesses/{business_id}/research/reports", response_model=list[ResearchReportOut])
def list_reports(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    project_id: uuid.UUID | None = None,
):
    require_business_access(db, user, business_id)
    query = select(ResearchReport).where(ResearchReport.business_id == business_id)
    if project_id:
        query = query.where(ResearchReport.project_id == project_id)
    return db.scalars(
        query.order_by(ResearchReport.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.get("/research/reports/{report_id}", response_model=ResearchReportOut)
def get_report(report_id: uuid.UUID, db: DB, user: CurrentUser):
    report = db.get(ResearchReport, report_id)
    if not report:
        raise NotFoundError("Research report not found")
    require_business_access(db, user, report.business_id)
    return report


@router.get("/businesses/{business_id}/research/trends", response_model=list[TrendOut])
def list_trends(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(MarketTrend)
        .where(MarketTrend.business_id == business_id)
        .order_by(MarketTrend.captured_at.desc())
    ).all()


@router.post("/businesses/{business_id}/research/trends", response_model=TrendOut, status_code=201)
def create_trend(business_id: uuid.UUID, payload: TrendCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    trend = MarketTrend(business_id=business_id, **payload.model_dump())
    db.add(trend)
    db.commit()
    db.refresh(trend)
    return trend


@router.get("/businesses/{business_id}/research/competitors", response_model=list[CompetitorOut])
def list_competitors(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(CompetitorProfile)
        .where(CompetitorProfile.business_id == business_id)
        .order_by(CompetitorProfile.created_at.desc())
    ).all()


@router.post("/businesses/{business_id}/research/competitors", response_model=CompetitorOut, status_code=201)
def create_competitor(business_id: uuid.UUID, payload: CompetitorCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    competitor = CompetitorProfile(business_id=business_id, **payload.model_dump())
    db.add(competitor)
    db.commit()
    db.refresh(competitor)
    return competitor


@router.get("/businesses/{business_id}/research/keywords", response_model=list[KeywordOut])
def list_keywords(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(KeywordResearch)
        .where(KeywordResearch.business_id == business_id)
        .order_by(KeywordResearch.created_at.desc())
    ).all()


@router.post("/businesses/{business_id}/research/keywords", response_model=KeywordOut, status_code=201)
def create_keyword(business_id: uuid.UUID, payload: KeywordCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    keyword = KeywordResearch(business_id=business_id, **payload.model_dump())
    db.add(keyword)
    db.commit()
    db.refresh(keyword)
    return keyword


@router.get("/businesses/{business_id}/research/opportunities", response_model=list[OpportunityOut])
def list_opportunities(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(BusinessOpportunity)
        .where(BusinessOpportunity.business_id == business_id)
        .order_by(BusinessOpportunity.created_at.desc())
    ).all()


@router.post("/businesses/{business_id}/research/opportunities", response_model=OpportunityOut, status_code=201)
def create_opportunity(business_id: uuid.UUID, payload: OpportunityCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    opportunity = BusinessOpportunity(business_id=business_id, **payload.model_dump())
    db.add(opportunity)
    db.commit()
    db.refresh(opportunity)
    return opportunity
