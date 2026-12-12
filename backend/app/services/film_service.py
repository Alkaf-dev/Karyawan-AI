from __future__ import annotations

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.models.business import Business
from app.models.film import FilmCharacter, FilmEpisode, FilmSeries, FilmShot

DEFAULT_STYLE = "3D animated feature film, soft warm lighting, rich textures"
DEFAULT_FRAME_CHARACTERS = [
    {"key": "UMAR", "name": "Umar", "kind": "frame",
     "description": "boy, about 10, slim, light brown skin, short black curly hair, light blue koko shirt, "
                    "dark trousers, white kopiah"},
    {"key": "KAKEK", "name": "Kakek", "kind": "frame",
     "description": "elderly grandfather, slightly stooped, short white beard outline, white koko shirt, "
                    "brown batik sarong, black peci, holds wooden prayer beads"},
]
FACELESS = "faceless: blank smooth face with no eyes, nose or mouth"

CHARACTER_KINDS = {"frame", "companion", "ordinary"}
_KEY_RE = re.compile(r"^[A-Z][A-Z0-9_]{0,39}$")


class FilmService:
    def __init__(self, db: Session):
        self.db = db

    def create_series(self, business: Business, title: str) -> FilmSeries:
        series = FilmSeries(
            business_id=business.id,
            title=title.strip(),
            style=DEFAULT_STYLE,
            rules_note="",
            extra_forbidden=[],
            plan_status="none",
            plan_error="",
        )
        self.db.add(series)
        self.db.flush()
        for item in DEFAULT_FRAME_CHARACTERS:
            self.db.add(FilmCharacter(series_id=series.id, **item))
        self.db.commit()
        self.db.refresh(series)
        return series

    def get_series(self, series_id: uuid.UUID) -> FilmSeries:
        series = self.db.get(FilmSeries, series_id)
        if not series:
            raise NotFoundError("Film series not found.")
        return series

    def list_series(self, business_id: uuid.UUID) -> list[FilmSeries]:
        return list(
            self.db.scalars(
                select(FilmSeries).where(FilmSeries.business_id == business_id).order_by(FilmSeries.created_at)
            )
        )

    def characters(self, series_id: uuid.UUID) -> list[FilmCharacter]:
        return list(
            self.db.scalars(
                select(FilmCharacter).where(FilmCharacter.series_id == series_id).order_by(FilmCharacter.created_at)
            )
        )

    def add_character(self, series: FilmSeries, key: str, name: str, kind: str, description: str) -> FilmCharacter:
        key = key.strip().upper()
        if not _KEY_RE.match(key):
            raise ValidationError("Character key must be UPPER_SNAKE (letters, digits, underscore), max 40.")
        if kind not in CHARACTER_KINDS:
            raise ValidationError("Character kind must be frame, companion or ordinary.")
        exists = self.db.scalar(
            select(FilmCharacter.id).where(FilmCharacter.series_id == series.id, FilmCharacter.key == key)
        )
        if exists:
            raise ValidationError(f"Character key {key} already exists in this series.")
        character = FilmCharacter(
            series_id=series.id, key=key, name=name.strip(), kind=kind, description=description.strip()
        )
        self.db.add(character)
        self.db.commit()
        self.db.refresh(character)
        return character

    def episode_summaries(self, series_id: uuid.UUID) -> list[dict]:
        episodes = self.db.scalars(
            select(FilmEpisode).where(FilmEpisode.series_id == series_id).order_by(FilmEpisode.number)
        ).all()
        out = []
        for ep in episodes:
            total = self.db.scalar(select(func.count()).select_from(FilmShot).where(FilmShot.episode_id == ep.id)) or 0
            done = (
                self.db.scalar(
                    select(func.count())
                    .select_from(FilmShot)
                    .where(FilmShot.episode_id == ep.id, FilmShot.clip_asset_id.is_not(None))
                )
                or 0
            )
            out.append(
                {
                    "id": str(ep.id),
                    "number": ep.number,
                    "title": ep.title,
                    "status": ep.status,
                    "shots_total": total,
                    "clips_done": done,
                }
            )
        return out
