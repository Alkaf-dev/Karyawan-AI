"""Sirah film: series and characters (the owner makes the clips in Google Flow)."""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.errors import ValidationError
from app.core.deps import CurrentUser, DB, require_business_access
from app.models.film import FilmCharacter, FilmPlanItem, FilmSeries
from app.services.film_service import FilmService

log = logging.getLogger(__name__)
router = APIRouter(tags=["films"])


class SeriesCreate(BaseModel):
    business_id: uuid.UUID
    title: str = Field(min_length=1, max_length=300)


class CharacterCreate(BaseModel):
    key: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    kind: str = Field(default="ordinary", max_length=20)
    description: str = Field(default="", max_length=4000)


def _character(c: FilmCharacter) -> dict:
    return {
        "id": str(c.id),
        "key": c.key,
        "name": c.name,
        "kind": c.kind,
        "description": c.description,
        "sheet_asset_id": str(c.sheet_asset_id) if c.sheet_asset_id else None,
    }


def _series(service: FilmService, s: FilmSeries, *, with_episodes: bool = False) -> dict:
    data = {
        "id": str(s.id),
        "business_id": str(s.business_id),
        "title": s.title,
        "style": s.style,
        "rules_note": s.rules_note,
        "extra_forbidden": list(s.extra_forbidden or []),
        "plan_status": s.plan_status,
        "plan_error": s.plan_error,
        "characters": [_character(c) for c in service.characters(s.id)],
    }
    if with_episodes:
        data["episodes"] = service.episode_summaries(s.id)
    return data


@router.post("/films/series", status_code=201)
def create_series(payload: SeriesCreate, user: CurrentUser, db: DB):
    business = require_business_access(db, user, payload.business_id, minimum_role="manager")
    service = FilmService(db)
    return _series(service, service.create_series(business, payload.title))


@router.get("/films/series")
def list_series(business_id: uuid.UUID, user: CurrentUser, db: DB):
    require_business_access(db, user, business_id, minimum_role="viewer")
    service = FilmService(db)
    return [_series(service, s, with_episodes=True) for s in service.list_series(business_id)]


@router.post("/films/series/{series_id}/characters", status_code=201)
def add_character(series_id: uuid.UUID, payload: CharacterCreate, user: CurrentUser, db: DB):
    service = FilmService(db)
    series = service.get_series(series_id)
    require_business_access(db, user, series.business_id, minimum_role="manager")
    return _character(service.add_character(series, payload.key, payload.name, payload.kind, payload.description))


# ---------------------------------------------------------------------- plan


class PlanItemEdit(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    era: str | None = Field(default=None, max_length=120)
    summary: str | None = Field(default=None, max_length=4000)
    key_events: list[str] | None = None
    source_book: str | None = Field(default=None, max_length=300)


class PlanItemCreate(PlanItemEdit):
    after_position: int = Field(default=0, ge=0)


class PlanItemMove(BaseModel):
    position: int = Field(ge=1)


def _plan_item(i: FilmPlanItem) -> dict:
    return {
        "id": str(i.id),
        "position": i.position,
        "title": i.title,
        "era": i.era,
        "summary": i.summary,
        "key_events": list(i.key_events or []),
        "source_book": i.source_book,
        "episode_id": str(i.episode_id) if i.episode_id else None,
    }


def _plan(service: FilmService, s: FilmSeries) -> dict:
    return {
        "series_id": str(s.id),
        "plan_status": s.plan_status,
        "plan_error": s.plan_error,
        "items": [_plan_item(i) for i in service.plan_items(s.id)],
    }


def _series_for(db, user, series_id: uuid.UUID, role: str) -> tuple[FilmService, FilmSeries]:
    service = FilmService(db)
    series = service.get_series(series_id)
    require_business_access(db, user, series.business_id, minimum_role=role)
    return service, series


def _item_for(db, user, item_id: uuid.UUID) -> tuple[FilmService, FilmPlanItem]:
    service = FilmService(db)
    item = service.get_plan_item(item_id)
    series = service.get_series(item.series_id)
    require_business_access(db, user, series.business_id, minimum_role="manager")
    return service, item


@router.post("/films/series/{series_id}/plan")
def write_plan(series_id: uuid.UUID, user: CurrentUser, db: DB):
    service, series = _series_for(db, user, series_id, "manager")
    if service.plan_in_use(series.id):
        raise ValidationError("Daftar episode sudah dipakai; sunting per item saja.")
    # A series stuck in "drafting" (worker died) may be regenerated: no timestamp is kept, so always allow it.
    series.plan_status = "drafting"
    series.plan_error = ""
    db.commit()
    from app.workers.tasks import write_film_plan

    try:
        write_film_plan.delay(str(series.id))
    except Exception:
        log.exception("Could not queue the film plan; writing inline")
        write_film_plan.run(str(series.id))
    db.expire_all()
    return _series(service, service.get_series(series.id))


@router.get("/films/series/{series_id}/plan")
def get_plan(series_id: uuid.UUID, user: CurrentUser, db: DB):
    service, series = _series_for(db, user, series_id, "viewer")
    return _plan(service, series)


@router.post("/films/series/{series_id}/plan/approve")
def approve_plan(series_id: uuid.UUID, user: CurrentUser, db: DB):
    service, series = _series_for(db, user, series_id, "manager")
    return _series(service, service.approve_plan(series, user), with_episodes=True)


@router.post("/films/series/{series_id}/plan-items", status_code=201)
def add_plan_item(series_id: uuid.UUID, payload: PlanItemCreate, user: CurrentUser, db: DB):
    service, series = _series_for(db, user, series_id, "manager")
    fields = payload.model_dump(exclude={"after_position"})
    return _plan_item(service.add_plan_item(series, payload.after_position, fields))


@router.patch("/films/plan-items/{item_id}")
def edit_plan_item(item_id: uuid.UUID, payload: PlanItemEdit, user: CurrentUser, db: DB):
    service, item = _item_for(db, user, item_id)
    return _plan_item(service.edit_plan_item(item, payload.model_dump(exclude_unset=True)))


@router.delete("/films/plan-items/{item_id}", status_code=204)
def delete_plan_item(item_id: uuid.UUID, user: CurrentUser, db: DB):
    service, item = _item_for(db, user, item_id)
    service.delete_plan_item(item)


@router.post("/films/plan-items/{item_id}/move")
def move_plan_item(item_id: uuid.UUID, payload: PlanItemMove, user: CurrentUser, db: DB):
    service, item = _item_for(db, user, item_id)
    return _plan_item(service.move_plan_item(item, payload.position))
