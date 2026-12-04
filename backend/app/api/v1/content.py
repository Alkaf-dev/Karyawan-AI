from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter
from sqlalchemy import select

from app.core.deps import CurrentUser, DB, PaginationDep, require_business_access
from app.core.errors import NotFoundError, ValidationError
from app.models.content import (
    ContentAsset,
    ContentCalendar,
    ContentCalendarItem,
    ContentIdea,
    ContentProject,
    ContentReview,
    ContentScript,
)
from app.models.social import SocialPost
from app.schemas.content import (
    AssetOut,
    CalendarCreate,
    CalendarGenerateRequest,
    CalendarItemCreate,
    CalendarItemOut,
    CalendarItemUpdate,
    CalendarOut,
    IdeaCreate,
    IdeaGenerateRequest,
    IdeaOut,
    PillarCreate,
    PillarOut,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
    QARequest,
    RenderRequest,
    RepurposeRequest,
    ReviewOut,
    ScriptGenerateRequest,
    ScriptOut,
    ThumbnailRequest,
    VoiceoverRequest,
)
from app.models.content import ContentPillar
from app.services.agent_registry import resolve_agent
from app.services.content_factory import ContentFactory
from app.services.media import media_capabilities

router = APIRouter(tags=["content"])


def _project(db, user, project_id: uuid.UUID, minimum_role: str = "viewer") -> ContentProject:
    project = db.get(ContentProject, project_id)
    if not project:
        raise NotFoundError("Content project not found")
    require_business_access(db, user, project.business_id, minimum_role=minimum_role)
    return project


@router.get("/media/capabilities")
def get_media_capabilities(db: DB, user: CurrentUser):
    return media_capabilities(db)


@router.get("/businesses/{business_id}/content/projects", response_model=list[ProjectOut])
def list_projects(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    status_filter: str | None = None,
    content_type: str | None = None,
):
    require_business_access(db, user, business_id)
    query = select(ContentProject).where(ContentProject.business_id == business_id)
    if status_filter:
        query = query.where(ContentProject.status == status_filter)
    if content_type:
        query = query.where(ContentProject.content_type == content_type)
    return db.scalars(
        query.order_by(ContentProject.created_at.desc())
        .offset(pagination.offset)
        .limit(pagination.limit)
    ).all()


@router.post("/businesses/{business_id}/content/projects", response_model=ProjectOut, status_code=201)
def create_project(business_id: uuid.UUID, payload: ProjectCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    agent = resolve_agent(db, business_id, "content_strategist")
    project = ContentProject(
        business_id=business_id,
        brand_id=payload.brand_id,
        title=payload.title,
        description=payload.description,
        content_type=payload.content_type,
        platforms=payload.platforms,
        objective=payload.objective,
        target_audience=payload.target_audience,
        scheduled_for=payload.scheduled_for,
        created_by_agent_id=agent.id if agent else None,
        status="idea",
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.get("/content/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: uuid.UUID, db: DB, user: CurrentUser):
    return _project(db, user, project_id)


@router.patch("/content/projects/{project_id}", response_model=ProjectOut)
def update_project(project_id: uuid.UUID, payload: ProjectUpdate, db: DB, user: CurrentUser):
    project = _project(db, user, project_id, minimum_role="manager")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(project, field, value)
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


@router.post("/content/projects/{project_id}/ideas/generate", response_model=list[IdeaOut])
def generate_ideas(project_id: uuid.UUID, payload: IdeaGenerateRequest, db: DB, user: CurrentUser):
    project = _project(db, user, project_id, minimum_role="manager")
    business = require_business_access(db, user, project.business_id)
    ideas = ContentFactory(db).generate_ideas(
        business,
        project_id=project.id,
        topic=payload.topic,
        platform=payload.platform,
        count=payload.count,
        objective=payload.objective or project.objective,
    )
    return ideas


@router.get("/businesses/{business_id}/content/ideas", response_model=list[IdeaOut])
def list_ideas(
    business_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    pagination: PaginationDep,
    status_filter: str | None = None,
):
    require_business_access(db, user, business_id)
    query = select(ContentIdea).where(ContentIdea.business_id == business_id)
    if status_filter:
        query = query.where(ContentIdea.status == status_filter)
    return db.scalars(
        query.order_by(ContentIdea.created_at.desc()).offset(pagination.offset).limit(pagination.limit)
    ).all()


@router.post("/businesses/{business_id}/content/ideas", response_model=IdeaOut, status_code=201)
def create_idea(business_id: uuid.UUID, payload: IdeaCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    idea = ContentIdea(business_id=business_id, **payload.model_dump())
    db.add(idea)
    db.commit()
    db.refresh(idea)
    return idea


@router.post("/content/projects/{project_id}/script/generate", response_model=ScriptOut)
def generate_script(project_id: uuid.UUID, payload: ScriptGenerateRequest, db: DB, user: CurrentUser):
    project = _project(db, user, project_id, minimum_role="manager")
    business = require_business_access(db, user, project.business_id)
    return ContentFactory(db).generate_script(
        business,
        project,
        language=payload.language,
        duration_minutes=payload.duration_minutes,
        tone=payload.tone,
    )


@router.get("/content/projects/{project_id}/scripts", response_model=list[ScriptOut])
def list_scripts(project_id: uuid.UUID, db: DB, user: CurrentUser):
    _project(db, user, project_id)
    return db.scalars(
        select(ContentScript)
        .where(ContentScript.project_id == project_id)
        .order_by(ContentScript.version.desc())
    ).all()


@router.post("/content/projects/{project_id}/seo")
def generate_seo(project_id: uuid.UUID, db: DB, user: CurrentUser, keyword_notes: str = ""):
    project = _project(db, user, project_id, minimum_role="manager")
    business = require_business_access(db, user, project.business_id)
    return ContentFactory(db).generate_seo(business, project, keyword_notes)


@router.post("/content/projects/{project_id}/qa", response_model=list[ReviewOut])
def run_qa(project_id: uuid.UUID, payload: QARequest, db: DB, user: CurrentUser):
    project = _project(db, user, project_id, minimum_role="manager")
    business = require_business_access(db, user, project.business_id)
    return ContentFactory(db).run_qa(business, project, payload.review_types)


@router.get("/content/projects/{project_id}/assets", response_model=list[AssetOut])
def list_assets(project_id: uuid.UUID, db: DB, user: CurrentUser):
    _project(db, user, project_id)
    return db.scalars(
        select(ContentAsset)
        .where(ContentAsset.project_id == project_id)
        .order_by(ContentAsset.created_at.desc())
    ).all()


@router.get("/content/projects/{project_id}/reviews", response_model=list[ReviewOut])
def list_reviews(project_id: uuid.UUID, db: DB, user: CurrentUser):
    _project(db, user, project_id)
    return db.scalars(
        select(ContentReview)
        .where(ContentReview.project_id == project_id)
        .order_by(ContentReview.created_at.desc())
    ).all()


@router.post("/content/projects/{project_id}/thumbnail", response_model=AssetOut)
def generate_thumbnail(project_id: uuid.UUID, payload: ThumbnailRequest, db: DB, user: CurrentUser):
    project = _project(db, user, project_id, minimum_role="manager")
    business = require_business_access(db, user, project.business_id)
    return ContentFactory(db).generate_thumbnail(business, project, payload.prompt)


@router.post("/content/projects/{project_id}/voiceover", response_model=AssetOut)
def generate_voiceover(project_id: uuid.UUID, payload: VoiceoverRequest, db: DB, user: CurrentUser):
    project = _project(db, user, project_id, minimum_role="manager")
    business = require_business_access(db, user, project.business_id)
    return ContentFactory(db).generate_voiceover(business, project, payload.text)


@router.post("/content/projects/{project_id}/render", response_model=AssetOut)
def render_video(project_id: uuid.UUID, payload: RenderRequest, db: DB, user: CurrentUser):
    project = _project(db, user, project_id, minimum_role="manager")
    business = require_business_access(db, user, project.business_id)
    return ContentFactory(db).render_video(business, project, payload.aspect_ratio)


@router.post("/content/projects/{project_id}/repurpose")
def repurpose(project_id: uuid.UUID, payload: RepurposeRequest, db: DB, user: CurrentUser):
    project = _project(db, user, project_id, minimum_role="manager")
    business = require_business_access(db, user, project.business_id)
    posts = ContentFactory(db).repurpose(business, project, payload.platforms)
    return {"post_ids": [post.id for post in posts], "count": len(posts)}


@router.get("/businesses/{business_id}/content/calendars", response_model=list[CalendarOut])
def list_calendars(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(ContentCalendar)
        .where(ContentCalendar.business_id == business_id)
        .order_by(ContentCalendar.created_at.desc())
    ).all()


@router.post("/businesses/{business_id}/content/calendars", response_model=CalendarOut, status_code=201)
def create_calendar(business_id: uuid.UUID, payload: CalendarCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    calendar = ContentCalendar(business_id=business_id, name=payload.name, month=payload.month)
    db.add(calendar)
    db.commit()
    db.refresh(calendar)
    return calendar


@router.post("/businesses/{business_id}/content/calendars/generate", response_model=CalendarOut)
def generate_calendar(
    business_id: uuid.UUID, payload: CalendarGenerateRequest, db: DB, user: CurrentUser
):
    business = require_business_access(db, user, business_id, minimum_role="manager")
    return ContentFactory(db).generate_calendar(
        business,
        name=payload.name or f"{payload.month} {payload.platform} calendar",
        month=payload.month,
        platform=payload.platform,
        posts_per_week=payload.posts_per_week,
        topics=payload.topics,
    )


@router.get("/content/calendars/{calendar_id}/items", response_model=list[CalendarItemOut])
def list_calendar_items(calendar_id: uuid.UUID, db: DB, user: CurrentUser):
    calendar = db.get(ContentCalendar, calendar_id)
    if not calendar:
        raise NotFoundError("Calendar not found")
    require_business_access(db, user, calendar.business_id)
    return db.scalars(
        select(ContentCalendarItem)
        .where(ContentCalendarItem.calendar_id == calendar_id)
        .order_by(ContentCalendarItem.scheduled_date.asc())
    ).all()


@router.post("/content/calendars/{calendar_id}/items", response_model=CalendarItemOut, status_code=201)
def create_calendar_item(
    calendar_id: uuid.UUID, payload: CalendarItemCreate, db: DB, user: CurrentUser
):
    calendar = db.get(ContentCalendar, calendar_id)
    if not calendar:
        raise NotFoundError("Calendar not found")
    require_business_access(db, user, calendar.business_id, minimum_role="manager")
    if payload.scheduled_date.year < date.today().year - 1:
        raise ValidationError("Scheduled date looks invalid")
    item = ContentCalendarItem(
        calendar_id=calendar_id,
        business_id=calendar.business_id,
        platform=payload.platform,
        scheduled_date=payload.scheduled_date,
        title=payload.title,
        content_idea_id=payload.content_idea_id,
        content_project_id=payload.content_project_id,
        notes=payload.notes,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.patch("/content/calendar-items/{item_id}", response_model=CalendarItemOut)
def update_calendar_item(
    item_id: uuid.UUID, payload: CalendarItemUpdate, db: DB, user: CurrentUser
):
    item = db.get(ContentCalendarItem, item_id)
    if not item:
        raise NotFoundError("Calendar item not found")
    require_business_access(db, user, item.business_id, minimum_role="manager")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


@router.get("/businesses/{business_id}/content/pillars", response_model=list[PillarOut])
def list_pillars(business_id: uuid.UUID, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id)
    return db.scalars(
        select(ContentPillar).where(ContentPillar.business_id == business_id)
    ).all()


@router.post("/businesses/{business_id}/content/pillars", response_model=PillarOut, status_code=201)
def create_pillar(business_id: uuid.UUID, payload: PillarCreate, db: DB, user: CurrentUser):
    require_business_access(db, user, business_id, minimum_role="manager")
    pillar = ContentPillar(business_id=business_id, **payload.model_dump())
    db.add(pillar)
    db.commit()
    db.refresh(pillar)
    return pillar
