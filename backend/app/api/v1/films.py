"""Sirah film: series and characters (the owner makes the clips in Google Flow)."""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.core.deps import CurrentUser, DB, require_business_access
from app.models.film import FilmCharacter, FilmEpisode, FilmPlanItem, FilmSeries, FilmShot
from app.services.film_rules import build_flow_prompt
from app.services.film_service import MAX_CLIP_BYTES, FilmService, draft_is_stale, iso
from app.models.base import utcnow

log = logging.getLogger(__name__)
router = APIRouter(tags=["films"])


class SeriesCreate(BaseModel):
    business_id: uuid.UUID
    title: str = Field(min_length=1, max_length=300)


class SeriesEdit(BaseModel):
    model_config = {"extra": "forbid"}

    extra_forbidden: list[str] | None = Field(default=None, max_length=200)
    rules_note: str | None = Field(default=None, max_length=4000)
    style: str | None = Field(default=None, max_length=400)
    auto_approve: bool | None = None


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
        "auto_approve": s.auto_approve,
        "draft_started_at": iso(s.draft_started_at),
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


@router.patch("/films/series/{series_id}")
def edit_series(series_id: uuid.UUID, payload: SeriesEdit, user: CurrentUser, db: DB):
    service, series = _series_for(db, user, series_id, "manager")
    changes = payload.model_dump(exclude_unset=True)
    empty = [k for k, v in changes.items() if v is None]
    if empty:
        raise ValidationError("Kolom tidak boleh kosong (null): " + ", ".join(empty))
    return _series(service, service.update_series(series, changes))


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
        "draft_started_at": iso(s.draft_started_at),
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
    if series.plan_status == "drafting" and not draft_is_stale(series.draft_started_at):
        raise ConflictError("Daftar episode masih ditulis. Tunggu sekitar 15 menit sebelum menulis ulang.")
    series.plan_status = "drafting"
    series.plan_error = ""
    series.draft_started_at = utcnow()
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


# ------------------------------------------------------------------ episodes


def _episode_head(e: FilmEpisode) -> dict:
    return {
        "id": str(e.id),
        "series_id": str(e.series_id),
        "number": e.number,
        "title": e.title,
        "lesson": e.lesson,
        "target_seconds": e.target_seconds,
        "status": e.status,
        "error": e.error,
        "draft_started_at": iso(e.draft_started_at),
        "plan_item_id": str(e.plan_item_id) if e.plan_item_id else None,
        "video_status": e.video_status,
        "video_error": e.video_error,
        "youtube_video_id": e.youtube_video_id or None,
        "youtube_privacy": e.youtube_privacy,
        "published_at": iso(e.published_at),
    }


def _shot(
    s: FilmShot, series: FilmSeries, characters: dict[str, FilmCharacter], before: list[FilmShot] | None = None
) -> dict:
    return {
        "id": str(s.id),
        "number": s.number,
        "start_seconds": s.start_seconds,
        "part_title": s.part_title,
        "location": s.location,
        "characters": list(s.characters or []),
        "start_frame": s.start_frame,
        "camera": s.camera,
        "actions": list(s.actions or []),
        "dialogue": s.dialogue,
        "narration": s.narration,
        "ambience": s.ambience,
        "source_ref": s.source_ref,
        "approval": s.approval,
        "owner_note": s.owner_note,
        "frame_asset_id": str(s.frame_asset_id) if s.frame_asset_id else None,
        "clip_asset_id": str(s.clip_asset_id) if s.clip_asset_id else None,
        "flow_prompt": build_flow_prompt(series, characters, s, before or []) if s.approval == "approved" else None,
    }


def _episode_for(db, user, episode_id: uuid.UUID, role: str) -> tuple[FilmService, FilmEpisode]:
    episode = db.get(FilmEpisode, episode_id)
    if not episode:
        raise NotFoundError("Film episode not found.")
    require_business_access(db, user, episode.business_id, minimum_role=role)
    return FilmService(db), episode


@router.post("/films/series/{series_id}/next-episode", status_code=201)
def next_episode(series_id: uuid.UUID, user: CurrentUser, db: DB):
    service, series = _series_for(db, user, series_id, "manager")
    episode = service.create_next_episode(series)
    if episode is None:
        raise ValidationError("Semua episode di daftar sudah dibuat.")
    return _episode_head(episode)


@router.post("/films/episodes/{episode_id}/publish")
def publish_episode(episode_id: uuid.UUID, user: CurrentUser, db: DB):
    service, episode = _episode_for(db, user, episode_id, "manager")
    return _episode_head(service.retry_publish(episode))


@router.post("/films/episodes/{episode_id}/regenerate")
def regenerate_episode(episode_id: uuid.UUID, user: CurrentUser, db: DB):
    service, episode = _episode_for(db, user, episode_id, "manager")
    if episode.status not in {"drafting", "draft_failed", "needs_approval"}:
        raise ValidationError("Naskah episode ini tidak bisa ditulis ulang pada status sekarang.")
    if episode.status == "drafting" and not draft_is_stale(episode.draft_started_at):
        raise ConflictError("Naskah episode masih ditulis. Tunggu sekitar 15 menit sebelum menulis ulang.")
    episode.status = "drafting"
    episode.error = ""
    episode.draft_started_at = utcnow()
    db.commit()
    service.queue_script(episode.id)
    db.refresh(episode)
    return _episode_head(episode)


class RejectBody(BaseModel):
    notes: dict[int, str]


class ShotEdit(BaseModel):
    model_config = {"extra": "forbid"}

    camera: str | None = Field(default=None, max_length=500)
    start_frame: str | None = Field(default=None, max_length=4000)
    location: str | None = Field(default=None, max_length=500)
    actions: list[dict] | None = None
    dialogue: dict | None = None
    narration: str | None = Field(default=None, max_length=4000)
    ambience: str | None = Field(default=None, max_length=500)


def _shot_for(db, user, shot_id: uuid.UUID) -> tuple[FilmService, FilmShot]:
    shot = db.get(FilmShot, shot_id)
    if not shot:
        raise NotFoundError("Film shot not found.")
    episode = db.get(FilmEpisode, shot.episode_id)
    require_business_access(db, user, episode.business_id, minimum_role="manager")
    return FilmService(db), shot


def _shot_response(service: FilmService, shot: FilmShot) -> dict:
    episode = service.db.get(FilmEpisode, shot.episode_id)
    series = service.get_series(episode.series_id)
    before = service.db.scalars(
        select(FilmShot)
        .where(FilmShot.episode_id == shot.episode_id, FilmShot.number < shot.number)
        .order_by(FilmShot.number)
    ).all()
    return _shot(shot, series, {c.key: c for c in service.characters(series.id)}, list(before))


@router.post("/films/episodes/{episode_id}/approve")
def approve_episode(episode_id: uuid.UUID, user: CurrentUser, db: DB):
    service, episode = _episode_for(db, user, episode_id, "manager")
    return _episode_head(service.approve_episode(episode, user))


@router.post("/films/episodes/{episode_id}/reject")
def reject_episode(episode_id: uuid.UUID, payload: RejectBody, user: CurrentUser, db: DB):
    service, episode = _episode_for(db, user, episode_id, "manager")
    return _episode_head(service.reject_episode(episode, user, payload.notes))


@router.patch("/films/shots/{shot_id}")
def edit_shot(shot_id: uuid.UUID, payload: ShotEdit, user: CurrentUser, db: DB):
    service, shot = _shot_for(db, user, shot_id)
    return _shot_response(service, service.edit_shot(shot, payload.model_dump(exclude_unset=True)))


@router.post("/films/shots/{shot_id}/approve")
def approve_shot(shot_id: uuid.UUID, user: CurrentUser, db: DB):
    service, shot = _shot_for(db, user, shot_id)
    return _shot_response(service, service.approve_shot(shot, user))


@router.post("/films/shots/{shot_id}/redraw")
def redraw_shot(shot_id: uuid.UUID, user: CurrentUser, db: DB):
    from app.services.film_pictures import FilmPictures

    service, shot = _shot_for(db, user, shot_id)
    if shot.approval != "approved":
        raise ValidationError("Gambar hanya bisa digambar ulang untuk adegan yang sudah disetujui.")
    FilmPictures(db).redraw_shot(shot)
    db.refresh(shot)
    return _shot_response(service, shot)


@router.post("/films/episodes/{episode_id}/pictures")
def queue_pictures(episode_id: uuid.UUID, user: CurrentUser, db: DB):
    from app.services.film_pictures import FilmPictures

    service, episode = _episode_for(db, user, episode_id, "manager")
    if episode.status not in ("approved", "clips_complete"):
        raise ValidationError("Setujui naskah episode ini dulu sebelum menggambar.")
    return {"queued": FilmPictures(db).queue_episode(episode)}


@router.post("/films/characters/{character_id}/redraw")
def redraw_character(character_id: uuid.UUID, user: CurrentUser, db: DB):
    from app.services.film_pictures import FilmPictures

    character = db.get(FilmCharacter, character_id)
    if not character:
        raise NotFoundError("Film character not found.")
    series = db.get(FilmSeries, character.series_id)
    require_business_access(db, user, series.business_id, minimum_role="manager")
    FilmPictures(db).redraw_character(character)
    db.refresh(character)
    return _character(character)


@router.get("/films/episodes/{episode_id}")
def get_episode(episode_id: uuid.UUID, user: CurrentUser, db: DB):
    service, episode = _episode_for(db, user, episode_id, "viewer")
    series = service.get_series(episode.series_id)
    characters = {c.key: c for c in service.characters(series.id)}
    shots = db.scalars(select(FilmShot).where(FilmShot.episode_id == episode.id).order_by(FilmShot.number)).all()
    return {
        **_episode_head(episode),
        "refs": episode.refs,
        "shots": [_shot(s, series, characters, list(shots[:i])) for i, s in enumerate(shots)],
    }


@router.get("/films/episodes/{episode_id}/pack")
def get_pack(episode_id: uuid.UUID, user: CurrentUser, db: DB):
    service, episode = _episode_for(db, user, episode_id, "viewer")
    return service.flow_pack(episode)


@router.post("/films/shots/{shot_id}/clip")
async def upload_clip(shot_id: uuid.UUID, request: Request, user: CurrentUser, db: DB):
    service, shot = _shot_for(db, user, shot_id)
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_CLIP_BYTES:
        raise ValidationError("Berkas terlalu besar (maksimal 80 MB).")
    data = await request.body()
    if not data:
        raise ValidationError("Kirim berkas klip MP4 sebagai isi permintaan.")
    shot = service.upload_clip(shot, data)
    return {**_shot_response(service, shot), "clip_url": service._asset_url(shot.clip_asset_id)}


@router.post("/films/characters/{character_id}/sheet")
async def upload_sheet(character_id: uuid.UUID, request: Request, user: CurrentUser, db: DB):
    from app.services.film_service import MAX_SHEET_BYTES

    character = db.get(FilmCharacter, character_id)
    if not character:
        raise NotFoundError("Film character not found.")
    series = db.get(FilmSeries, character.series_id)
    require_business_access(db, user, series.business_id, minimum_role="manager")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_SHEET_BYTES:
        raise ValidationError("Gambar terlalu besar (maksimal 15 MB).")
    data = await request.body()
    if not data:
        raise ValidationError("Kirim berkas gambar sebagai isi permintaan.")
    service = FilmService(db)
    character = service.upload_sheet(character, data)
    return {**_character(character), "sheet_url": service._asset_url(character.sheet_asset_id)}


@router.get("/films/today")
def films_today(business_id: uuid.UUID, user: CurrentUser, db: DB):
    require_business_access(db, user, business_id, minimum_role="viewer")
    service = FilmService(db)
    shots = service.today_quota(business_id)
    episodes = {e.id: e for e in db.scalars(select(FilmEpisode).where(FilmEpisode.id.in_({s.episode_id for s in shots})))}
    return {
        "shots": [
            {
                "id": str(s.id),
                "number": s.number,
                "episode_id": str(s.episode_id),
                "episode_number": episodes[s.episode_id].number,
                "episode_title": episodes[s.episode_id].title,
                "clip_url": service._asset_url(s.clip_asset_id),
            }
            for s in shots
        ]
    }


@router.post("/films/telegram/link")
def telegram_link(user: CurrentUser, db: DB):
    from app.services.telegram import TelegramService

    return TelegramService(db).start_link(user)


@router.get("/films/telegram/status")
def telegram_status(user: CurrentUser, db: DB):
    from app.models.film import TelegramLink
    from app.services.telegram import TelegramService

    link = db.scalar(select(TelegramLink).where(TelegramLink.user_id == user.id))
    return {"enabled": TelegramService(db).enabled(), "linked": bool(link and link.chat_id)}
