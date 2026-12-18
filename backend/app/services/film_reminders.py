from __future__ import annotations

import logging
import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.base import utcnow
from app.models.business import Business
from app.models.film import FilmEpisode, FilmShot
from app.models.user import Notification
from app.services.film_service import FilmService, wib_today
from app.services.telegram import TelegramService

log = logging.getLogger(__name__)


def notify_owner(db: Session, business_id: uuid.UUID, text: str, title: str = "Film Sirah") -> None:
    """Always leaves an in-app notification, then tries every linked Telegram chat. Never raises."""
    try:
        owner_id = db.scalar(select(Business.owner_id).where(Business.id == business_id))
        db.add(
            Notification(
                business_id=business_id, user_id=owner_id, title=title, message=text[:2000], created_at=utcnow()
            )
        )
        db.commit()
    except Exception:
        log.exception("Film notification could not be saved")
        db.rollback()
    try:
        telegram = TelegramService(db)
        if telegram.enabled():
            for chat_id in telegram.chat_ids_for_business(business_id):
                telegram.send(chat_id, text)
    except Exception:
        log.exception("Film Telegram notification failed")


def _numbers(shots) -> str:
    return ", ".join(str(s.number) for s in sorted(shots, key=lambda s: s.number))


def _link(episode_id: uuid.UUID) -> str:
    return f"{settings.app_frontend_url.rstrip('/')}/films?episode={episode_id}"


def _waiting_businesses(db: Session, business_id: uuid.UUID | None) -> list[uuid.UUID]:
    query = (
        select(FilmEpisode.business_id)
        .join(FilmShot, FilmShot.episode_id == FilmEpisode.id)
        .where(
            FilmEpisode.status.in_(("approved", "clips_complete")),
            FilmShot.approval == "approved",
            FilmShot.clip_asset_id.is_(None),
        )
        .distinct()
    )
    if business_id is not None:
        query = query.where(FilmEpisode.business_id == business_id)
    return list(db.scalars(query))


def _pending_by_episode(db: Session, bid: uuid.UUID, now: datetime | None) -> list[tuple[FilmEpisode, list[FilmShot]]]:
    pending = [s for s in FilmService(db).today_quota(bid, wib_today(now)) if s.clip_asset_id is None]
    grouped: dict[uuid.UUID, list[FilmShot]] = {}
    for shot in pending:
        grouped.setdefault(shot.episode_id, []).append(shot)
    out = []
    for episode_id, shots in grouped.items():
        episode = db.get(FilmEpisode, episode_id)
        if episode is not None:
            out.append((episode, shots))
    return out


def _progress(db: Session, episode_id: uuid.UUID) -> tuple[int, int]:
    total = db.scalar(select(func.count()).select_from(FilmShot).where(FilmShot.episode_id == episode_id)) or 0
    done = (
        db.scalar(
            select(func.count())
            .select_from(FilmShot)
            .where(FilmShot.episode_id == episode_id, FilmShot.clip_asset_id.is_not(None))
        )
        or 0
    )
    return done, total


def _run(db: Session, business_id: uuid.UUID | None, build) -> int:
    sent = 0
    for bid in _waiting_businesses(db, business_id):
        try:
            for text in build(bid):
                notify_owner(db, bid, text)
                sent += 1
        except Exception:
            log.exception("Film reminder failed for business %s", bid)
            db.rollback()
    return sent


def morning_reminder(db: Session, now: datetime | None = None, business_id: uuid.UUID | None = None) -> int:
    def build(bid):
        for episode, shots in _pending_by_episode(db, bid, now):
            done, total = _progress(db, episode.id)
            yield (
                f"🎬 Film Sirah · {episode.title}\n"
                f"Jatah hari ini: adegan {_numbers(shots)} ({len(shots)} klip) · progres {done}/{total}\n"
                f"{_link(episode.id)}"
            )

    return _run(db, business_id, build)


def afternoon_reminder(db: Session, now: datetime | None = None, business_id: uuid.UUID | None = None) -> int:
    def build(bid):
        for episode, shots in _pending_by_episode(db, bid, now):
            yield (
                f"⏰ Masih ada {len(shots)} klip jatah hari ini yang belum diunggah: adegan {_numbers(shots)}.\n"
                f"{_link(episode.id)}"
            )

    return _run(db, business_id, build)
