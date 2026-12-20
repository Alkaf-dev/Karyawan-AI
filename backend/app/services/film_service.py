from __future__ import annotations

import logging
import re
import shutil
import subprocess
import tempfile
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import ConflictError, NotFoundError, ValidationError
from app.models.business import Business
from app.models.base import utcnow
from app.models.film import FilmCharacter, FilmEpisode, FilmPlanItem, FilmQuota, FilmSeries, FilmShot
from app.services.media import probe_duration_seconds

log = logging.getLogger(__name__)

APPROVED_STATES = ("approved", "clips_complete")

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


MAX_CLIP_BYTES = 80 * 1024 * 1024
MAX_SHEET_BYTES = 15 * 1024 * 1024
SHEET_TYPES = {b"\x89PNG": ("image/png", "png"), b"\xff\xd8\xff": ("image/jpeg", "jpg"), b"RIFF": ("image/webp", "webp")}
MIN_CLIP_SECONDS = 6.0
MAX_CLIP_SECONDS = 10.0


def wib_today(now: datetime | None = None) -> date:
    """The calendar date in WIB (UTC+7)."""
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return (now.astimezone(timezone.utc) + timedelta(hours=7)).date()


DRAFT_STALE_AFTER = timedelta(minutes=15)


def draft_is_stale(started_at: datetime | None, now: datetime | None = None) -> bool:
    """A drafting job with no start time, or started over 15 minutes ago, is presumed dead."""
    if started_at is None:
        return True
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    return (now or datetime.now(timezone.utc)) - started_at > DRAFT_STALE_AFTER


def iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _flow_mode(pictures: bool, frame_cast: set[str]) -> str:
    """How to make the clip in Flow: from the laptop picture, or from the prompt (plus the Umar/Kakek sheets)."""
    if pictures:
        return "Frames to Video"
    return "Ingredients to Video" if frame_cast else "Text to Video"


def _clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def last_frame_png(clip: Path) -> bytes | None:
    """The clip's final picture, so the next shot can start from it in any Flow account; None when it can't be read."""
    if not shutil.which("ffmpeg"):
        return None
    out = clip.with_name("last-frame.png")
    try:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-sseof", "-0.5", "-i", str(clip), "-update", "1", str(out)],
            capture_output=True,
            timeout=60,
            check=True,
        )
        return out.read_bytes() if out.exists() and out.stat().st_size else None
    except (subprocess.SubprocessError, OSError):
        return None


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

    def update_series(self, series: FilmSeries, changes: dict) -> FilmSeries:
        if "extra_forbidden" in changes:
            terms = changes["extra_forbidden"]
            if not isinstance(terms, list) or not all(isinstance(t, str) for t in terms):
                raise ValidationError("Daftar nama terlarang harus berupa daftar teks.")
            series.extra_forbidden = list(dict.fromkeys(t.strip() for t in terms if t.strip()))
        if "rules_note" in changes:
            series.rules_note = str(changes["rules_note"]).strip()
        if "auto_approve" in changes:
            series.auto_approve = bool(changes["auto_approve"])
        if "style" in changes:
            style = str(changes["style"]).strip()
            if not style:
                raise ValidationError("Gaya visual tidak boleh kosong.")
            series.style = style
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
            draft_started_at=utcnow(),
        )
        self.db.add(episode)
        try:
            self.db.flush()
        except IntegrityError as exc:  # another request already made this plan item's episode
            self.db.rollback()
            raise ValidationError("Episode untuk item ini sudah dibuat.") from exc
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
        from app.services.film_review import review_after_writing
        from app.services.film_script import FilmScriptWriter

        try:
            FilmScriptWriter(self.db).write(episode_id)
        except Exception:  # noqa: BLE001 - already recorded on the episode as draft_failed
            log.exception("Film script failed")
        else:
            review_after_writing(self.db, episode_id)
        self.db.expire_all()

    def approve_plan(self, series: FilmSeries, user) -> FilmSeries:
        if series.plan_status != "needs_approval":
            raise ValidationError("Daftar episode belum siap disetujui.")
        series.plan_status = "approved"
        self.db.commit()
        last = self.db.scalar(
            select(FilmEpisode).where(FilmEpisode.series_id == series.id).order_by(FilmEpisode.number.desc()).limit(1)
        )
        if last is not None:
            if last.status in APPROVED_STATES:  # the plan was edited after approving: carry on with the next one
                self._write_next_after(last)
        else:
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

    # ------------------------------------------------------------ approval

    FREE_EDITS = ("camera", "start_frame")
    CONTENT_EDITS = ("location", "actions", "dialogue", "narration", "ambience")
    BUSY_STATES = ("drafting", "needs_approval", "draft_failed")

    def _shots(self, episode_id: uuid.UUID) -> list[FilmShot]:
        return list(
            self.db.scalars(select(FilmShot).where(FilmShot.episode_id == episode_id).order_by(FilmShot.number))
        )

    def _queue_pictures(self, episode: FilmEpisode) -> None:
        from app.services.film_pictures import FilmPictures

        if not settings.film_laptop_pictures:
            return
        FilmPictures(self.db).queue_episode(episode)

    def _redraw_shot(self, shot: FilmShot) -> None:
        from app.services.film_pictures import FilmPictures

        if not settings.film_laptop_pictures:
            return
        FilmPictures(self.db).redraw_shot(shot)

    def approve_episode(self, episode: FilmEpisode, user, *, write_next: bool = True) -> FilmEpisode:
        from app.services.audit import record_audit
        from app.services.film_rules import has_missing_reference

        if episode.status != "needs_approval":
            raise ValidationError("Naskah episode ini belum siap disetujui.")
        shots = self._shots(episode.id)
        if not shots:
            raise ValidationError("Episode ini belum punya adegan.")
        pending = [s.number for s in shots if s.approval == "rewrite_requested"]
        if pending:
            raise ValidationError("Adegan " + ", ".join(map(str, pending)) + " masih menunggu ditulis ulang.")
        extra = [episode.title, episode.lesson]
        flagged = [s.number for s in shots if has_missing_reference([s], extra)]
        if not flagged and has_missing_reference([], extra):
            raise ValidationError("Masih ada [PERLU RUJUKAN] di judul atau pelajaran episode.")
        if flagged:
            raise ValidationError("Masih ada [PERLU RUJUKAN] di adegan " + ", ".join(map(str, flagged)) + ".")
        for shot in shots:
            shot.approval = "approved"
        episode.status = "approved"
        episode.approved_by_user_id = user.id if user else None  # None: passed the automatic review
        episode.approved_at = utcnow()
        record_audit(
            self.db,
            action="film.episode_approved" if user else "film.episode_auto_approved",
            user_id=user.id if user else None,
            business_id=episode.business_id,
            entity_type="film_episode",
            entity_id=str(episode.id),
            details={"number": episode.number, "shots": len(shots)},
        )
        self.db.commit()
        self.db.refresh(episode)
        try:
            self._queue_pictures(episode)
        except Exception:  # noqa: BLE001 - the approval stands; pictures can be retried
            log.exception("Could not queue the film pictures")
        if write_next:
            self._write_next_after(episode)
        self.db.refresh(episode)
        return episode

    def _write_next_after(self, episode: FilmEpisode) -> None:
        series = self.get_series(episode.series_id)
        busy = self.db.scalar(
            select(FilmEpisode.id).where(
                FilmEpisode.series_id == series.id, FilmEpisode.status.in_(self.BUSY_STATES)
            )
        )
        if busy or series.plan_status != "approved":
            return
        ready = self.db.scalar(
            select(func.count()).select_from(FilmEpisode).where(
                FilmEpisode.series_id == series.id, FilmEpisode.status == "approved"
            )
        )
        if ready >= settings.film_stock_ahead:  # enough scripts wait for filming; resumed at clips_complete
            return
        try:
            self.create_next_episode(series)
        except Exception:  # noqa: BLE001 - the approval already stands
            self.db.rollback()
            log.exception("Could not start the next episode")

    def reject_episode(self, episode: FilmEpisode, user, notes: dict[int, str]) -> FilmEpisode:
        from app.services.film_script import FilmScriptWriter

        if episode.status != "needs_approval":
            raise ValidationError("Naskah episode ini tidak bisa ditolak pada status sekarang.")
        notes = {int(k): str(v).strip() for k, v in (notes or {}).items() if str(v).strip()}
        if not notes:
            raise ValidationError("Beri catatan untuk minimal satu adegan.")
        shots = {s.number: s for s in self._shots(episode.id)}
        unknown = sorted(n for n in notes if n not in shots)
        if unknown:
            raise ValidationError("Adegan tidak ditemukan: " + ", ".join(map(str, unknown)))
        for number, note in notes.items():
            shots[number].approval = "rewrite_requested"
            shots[number].owner_note = note[:1000]
        self.db.commit()
        # A failure keeps the shots in rewrite_requested and surfaces as a 422 with the reason.
        FilmScriptWriter(self.db).rewrite_shots(episode.id, sorted(notes))
        self.db.refresh(episode)
        return episode

    def edit_shot(self, shot: FilmShot, changes: dict) -> FilmShot:
        from app.services.film_rules import validate_shots

        allowed = (*self.FREE_EDITS, *self.CONTENT_EDITS)
        unknown = [k for k in changes if k not in allowed]
        if unknown:
            raise ValidationError("Kolom tidak bisa disunting: " + ", ".join(unknown))
        empty = [k for k, v in changes.items() if v is None and k != "dialogue"]
        if empty:
            raise ValidationError("Kolom tidak boleh kosong (null): " + ", ".join(empty))
        episode = self.db.get(FilmEpisode, shot.episode_id)
        if episode.status not in {"needs_approval", "approved", "clips_complete"}:
            raise ValidationError("Adegan belum bisa disunting pada status episode sekarang.")
        series = self.get_series(episode.series_id)
        known = {c.key: c for c in self.characters(series.id)}
        total = self.db.scalar(select(func.count()).select_from(FilmShot).where(FilmShot.episode_id == episode.id))
        candidate = {
            "number": shot.number,
            "location": shot.location,
            "characters": list(shot.characters or []),
            "start_frame": shot.start_frame,
            "camera": shot.camera,
            "actions": list(shot.actions or []),
            "dialogue": shot.dialogue,
            "narration": shot.narration,
            "ambience": shot.ambience,
            "source_ref": shot.source_ref,
        }
        for key, value in changes.items():
            candidate[key] = value.strip() if isinstance(value, str) else value
        problems = validate_shots(
            [candidate],
            known,
            first_number=shot.number,
            count=1,
            frame=shot.number <= 2 or shot.number > total - 2,
            extra_forbidden=series.extra_forbidden or [],
        )
        if problems:
            raise ValidationError("; ".join(problems[:5]))
        was_approved = shot.approval == "approved"
        frame_changed = "start_frame" in changes and candidate["start_frame"] != shot.start_frame
        content_changed = any(candidate[k] != getattr(shot, k) for k in self.CONTENT_EDITS if k in changes)
        for key in changes:
            setattr(shot, key, candidate[key])
        if content_changed and was_approved:
            shot.approval = "needs_approval"
        if content_changed and shot.clip_asset_id:
            # The old clip no longer matches the script: ask for a retake.
            shot.clip_asset_id = None
            if episode.status == "clips_complete":
                episode.status = "approved"
            if not episode.youtube_video_id:  # the assembled video is stale; it is made again later
                episode.video_url = ""
                episode.video_status = "none"
        self.db.commit()
        self.db.refresh(shot)
        if frame_changed and was_approved:
            try:
                self._redraw_shot(shot)
            except Exception:  # noqa: BLE001
                log.exception("Could not queue the picture redraw")
        return shot

    def approve_shot(self, shot: FilmShot, user) -> FilmShot:
        from app.services.audit import record_audit
        from app.services.film_rules import has_missing_reference

        episode = self.db.get(FilmEpisode, shot.episode_id)
        if episode.status not in {"approved", "clips_complete"} or shot.approval != "needs_approval":
            raise ValidationError("Adegan ini tidak bisa disetujui sekarang.")
        if has_missing_reference([shot], [episode.title, episode.lesson]):
            raise ValidationError(f"Masih ada [PERLU RUJUKAN] di adegan {shot.number}.")
        shot.approval = "approved"
        record_audit(
            self.db,
            action="film.shot_approved",
            user_id=user.id,
            business_id=episode.business_id,
            entity_type="film_shot",
            entity_id=str(shot.id),
            details={"number": shot.number, "episode_number": episode.number},
        )
        self.db.commit()
        self.db.refresh(shot)
        return shot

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
                    "draft_started_at": iso(ep.draft_started_at),
                    "shots_total": total,
                    "clips_done": done,
                }
            )
        return out

    # ------------------------------------------------------------ Flow pack, quota, clips

    def _last_frame_url(self, clip_asset_id: uuid.UUID | None) -> str | None:
        from app.models.content import ContentAsset

        asset = self.db.get(ContentAsset, clip_asset_id) if clip_asset_id else None
        return (asset.meta or {}).get("last_frame_url") if asset else None

    def _asset_url(self, asset_id: uuid.UUID | None) -> str | None:
        from app.models.content import ContentAsset

        if not asset_id:
            return None
        asset = self.db.get(ContentAsset, asset_id)
        return asset.storage_url if asset else None

    def today_quota(self, business_id: uuid.UUID, day: date | None = None) -> list[FilmShot]:
        from app.core.config import settings

        day = day or wib_today()
        row = self.db.scalar(select(FilmQuota).where(FilmQuota.business_id == business_id, FilmQuota.day == day))
        if row is None:
            picked = list(
                self.db.scalars(
                    select(FilmShot)
                    .join(FilmEpisode, FilmEpisode.id == FilmShot.episode_id)
                    .where(
                        FilmEpisode.business_id == business_id,
                        FilmEpisode.status.in_(("approved", "clips_complete")),
                        FilmShot.approval == "approved",
                        FilmShot.clip_asset_id.is_(None),
                    )
                    .order_by(FilmEpisode.approved_at, FilmEpisode.number, FilmShot.number)
                    .limit(settings.film_daily_clips)
                )
            )
            if not picked:
                return []  # nothing to store: a later call today can still pick once shots are approved
            self.db.add(FilmQuota(business_id=business_id, day=day, shot_ids=[str(s.id) for s in picked]))
            try:
                self.db.commit()
            except IntegrityError:  # a concurrent call stored the row first; use theirs
                self.db.rollback()
                row = self.db.scalar(
                    select(FilmQuota).where(FilmQuota.business_id == business_id, FilmQuota.day == day)
                )
                if row is None:
                    raise
                return self._quota_shots(row)
            return picked
        return self._quota_shots(row)

    def _quota_shots(self, row: FilmQuota) -> list[FilmShot]:
        ids = [uuid.UUID(str(i)) for i in (row.shot_ids or [])]
        if not ids:
            return []
        by_id = {s.id: s for s in self.db.scalars(select(FilmShot).where(FilmShot.id.in_(ids)))}
        return [by_id[i] for i in ids if i in by_id and by_id[i].approval == "approved"]

    def _failed_frames(self, episode: FilmEpisode, shots: list[FilmShot]) -> set[uuid.UUID]:
        """Shots whose newest picture job failed (so the pack can offer a redraw instead of waiting)."""
        from app.models.local_render import LocalRenderJob

        wanted = {f"film-shot:{s.id}": s.id for s in shots if s.frame_asset_id is None}
        if not wanted:
            return set()
        latest: dict[str, str] = {}
        for job in self.db.scalars(
            select(LocalRenderJob)
            .where(
                LocalRenderJob.project_id == episode.project_id,
                LocalRenderJob.style == "film3d",
                LocalRenderJob.scene_key.in_(list(wanted)),
            )
            .order_by(LocalRenderJob.created_at)
        ):
            latest[job.scene_key] = job.status  # later rows overwrite earlier ones
        return {wanted[key] for key, status in latest.items() if status == "failed"}

    def flow_pack(self, episode: FilmEpisode) -> dict:
        from app.services.film_rules import build_flow_prompt, continues_from, sheet_prompt

        series = self.get_series(episode.series_id)
        characters = self.characters(series.id)
        by_key = {c.key: c for c in characters}
        shots = self._shots(episode.id)
        today = {s.id for s in self.today_quota(episode.business_id)}
        pictures = settings.film_laptop_pictures
        failed = self._failed_frames(episode, shots) if pictures else set()
        frame_cast = {c.key for c in characters if c.kind == "frame"}
        out = []
        for i, s in enumerate(shots):
            approved = s.approval == "approved"
            before = shots[:i]
            sheets = [
                url
                for key in (s.characters or [])
                if key in by_key and (url := self._asset_url(by_key[key].sheet_asset_id))
            ]
            out.append(
                {
                    "id": str(s.id),
                    "number": s.number,
                    "start": _clock(s.start_seconds),
                    "end": _clock(s.start_seconds + 8),
                    "approval": s.approval,
                    "flow_prompt": build_flow_prompt(series, by_key, s, before) if approved else None,
                    "continues_from": continues_from(s, before),
                    "previous_last_frame_url": (
                        self._last_frame_url(before[-1].clip_asset_id)
                        if continues_from(s, before) is not None
                        else None
                    ),
                    "frame_url": self._asset_url(s.frame_asset_id),
                    "frame_pending": pictures and approved and s.frame_asset_id is None and s.id not in failed,
                    "frame_failed": pictures and approved and s.frame_asset_id is None and s.id in failed,
                    "sheet_urls": sheets,
                    "clip_url": self._asset_url(s.clip_asset_id),
                    "mode": _flow_mode(pictures, frame_cast & set(s.characters or [])),
                }
            )
        return {
            "episode": {
                "id": str(episode.id),
                "series_id": str(episode.series_id),
                "number": episode.number,
                "title": episode.title,
                "status": episode.status,
                "video_status": episode.video_status,
                "video_error": episode.video_error,
                "youtube_video_id": episode.youtube_video_id or None,
                "youtube_privacy": episode.youtube_privacy,
            },
            "pictures": pictures,
            "progress": {"done": sum(1 for s in shots if s.clip_asset_id), "total": len(shots)},
            "today": [str(s.id) for s in shots if s.id in today],
            "characters": [
                {
                    "id": str(c.id), "key": c.key, "name": c.name, "kind": c.kind,
                    "sheet_url": self._asset_url(c.sheet_asset_id), "sheet_prompt": sheet_prompt(series, c),
                }
                for c in characters
            ],
            "shots": out,
        }

    def upload_clip(self, shot: FilmShot, data: bytes) -> FilmShot:
        from app.models.content import ContentAsset, MediaFile
        from app.services.storage import get_storage

        if shot.approval != "approved":
            raise ValidationError("Adegan ini belum disetujui, klip belum bisa diunggah.")
        if len(data) > MAX_CLIP_BYTES:
            raise ValidationError("Berkas terlalu besar (maksimal 80 MB).")
        if len(data) < 12 or data[4:8] != b"ftyp":
            raise ValidationError("Berkas bukan video MP4.")
        with tempfile.TemporaryDirectory() as tmp:
            probe_path = Path(tmp) / "clip.mp4"
            probe_path.write_bytes(data)
            seconds = probe_duration_seconds(probe_path)
            last_frame = last_frame_png(probe_path)
        if seconds is not None and not (MIN_CLIP_SECONDS <= seconds <= MAX_CLIP_SECONDS):
            raise ValidationError(
                f"Durasi klip {seconds:.1f} detik; harus sekitar 8 detik (6-10 detik)."
            )
        episode = self.db.get(FilmEpisode, shot.episode_id)
        storage = get_storage()
        url, path = storage.save_bytes(data, f"film-clip-{shot.number:02d}.mp4", subdir="clips")
        frame_url, frame_path = (
            storage.save_bytes(last_frame, f"film-akhir-{shot.number:02d}.png", subdir="frames")
            if last_frame
            else (None, None)
        )
        try:
            asset = ContentAsset(
                project_id=episode.project_id, business_id=episode.business_id, asset_type="clip",
                name=f"Adegan {shot.number} (Google Flow)"[:300], storage_url=url, mime_type="video/mp4",
                meta={
                    "film_shot_id": str(shot.id), "source": "google_flow", "ai_generated": True,
                    "last_frame_url": frame_url,
                },
            )
            self.db.add(asset)
            self.db.add(
                MediaFile(
                    business_id=episode.business_id, project_id=episode.project_id, filename=path.name,
                    path=str(path), mime_type="video/mp4", size_bytes=len(data), checksum=storage.checksum(data),
                    source="generated", license_note="Made by the owner in Google Flow.",
                )
            )
            if frame_path:
                self.db.add(
                    MediaFile(
                        business_id=episode.business_id, project_id=episode.project_id,
                        filename=frame_path.name, path=str(frame_path), mime_type="image/png",
                        size_bytes=len(last_frame), checksum=storage.checksum(last_frame),
                        source="generated", license_note="Last picture of a clip made in Google Flow.",
                    )
                )
            self.db.flush()
            shot.clip_asset_id = asset.id
            self.db.flush()
            total = self.db.scalar(select(func.count()).select_from(FilmShot).where(FilmShot.episode_id == episode.id))
            done = self.db.scalar(
                select(func.count())
                .select_from(FilmShot)
                .where(FilmShot.episode_id == episode.id, FilmShot.clip_asset_id.is_not(None))
            )
            complete = total and done == total and episode.status == "approved"
            if complete:
                episode.status = "clips_complete"
            self.db.commit()
        except Exception:
            self.db.rollback()
            path.unlink(missing_ok=True)
            if frame_path:
                frame_path.unlink(missing_ok=True)
            raise
        self.db.refresh(shot)
        if complete:
            self._notify_owner(
                episode.business_id,
                f"✅ Semua {total} klip {episode.title} sudah masuk. Karyawan mulai merakit dan mengunggah videonya.",
            )
            self.queue_publish(episode)
            self._write_next_after(episode)
        return shot

    def upload_sheet(self, character: FilmCharacter, data: bytes) -> FilmCharacter:
        """The owner's character picture (made in Flow), reused as an Ingredients reference in every shot."""
        from app.models.content import ContentAsset, MediaFile
        from app.services.storage import get_storage

        if len(data) > MAX_SHEET_BYTES:
            raise ValidationError("Gambar terlalu besar (maksimal 15 MB).")
        kind = next((v for magic, v in SHEET_TYPES.items() if data.startswith(magic)), None)
        if kind is None or (kind[1] == "webp" and data[8:12] != b"WEBP"):
            raise ValidationError("Berkas harus gambar PNG, JPG, atau WebP.")
        mime, ext = kind
        episode = self.db.scalar(
            select(FilmEpisode).where(FilmEpisode.series_id == character.series_id)
            .order_by(FilmEpisode.number.desc()).limit(1)
        )
        if not episode:
            raise ValidationError("Belum ada episode untuk menyimpan gambar tokoh.")
        storage = get_storage()
        url, path = storage.save_bytes(data, f"film-tokoh-{character.key.lower()}.{ext}", subdir="sheets")
        try:
            asset = ContentAsset(
                project_id=episode.project_id, business_id=episode.business_id, asset_type="image",
                name=f"Tokoh {character.name} (Google Flow)"[:300], storage_url=url, mime_type=mime,
                meta={"film_character_id": str(character.id), "source": "google_flow", "ai_generated": True},
            )
            self.db.add(asset)
            self.db.add(
                MediaFile(
                    business_id=episode.business_id, project_id=episode.project_id, filename=path.name,
                    path=str(path), mime_type=mime, size_bytes=len(data), checksum=storage.checksum(data),
                    source="generated", license_note="Made by the owner in Google Flow.",
                )
            )
            self.db.flush()
            character.sheet_asset_id = asset.id
            self.db.commit()
        except Exception:
            self.db.rollback()
            path.unlink(missing_ok=True)
            raise
        self.db.refresh(character)
        return character

    # ------------------------------------------------------------ publish (stage 2)

    def queue_publish(self, episode: FilmEpisode) -> None:
        """Assemble and upload on the worker; inline when there is no queue. Failures land on the episode."""
        from app.core.config import settings

        if episode.youtube_video_id:
            self._notify_owner(episode.business_id, f"ℹ️ {episode.title} sudah pernah diunggah, tidak diunggah ulang.")
            return
        episode.video_status = "assembling"
        episode.video_error = ""
        self.db.commit()
        if settings.celery_task_always_eager:
            self._publish_inline(episode.id)
            return
        from app.workers.tasks import publish_film_episode

        try:
            publish_film_episode.delay(str(episode.id))
        except Exception:
            log.exception("Could not queue the film publish; running inline")
            self._publish_inline(episode.id)

    def _publish_inline(self, episode_id: uuid.UUID) -> None:
        from app.services.film_publish import FilmPublisher

        try:
            FilmPublisher(self.db).run(episode_id)
        except Exception:  # noqa: BLE001 - already recorded on the episode
            log.exception("Film publish failed")

    def retry_publish(self, episode: FilmEpisode) -> FilmEpisode:
        if episode.status != "clips_complete":
            raise ValidationError("Klip episode ini belum lengkap.")
        if episode.youtube_video_id:
            raise ValidationError("Episode ini sudah diunggah ke YouTube.")
        if episode.video_status not in {"none", "failed"}:
            raise ConflictError("Video episode ini sedang dirakit atau diunggah.")
        self.queue_publish(episode)
        self.db.refresh(episode)
        return episode

    def _notify_owner(self, business_id: uuid.UUID, text: str) -> None:
        from app.services.film_reminders import notify_owner

        notify_owner(self.db, business_id, text)
