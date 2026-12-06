"""YouTube Shorts cut from a project's finished story video. Nothing here publishes anything."""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.deps import CurrentUser, DB, require_business_access
from app.core.errors import NotFoundError
from app.models.content import ContentProject
from app.services.shorts import ShortsService

router = APIRouter(tags=["content"])


class ShortsRequest(BaseModel):
    count: int = Field(default=3, ge=1, le=5)


def _project(db, user, project_id: uuid.UUID, minimum_role: str) -> ContentProject:
    project = db.get(ContentProject, project_id)
    if not project:
        raise NotFoundError("Content project not found")
    require_business_access(db, user, project.business_id, minimum_role=minimum_role)
    return project


@router.get("/content/projects/{project_id}/shorts")
def list_shorts(project_id: uuid.UUID, db: DB, user: CurrentUser):
    return ShortsService(db).list(_project(db, user, project_id, "viewer"))


@router.post("/content/projects/{project_id}/shorts")
def make_shorts(project_id: uuid.UUID, payload: ShortsRequest, db: DB, user: CurrentUser):
    project = _project(db, user, project_id, "manager")
    business = require_business_access(db, user, project.business_id, minimum_role="manager")
    return ShortsService(db).start(business, project, payload.count)
