"""Sirah film: series and characters (the owner makes the clips in Google Flow)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.deps import CurrentUser, DB, require_business_access
from app.models.film import FilmCharacter, FilmSeries
from app.services.film_service import FilmService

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
