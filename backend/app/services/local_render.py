"""Story-video pictures and clips drawn on the owner's own computer (local ComfyUI), for free.

The server cannot reach that computer, so a small agent there polls `claim`, renders each job and
uploads the result (`complete`). When every job of a batch has finished or failed, the video is
assembled on the server: scenes without a local picture get one from the image provider, scenes
without a clip keep the slow zoom. If the computer goes quiet for too long, the watchdog gives up
on the remaining jobs so the video still gets made.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.errors import NotFoundError, ValidationError
from app.models.base import utcnow
from app.models.business import Business
from app.models.content import ContentAsset, ContentProject, MediaFile
from app.models.local_render import LocalRenderJob, RenderAgent
from app.services.storage import get_storage

log = logging.getLogger(__name__)

#: The agent asks for work every few seconds; quieter than this, it counts as offline.
AGENT_ONLINE = timedelta(minutes=3)
#: Offline this long with work left: give up on the rest and assemble with fallbacks.
GIVE_UP_AFTER = timedelta(minutes=45)
#: A claimed job not finished in this time goes back to the queue (the agent crashed or restarted).
STALE = {"image": timedelta(minutes=20), "clip": timedelta(minutes=50)}
MAX_ATTEMPTS = 2
ACTIVE = ("waiting", "pending", "claimed")
MAX_BYTES = {"image": 15 * 1024 * 1024, "clip": 80 * 1024 * 1024}

#: Picture and clip sizes per aspect ratio (Animagine XL likes ~1 megapixel; Wan needs multiples of 16).
IMAGE_SIZE = {"16:9": (1344, 768), "9:16": (768, 1344), "1:1": (1024, 1024)}
CLIP_SIZE = {"16:9": (848, 480), "9:16": (480, 848), "1:1": (624, 624)}
CLIP_SECONDS = 5.0


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


class LocalRenderService:
    def __init__(self, db: Session):
        self.db = db

    # ------------------------------------------------------------------ agent

    @staticmethod
    def enabled() -> bool:
        return bool(settings.render_agent_token)

    def last_seen(self) -> datetime | None:
        return _aware(self.db.scalar(select(RenderAgent.last_seen_at).order_by(RenderAgent.last_seen_at.desc()).limit(1)))

    def agent_online(self) -> bool:
        seen = self.last_seen()
        return bool(seen and utcnow() - seen <= AGENT_ONLINE)

    def touch_agent(self, name: str) -> None:
        name = (name or "laptop").strip()[:80] or "laptop"
        agent = self.db.scalar(select(RenderAgent).where(RenderAgent.name == name))
        if agent:
            agent.last_seen_at = utcnow()
        else:
            self.db.add(RenderAgent(name=name, last_seen_at=utcnow()))
        self.db.commit()

    # ------------------------------------------------------------------ owner side

    def start(self, business: Business, project: ContentProject, aspect_ratio: str = "16:9") -> dict:
        """Queue anime pictures for every scene and clips for the most dramatic ones."""
        from app.services.content_factory import ContentFactory

        if not self.enabled():
            raise ValidationError("The laptop render agent is not set up on this server (RENDER_AGENT_TOKEN).")
        if not self.agent_online():
            raise ValidationError(
                "The laptop render agent is offline. Start 'Render Agent' on the laptop, then try again."
            )
        if self._active_jobs(project.id):
            raise ValidationError("This video is already being drawn on the laptop.")
        aspect_ratio = aspect_ratio if aspect_ratio in IMAGE_SIZE else "16:9"
        factory = ContentFactory(self.db)
        layout = factory.scene_layout(project)
        sections, counts, keys = layout["sections"], layout["counts"], layout["keys"]
        plan = factory.plan_scene_prompts(
            business, project, sections, counts, anime=True, motions=max(settings.local_render_clips, 0), strict=True
        )
        done_pictures = {
            key for key, asset in factory._scene_assets(project, "image").items() if (asset.meta or {}).get("local_render")
        }
        done_clips = set(factory._scene_assets(project, "clip"))
        batch = uuid.uuid4()
        width, height = IMAGE_SIZE[aspect_ratio]
        clip_width, clip_height = CLIP_SIZE[aspect_ratio]
        style = plan.get("style") or ""
        for i, row in enumerate(keys):
            for j, key in enumerate(row):
                if key in done_pictures:
                    continue
                self.db.add(
                    LocalRenderJob(
                        batch_id=batch, business_id=business.id, project_id=project.id, kind="image",
                        scene_key=key, prompt=f"{plan['prompts'][i][j]}, {style}".strip(", ")[:4000],
                        width=width, height=height, aspect_ratio=aspect_ratio, status="pending",
                    )
                )
        for i, j, motion in plan.get("motions") or []:
            key = keys[i][j]
            if key in done_clips:
                continue
            self.db.add(
                LocalRenderJob(
                    batch_id=batch, business_id=business.id, project_id=project.id, kind="clip",
                    scene_key=key, prompt=motion, width=clip_width, height=clip_height,
                    seconds=CLIP_SECONDS, aspect_ratio=aspect_ratio,
                    status="pending" if key in done_pictures else "waiting",
                )
            )
        self.db.flush()
        if not self._active_jobs(project.id):
            raise ValidationError("Every scene already has its laptop picture and clip; render the video instead.")
        project.status = "rendering_local"
        self.db.add(project)
        self.db.commit()
        return self.progress(project)

    def progress(self, project: ContentProject) -> dict:
        batch = self.db.scalar(
            select(LocalRenderJob.batch_id)
            .where(LocalRenderJob.project_id == project.id)
            .order_by(LocalRenderJob.created_at.desc())
            .limit(1)
        )
        jobs = (
            list(self.db.scalars(select(LocalRenderJob).where(LocalRenderJob.batch_id == batch))) if batch else []
        )

        def count(kind: str, *statuses: str) -> int:
            return sum(1 for job in jobs if job.kind == kind and job.status in statuses)

        seen = self.last_seen()
        current = next((job for job in jobs if job.status == "claimed"), None)
        return {
            "enabled": self.enabled(),
            "agent_online": self.agent_online(),
            "agent_last_seen": seen.isoformat() if seen else None,
            "project_status": project.status,
            "batch_id": str(batch) if batch else None,
            "images": {"total": count("image", *ACTIVE, "done", "failed"), "done": count("image", "done"),
                       "failed": count("image", "failed")},
            "clips": {"total": count("clip", *ACTIVE, "done", "failed"), "done": count("clip", "done"),
                      "failed": count("clip", "failed")},
            "current": {"kind": current.kind, "scene_key": current.scene_key} if current else None,
            "active": any(job.status in ACTIVE for job in jobs),
        }

    def cancel(self, project: ContentProject) -> dict:
        for job in self._active_jobs(project.id):
            job.status = "failed"
            job.error = "Cancelled by the owner."
            job.finished_at = utcnow()
        if project.status == "rendering_local":
            project.status = "media_pending"
        self.db.commit()
        return self.progress(project)

    # ------------------------------------------------------------------ agent side

    def claim(self, agent: str, styles: list[str] | None = None) -> LocalRenderJob | None:
        self.touch_agent(agent)
        styles = styles or ["anime"]  # old agents never take film jobs
        now = utcnow()
        for job in self.db.scalars(select(LocalRenderJob).where(LocalRenderJob.status == "claimed")):
            claimed = _aware(job.claimed_at)
            if claimed and now - claimed > STALE.get(job.kind, STALE["clip"]):
                self._retry_or_fail(job, "The laptop did not finish this job in time.")
        self._release_clips()
        self.db.commit()
        # pictures first (every scene needs one), oldest batch first
        for kind in ("image", "clip"):
            job = self.db.scalar(
                select(LocalRenderJob)
                .where(
                    LocalRenderJob.status == "pending", LocalRenderJob.kind == kind, LocalRenderJob.style.in_(styles)
                )
                .order_by(LocalRenderJob.created_at, LocalRenderJob.scene_key)
                .limit(1)
            )
            if job:
                job.status = "claimed"
                job.attempts += 1
                job.agent = agent[:80]
                job.claimed_at = now
                self.db.commit()
                return job
        return None

    def get_job(self, job_id: uuid.UUID) -> LocalRenderJob:
        job = self.db.get(LocalRenderJob, job_id)
        if not job:
            raise NotFoundError("Render job not found")
        return job

    def input_path(self, job: LocalRenderJob) -> Path:
        """The picture a clip job animates (the scene's laptop picture)."""
        from app.services.content_factory import ContentFactory, _local_path_from_url

        project = self.db.get(ContentProject, job.project_id)
        asset = ContentFactory(self.db)._scene_assets(project, "image").get(job.scene_key) if project else None
        if not asset or job.kind != "clip":
            raise NotFoundError("This job has no input picture.")
        return _local_path_from_url(get_storage(), asset.storage_url)

    def complete(self, job: LocalRenderJob, data: bytes) -> LocalRenderJob:
        if job.status != "claimed":
            raise ValidationError(f"This job is {job.status}, not waiting for a result.")
        if len(data) > MAX_BYTES[job.kind]:
            raise ValidationError("The uploaded file is too large.")
        is_png = data[:8] == b"\x89PNG\r\n\x1a\n"
        is_mp4 = len(data) > 12 and data[4:8] == b"ftyp"
        if (job.kind == "image" and not is_png) or (job.kind == "clip" and not is_mp4):
            raise ValidationError("The uploaded file is not a PNG picture or an MP4 clip.")
        project = self.db.get(ContentProject, job.project_id)
        if not project:
            raise NotFoundError("Content project not found")
        storage = get_storage()
        scene = job.scene_key.split(":", 1)[-1].replace(":", "-")
        film = job.style == "film3d"
        if film:
            url, path = storage.save_bytes(data, f"film-{scene}.png", subdir="images")
            mime, asset_type, name = "image/png", "image", "Film picture (laptop)"
        elif job.kind == "image":
            url, path = storage.save_bytes(data, f"scene-{scene}-anime.png", subdir="images")
            mime, asset_type, name = "image/png", "image", f"Scene {scene} (laptop, anime)"
        else:
            url, path = storage.save_bytes(data, f"scene-{scene}-clip.mp4", subdir="clips")
            mime, asset_type, name = "video/mp4", "clip", f"Scene {scene} clip (laptop, animated)"
        asset = ContentAsset(
            project_id=project.id, business_id=project.business_id, asset_type=asset_type, name=name[:300],
            storage_url=url, mime_type=mime,
            meta={
                "scene_key": job.scene_key, "prompt": job.prompt, "license": "generated", "ai_generated": True,
                "local_render": True,
                "model": "film3d" if film else "animagine-xl-4.0" if job.kind == "image" else "wan2.2-i2v-a14b",
            },
        )
        self.db.add(asset)
        self.db.add(
            MediaFile(
                business_id=project.business_id, project_id=project.id, filename=path.name, path=str(path),
                mime_type=mime, size_bytes=len(data), checksum=storage.checksum(data), source="generated",
                license_note="Generated on the owner's computer with open models (local ComfyUI).",
            )
        )
        self.db.flush()
        job.asset_id = asset.id
        job.status = "done"
        job.error = ""
        job.finished_at = utcnow()
        if film:
            from app.services.film_pictures import FilmPictures

            FilmPictures(self.db).attach(job, asset)
            self.db.commit()
            return job  # film pictures never assemble a story video
        self._release_clips()
        self.db.commit()
        self._maybe_finish(job.batch_id)
        return job

    def fail(self, job: LocalRenderJob, error: str) -> LocalRenderJob:
        if job.status != "claimed":
            raise ValidationError(f"This job is {job.status}, not running.")
        self._retry_or_fail(job, error or "The laptop could not render this job.")
        self.db.commit()
        if job.style != "film3d":
            self._maybe_finish(job.batch_id)
        return job

    # ------------------------------------------------------------------ bookkeeping

    def _active_jobs(self, project_id: uuid.UUID) -> list[LocalRenderJob]:
        return list(
            self.db.scalars(
                select(LocalRenderJob).where(LocalRenderJob.project_id == project_id, LocalRenderJob.status.in_(ACTIVE))
            )
        )

    def _retry_or_fail(self, job: LocalRenderJob, error: str) -> None:
        job.error = error[:1000]
        if job.attempts < MAX_ATTEMPTS:
            job.status = "pending"
            job.claimed_at = None
            return
        job.status = "failed"
        job.finished_at = utcnow()
        if job.kind == "image":
            # nothing to animate without the picture
            for clip in self.db.scalars(
                select(LocalRenderJob).where(
                    LocalRenderJob.batch_id == job.batch_id,
                    LocalRenderJob.kind == "clip",
                    LocalRenderJob.scene_key == job.scene_key,
                    LocalRenderJob.status == "waiting",
                )
            ):
                clip.status = "failed"
                clip.error = "Its picture could not be drawn."
                clip.finished_at = utcnow()

    def _release_clips(self) -> None:
        """Clip jobs become claimable once their scene's picture is done."""
        waiting = list(self.db.scalars(select(LocalRenderJob).where(LocalRenderJob.status == "waiting")))
        for clip in waiting:
            picture = self.db.scalar(
                select(LocalRenderJob.id).where(
                    LocalRenderJob.batch_id == clip.batch_id,
                    LocalRenderJob.kind == "image",
                    LocalRenderJob.scene_key == clip.scene_key,
                    LocalRenderJob.status == "done",
                )
            )
            if picture:
                clip.status = "pending"

    def _maybe_finish(self, batch_id: uuid.UUID) -> None:
        jobs = list(self.db.scalars(select(LocalRenderJob).where(LocalRenderJob.batch_id == batch_id)))
        if not jobs or any(job.status in ACTIVE for job in jobs):
            return
        project = self.db.get(ContentProject, jobs[0].project_id)
        if not project or project.status != "rendering_local":
            return
        project.status = "assembling"
        self.db.commit()
        queue_assembly(self.db, project.id, jobs[0].aspect_ratio)

    def watchdog(self) -> int:
        """Give up on jobs the laptop has not touched for too long, so their videos still get made."""
        seen = self.last_seen()
        if seen and utcnow() - seen < GIVE_UP_AFTER:
            return 0
        given_up = 0
        batches: set[uuid.UUID] = set()
        for job in self.db.scalars(select(LocalRenderJob).where(LocalRenderJob.status.in_(ACTIVE))):
            if job.style == "film3d":
                continue  # film pictures wait for the laptop
            created = _aware(job.created_at)
            if created and utcnow() - created < GIVE_UP_AFTER:
                continue
            job.status = "failed"
            job.error = "The laptop render agent was offline."
            job.finished_at = utcnow()
            batches.add(job.batch_id)
            given_up += 1
        self.db.commit()
        for batch in batches:
            self._maybe_finish(batch)
        return given_up

    def assemble(self, project_id: uuid.UUID, aspect_ratio: str = "16:9") -> ContentAsset | None:
        from app.services.content_factory import ContentFactory

        project = self.db.get(ContentProject, project_id)
        if not project:
            return None
        business = self.db.get(Business, project.business_id)
        try:
            video = ContentFactory(self.db).render_story_video(business, project, aspect_ratio=aspect_ratio)
        except Exception:
            self.db.rollback()
            project = self.db.get(ContentProject, project_id)
            project.status = "render_failed"
            self.db.commit()
            log.exception("Assembling the laptop-rendered video failed for project %s", project_id)
            raise
        return video


def queue_assembly(db: Session, project_id: uuid.UUID, aspect_ratio: str) -> None:
    """Assemble on the worker (it takes minutes); inline when there is no queue."""
    if settings.celery_task_always_eager:
        LocalRenderService(db).assemble(project_id, aspect_ratio)
        return
    from app.workers.tasks import assemble_local_render

    try:
        assemble_local_render.delay(str(project_id), aspect_ratio)
    except Exception:
        log.exception("Could not queue the assembly; assembling inline")
        LocalRenderService(db).assemble(project_id, aspect_ratio)
