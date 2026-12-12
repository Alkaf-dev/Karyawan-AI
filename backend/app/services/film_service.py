from __future__ import annotations

import logging
import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationError
from app.models.business import Business
from app.models.film import FilmCharacter, FilmEpisode, FilmPlanItem, FilmSeries, FilmShot

log = logging.getLogger(__name__)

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
        from app.services.film_rules import forbidden_terms_in

        hits = forbidden_terms_in(f"{key} {name} {description}", series.extra_forbidden or [])
        if hits:
            raise ValidationError(f"Tokoh memuat '{hits[0]}' yang tidak boleh tampil di layar.")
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

    # ------------------------------------------------------------------ plan

    PLAN_FIELDS = ("title", "era", "summary", "key_events", "source_book")

    def get_plan_item(self, item_id: uuid.UUID) -> FilmPlanItem:
        item = self.db.get(FilmPlanItem, item_id)
        if not item:
            raise NotFoundError("Plan item not found.")
        return item

    def plan_items(self, series_id: uuid.UUID) -> list[FilmPlanItem]:
        return list(
            self.db.scalars(
                select(FilmPlanItem).where(FilmPlanItem.series_id == series_id).order_by(FilmPlanItem.position)
            )
        )

    def plan_in_use(self, series_id: uuid.UUID) -> bool:
        return any(i.episode_id for i in self.plan_items(series_id))

    def _renumber(self, ordered: list[FilmPlanItem]) -> None:
        # Two passes so the unique (series, position) constraint never collides mid-way.
        for index, item in enumerate(ordered):
            item.position = 100000 + index
        self.db.flush()
        for index, item in enumerate(ordered, start=1):
            item.position = index
        self.db.flush()

    def _touch_plan(self, series_id: uuid.UUID) -> None:
        series = self.get_series(series_id)
        if series.plan_status == "approved":
            series.plan_status = "needs_approval"

    @staticmethod
    def _clean_fields(fields: dict) -> dict:
        clean: dict = {}
        for name in FilmService.PLAN_FIELDS:
            if name not in fields or fields[name] is None:
                continue
            value = fields[name]
            if name == "key_events":
                value = [str(e).strip() for e in value if str(e).strip()]
            else:
                value = str(value).strip()
                if name == "title" and not value:
                    raise ValidationError("Judul tidak boleh kosong.")
                value = value[:300] if name in {"title", "source_book"} else value[:120] if name == "era" else value
            clean[name] = value
        return clean

    def edit_plan_item(self, item: FilmPlanItem, changes: dict) -> FilmPlanItem:
        for name, value in self._clean_fields(changes).items():
            setattr(item, name, value)
        self._touch_plan(item.series_id)
        self.db.commit()
        self.db.refresh(item)
        return item

    def add_plan_item(self, series: FilmSeries, after_position: int, fields: dict) -> FilmPlanItem:
        items = self.plan_items(series.id)
        after_position = max(0, min(after_position, len(items)))
        locked = max((i.position for i in items if i.episode_id), default=0)
        if after_position < locked:
            raise ValidationError("Tidak bisa menyisipkan sebelum episode yang sudah dibuat.")
        clean = self._clean_fields(fields)
        if not clean.get("title"):
            raise ValidationError("Judul tidak boleh kosong.")
        item = FilmPlanItem(series_id=series.id, position=-1, **clean)
        self.db.add(item)
        self.db.flush()
        items.insert(after_position, item)
        self._renumber(items)
        self._touch_plan(series.id)
        self.db.commit()
        self.db.refresh(item)
        return item

    def delete_plan_item(self, item: FilmPlanItem) -> None:
        if item.episode_id:
            raise ValidationError("Episode ini sudah dibuat; tidak bisa dihapus.")
        series_id = item.series_id
        self.db.delete(item)
        self.db.flush()
        self._renumber(self.plan_items(series_id))
        self._touch_plan(series_id)
        self.db.commit()

    def move_plan_item(self, item: FilmPlanItem, new_position: int) -> FilmPlanItem:
        if item.episode_id:
            raise ValidationError("Episode ini sudah dibuat; tidak bisa dipindah.")
        items = self.plan_items(item.series_id)
        new_position = max(1, min(new_position, len(items)))
        locked = max((i.position for i in items if i.episode_id), default=0)
        if new_position <= locked:
            raise ValidationError("Tidak bisa dipindah ke depan episode yang sudah dibuat.")
        items.remove(item)
        items.insert(new_position - 1, item)
        self._renumber(items)
        self._touch_plan(item.series_id)
        self.db.commit()
        self.db.refresh(item)
        return item

    def create_next_episode(self, series: FilmSeries, target_seconds: int = 300) -> FilmEpisode | None:
        """Creates the next planned episode and queues its script writer; None when the plan is finished."""
        from app.models.content import ContentProject

        if series.plan_status != "approved":
            raise ValidationError("Daftar episode belum disetujui.")
        busy = self.db.scalar(
            select(FilmEpisode.id).where(FilmEpisode.series_id == series.id, FilmEpisode.status == "drafting")
        )
        if busy:
            raise ValidationError("Naskah episode sebelumnya masih ditulis.")
        item = self.db.scalar(
            select(FilmPlanItem)
            .where(FilmPlanItem.series_id == series.id, FilmPlanItem.episode_id.is_(None))
            .order_by(FilmPlanItem.position)
            .limit(1)
        )
        if not item:
            return None
        project = ContentProject(
            business_id=series.business_id, title=item.title, content_type="film_episode", status="drafting"
        )
        self.db.add(project)
        self.db.flush()
        episode = FilmEpisode(
            series_id=series.id,
            business_id=series.business_id,
            project_id=project.id,
            plan_item_id=item.id,
            number=item.position,
            title=item.title,
            target_seconds=target_seconds,
            status="drafting",
            error="",
        )
        self.db.add(episode)
        self.db.flush()
        item.episode_id = episode.id
        self.db.commit()
        self.db.refresh(episode)
        self.queue_script(episode.id)
        self.db.refresh(episode)
        return episode

    def queue_script(self, episode_id: uuid.UUID) -> None:
        """Write the script on the worker; inline when there is no queue. Failures land on the episode."""
        from app.core.config import settings

        if settings.celery_task_always_eager:
            self._write_inline(episode_id)
            return
        from app.workers.tasks import write_film_script

        try:
            write_film_script.delay(str(episode_id))
        except Exception:
            log.exception("Could not queue the film script; writing inline")
            self._write_inline(episode_id)

    def _write_inline(self, episode_id: uuid.UUID) -> None:
        from app.services.film_script import FilmScriptWriter

        try:
            FilmScriptWriter(self.db).write(episode_id)
        except Exception:  # noqa: BLE001 - already recorded on the episode as draft_failed
            log.exception("Film script failed")
        self.db.expire_all()

    def approve_plan(self, series: FilmSeries, user) -> FilmSeries:
        if series.plan_status != "needs_approval":
            raise ValidationError("Daftar episode belum siap disetujui.")
        series.plan_status = "approved"
        self.db.commit()
        has_episode = self.db.scalar(select(FilmEpisode.id).where(FilmEpisode.series_id == series.id).limit(1))
        if not has_episode:
            try:
                self.create_next_episode(series)
            except Exception as exc:  # noqa: BLE001 - the plan stays approved; tell the owner what failed
                self.db.rollback()
                log.exception("Could not start the first episode")
                raise ValidationError(
                    "Daftar disetujui, tetapi episode pertama belum bisa dibuat: "
                    + str(getattr(exc, "message", exc))[:300]
                ) from exc
        self.db.refresh(series)
        return series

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
