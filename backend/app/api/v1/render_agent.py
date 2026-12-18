"""Laptop render agent: the owner's computer draws story-video pictures and clips (local ComfyUI).

Agent endpoints authenticate with the shared RENDER_AGENT_TOKEN (Bearer); owner endpoints use the
normal login. Nothing here publishes anything: the result is a video asset the owner reviews.
"""
from __future__ import annotations

import hmac
import uuid

from fastapi import APIRouter, Depends, Header, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.deps import CurrentUser, DB, require_business_access
from app.core.errors import AuthenticationError, NotFoundError, ValidationError
from app.models.content import ContentProject
from app.services.local_render import LocalRenderService

router = APIRouter(tags=["render-agent"])


def require_agent(authorization: str = Header(default="")) -> None:
    token = settings.render_agent_token
    if not token:
        raise NotFoundError("The render agent is not enabled on this server.")
    supplied = authorization.removeprefix("Bearer ").strip()
    if not supplied or not hmac.compare_digest(supplied.encode(), token.encode()):
        raise AuthenticationError("Invalid render agent token.")


Agent = Depends(require_agent)


class ClaimRequest(BaseModel):
    agent: str = Field(default="laptop", max_length=80)
    # what this laptop can draw; absent = anime only (old agents)
    styles: list[str] = Field(default_factory=lambda: ["anime"], max_length=10)


class FailRequest(BaseModel):
    error: str = Field(default="", max_length=1000)


class LocalRenderRequest(BaseModel):
    aspect_ratio: str = Field(default="16:9", pattern="^(16:9|9:16|1:1)$")


@router.post("/render-agent/claim", dependencies=[Agent])
def claim(payload: ClaimRequest, db: DB):
    job = LocalRenderService(db).claim(payload.agent, payload.styles)
    if not job:
        return Response(status_code=204)
    return {
        "id": str(job.id),
        "kind": job.kind,
        "style": job.style,
        "prompt": job.prompt,
        "width": job.width,
        "height": job.height,
        "seconds": job.seconds,
        "input": f"/api/v1/render-agent/jobs/{job.id}/input" if job.kind == "clip" else None,
    }


@router.get("/render-agent/jobs/{job_id}/input", dependencies=[Agent])
def job_input(job_id: uuid.UUID, db: DB):
    service = LocalRenderService(db)
    path = service.input_path(service.get_job(job_id))
    if not path.exists():
        raise NotFoundError("The input picture is missing from storage.")
    return FileResponse(path, media_type="image/png")


@router.post("/render-agent/jobs/{job_id}/complete", dependencies=[Agent])
async def job_complete(job_id: uuid.UUID, request: Request, db: DB):
    data = await request.body()
    if not data:
        raise ValidationError("Send the rendered file as the request body.")
    service = LocalRenderService(db)
    job = service.complete(service.get_job(job_id), data)
    return {"id": str(job.id), "status": job.status}


@router.post("/render-agent/jobs/{job_id}/fail", dependencies=[Agent])
def job_fail(job_id: uuid.UUID, payload: FailRequest, db: DB):
    service = LocalRenderService(db)
    job = service.fail(service.get_job(job_id), payload.error)
    return {"id": str(job.id), "status": job.status}


def _project(db, user, project_id: uuid.UUID, minimum_role: str) -> ContentProject:
    project = db.get(ContentProject, project_id)
    if not project:
        raise NotFoundError("Content project not found")
    require_business_access(db, user, project.business_id, minimum_role=minimum_role)
    return project


@router.get("/content/projects/{project_id}/local-render")
def local_render_progress(project_id: uuid.UUID, db: DB, user: CurrentUser):
    return LocalRenderService(db).progress(_project(db, user, project_id, "viewer"))


@router.post("/content/projects/{project_id}/local-render")
def start_local_render(project_id: uuid.UUID, payload: LocalRenderRequest, db: DB, user: CurrentUser):
    project = _project(db, user, project_id, "manager")
    business = require_business_access(db, user, project.business_id, minimum_role="manager")
    return LocalRenderService(db).start(business, project, payload.aspect_ratio)


@router.post("/content/projects/{project_id}/local-render/cancel")
def cancel_local_render(project_id: uuid.UUID, db: DB, user: CurrentUser):
    return LocalRenderService(db).cancel(_project(db, user, project_id, "manager"))
