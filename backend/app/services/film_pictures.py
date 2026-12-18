"""Faceless 3D character sheets and scene start pictures, drawn on the owner's laptop for free.

Pictures are queued as `film3d` jobs for the laptop render agent. Queuing never needs the agent to be
online: the jobs wait until the laptop asks for work (the watchdog leaves them alone).
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ValidationError
from app.models.base import utcnow
from app.models.content import ContentAsset
from app.models.film import FilmCharacter, FilmEpisode, FilmSeries, FilmShot
from app.models.local_render import LocalRenderJob
from app.services.film_rules import picture_prompt, sheet_prompt

STYLE = "film3d"
SHEET_PREFIX = "film-sheet:"
SHOT_PREFIX = "film-shot:"
SIZE = (1344, 768)
ACTIVE = ("waiting", "pending", "claimed")
REPLACED = "Diganti gambar baru"
OFF = "Gambar dari laptop dimatikan: buat klip di Flow langsung dari prompt."


def _require_on() -> None:
    if not settings.film_laptop_pictures:
        raise ValidationError(OFF)


class FilmPictures:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ queueing

    def _characters(self, series_id: uuid.UUID) -> dict[str, FilmCharacter]:
        return {c.key: c for c in self.db.scalars(select(FilmCharacter).where(FilmCharacter.series_id == series_id))}

    def _series_projects(self, series_id: uuid.UUID):
        return select(FilmEpisode.project_id).where(FilmEpisode.series_id == series_id)

    def _active_keys(self, series_id: uuid.UUID) -> set[str]:
        """Keys with a job in flight anywhere in the series (a sheet is shared by all its episodes)."""
        return set(
            self.db.scalars(
                select(LocalRenderJob.scene_key).where(
                    LocalRenderJob.project_id.in_(self._series_projects(series_id)),
                    LocalRenderJob.style == STYLE,
                    LocalRenderJob.status.in_(ACTIVE),
                )
            )
        )

    def _add(self, batch: uuid.UUID, episode: FilmEpisode, key: str, prompt: str) -> None:
        self.db.add(
            LocalRenderJob(
                batch_id=batch, business_id=episode.business_id, project_id=episode.project_id, kind="image",
                style=STYLE, scene_key=key, prompt=prompt[:4000], width=SIZE[0], height=SIZE[1],
                aspect_ratio="16:9", status="pending",
            )
        )

    def queue_episode(self, episode: FilmEpisode) -> int:
        """Queue a sheet per on-screen character and a start picture per approved shot that lack one."""
        _require_on()
        series = self.db.get(FilmSeries, episode.series_id)
        characters = self._characters(series.id)
        shots = [
            s
            for s in self.db.scalars(
                select(FilmShot).where(FilmShot.episode_id == episode.id).order_by(FilmShot.number)
            )
            if s.approval == "approved"
        ]
        on_screen: list[FilmCharacter] = []
        for shot in shots:
            for key in shot.characters or []:
                c = characters.get(key)
                if c and c not in on_screen:
                    on_screen.append(c)
        busy = self._active_keys(series.id)
        batch = uuid.uuid4()
        added = 0
        for c in on_screen:
            key = f"{SHEET_PREFIX}{c.id}"
            if c.sheet_asset_id is None and key not in busy:
                self._add(batch, episode, key, sheet_prompt(series, c))
                added += 1
        for shot in shots:
            key = f"{SHOT_PREFIX}{shot.id}"
            if shot.frame_asset_id is None and key not in busy:
                self._add(batch, episode, key, picture_prompt(series, characters, shot))
                added += 1
        self.db.commit()
        return added

    def _redraw(self, episode: FilmEpisode, key: str, prompt: str) -> None:
        for job in self.db.scalars(
            select(LocalRenderJob).where(
                LocalRenderJob.project_id.in_(self._series_projects(episode.series_id)),
                LocalRenderJob.style == STYLE,
                LocalRenderJob.scene_key == key,
                LocalRenderJob.status.in_(ACTIVE),
            )
        ):
            job.status = "failed"
            job.error = REPLACED
            job.finished_at = utcnow()
        self._add(uuid.uuid4(), episode, key, prompt)

    def redraw_shot(self, shot: FilmShot) -> None:
        _require_on()
        episode = self.db.get(FilmEpisode, shot.episode_id)
        series = self.db.get(FilmSeries, episode.series_id)
        shot.frame_asset_id = None
        self._redraw(episode, f"{SHOT_PREFIX}{shot.id}", picture_prompt(series, self._characters(series.id), shot))
        self.db.commit()

    def redraw_character(self, character: FilmCharacter) -> None:
        _require_on()
        series = self.db.get(FilmSeries, character.series_id)
        # a sheet belongs to the series: draw it under the latest episode's project
        episode = self.db.scalar(
            select(FilmEpisode).where(FilmEpisode.series_id == series.id).order_by(FilmEpisode.number.desc()).limit(1)
        )
        if not episode:
            raise ValidationError("Belum ada episode untuk menggambar lembar tokoh.")
        character.sheet_asset_id = None
        self._redraw(episode, f"{SHEET_PREFIX}{character.id}", sheet_prompt(series, character))
        self.db.commit()

    # ------------------------------------------------------------------ result

    def attach(self, job: LocalRenderJob, asset: ContentAsset) -> None:
        """Point the shot or character at the finished picture (the caller commits)."""
        key = job.scene_key
        try:
            if key.startswith(SHOT_PREFIX):
                row = self.db.get(FilmShot, uuid.UUID(key[len(SHOT_PREFIX):]))
                if row:
                    row.frame_asset_id = asset.id
            elif key.startswith(SHEET_PREFIX):
                row = self.db.get(FilmCharacter, uuid.UUID(key[len(SHEET_PREFIX):]))
                if row:
                    row.sheet_asset_id = asset.id
        except ValueError:
            return
