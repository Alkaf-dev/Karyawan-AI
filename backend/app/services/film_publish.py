"""Publish a finished episode: the video editor assembles it, the YouTube manager uploads it."""
from __future__ import annotations

import logging
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ExternalServiceError, NotFoundError, ValidationError
from app.models.base import utcnow
from app.models.film import FilmEpisode, FilmSeries

log = logging.getLogger(__name__)

PLAYLIST = "Film Sirah"
CATEGORY_EDUCATION = "27"
TAGS = ["Film Sirah", "Sirah Nabawiyah", "kisah islami anak", "animasi islami", "kisah nabi"]
AI_NOTE = "Naskah ditinjau ustadz. Gambar dan suara dibuat dengan bantuan AI."
STEP_ROLES = {"narration": "voiceover_producer", "assembly": "video_editor", "upload": "youtube_manager"}
STEP_TITLES = {
    "narration": "Membuat suara narator",
    "assembly": "Merakit video",
    "upload": "Mengunggah ke YouTube",
}


def video_title(episode: FilmEpisode) -> str:
    return f"Episode {episode.number}: {episode.title}"[:100]


def build_description(episode: FilmEpisode, series: FilmSeries) -> str:
    lines = [f"{series.title} - {video_title(episode)}", ""]
    if episode.lesson:
        lines += [f"Pelajaran: {episode.lesson}", ""]
    if episode.refs:
        lines.append("Rujukan:")
        lines += [f"- {ref.get('label', '')}" for ref in episode.refs]
        lines.append("")
    lines += [AI_NOTE, "", "#FilmSirah #KisahIslami #SirahNabawiyah"]
    return "\n".join(lines)


class FilmPublisher:
    def __init__(self, db: Session):
        self.db = db
        self._step: str | None = None
        self._business_id: uuid.UUID | None = None

    # ------------------------------------------------------------ office

    def _agent_id(self, step: str):
        from app.services.agent_registry import resolve_agent

        agent = resolve_agent(self.db, self._business_id, STEP_ROLES[step])
        return agent.id if agent else None

    def _event(self, step: str, kind: str, title: str, **extra) -> None:
        from app.services.office_events import record_office_event

        try:
            agent_id = self._agent_id(step)
            if agent_id:
                record_office_event(
                    self.db, self._business_id, f"agent.task.{kind}", agent_id=agent_id,
                    payload={"title": title, "task_type": "video", **extra},
                )
        except Exception:  # the office view is never worth failing a publish over
            log.exception("Film office event failed")
            self.db.rollback()

    def _begin(self, step: str, episode: FilmEpisode) -> None:
        if self._step:
            self._event(self._step, "completed", f"{STEP_TITLES[self._step]}: {video_title(episode)}")
        self._step = step
        self._event(step, "started", f"{STEP_TITLES[step]}: {video_title(episode)}")

    # ------------------------------------------------------------ run

    def _account(self, business_id: uuid.UUID):
        from app.models.social import SocialAccount

        return self.db.scalar(
            select(SocialAccount)
            .where(
                SocialAccount.business_id == business_id,
                SocialAccount.platform_key == "youtube",
                SocialAccount.status == "connected",
            )
            .limit(1)
        )

    def run(self, episode_id: uuid.UUID, *, final_attempt: bool = True) -> FilmEpisode:
        """Assemble (unless already assembled) and upload. Network and quota errors are re-raised for a retry
        unless this is the final attempt; every failure is recorded on the episode."""
        episode = self.db.get(FilmEpisode, episode_id)
        if not episode:
            raise NotFoundError("Film episode not found.")
        self._business_id = episode.business_id
        if episode.youtube_video_id:
            self._notify(episode, f"ℹ️ {video_title(episode)} sudah pernah diunggah, jadi tidak diunggah ulang.")
            return episode
        try:
            self._run(episode)
        except Exception as exc:  # noqa: BLE001 - recorded on the episode, re-raised when worth a retry
            self.db.rollback()
            message = str(getattr(exc, "message", exc))[:1000]
            retry = isinstance(exc, ExternalServiceError) and not final_attempt
            episode = self.db.get(FilmEpisode, episode_id)
            # "retrying": the worker tries again by itself, so the owner's retry button stays hidden.
            episode.video_status = "retrying" if retry else "failed"
            episode.video_error = message
            self.db.commit()
            if self._step:
                self._event(self._step, "failed", video_title(episode), error=message)
            if retry:
                raise
            self._notify(episode, f"⚠️ {video_title(episode)} gagal dirakit/diunggah: {message[:300]}")
        return episode

    def _run(self, episode: FilmEpisode) -> None:
        from app.integrations.base import get_access_token
        from app.integrations.youtube import YouTubeAdapter
        from app.services.content_factory import _local_path_from_url
        from app.services.film_video import FilmVideoEditor
        from app.services.storage import get_storage

        series = self.db.get(FilmSeries, episode.series_id)
        account = self._account(episode.business_id)
        if not account:
            raise ValidationError("Akun YouTube bisnis ini belum tersambung.")

        path: Path | None = None
        if episode.video_url:
            existing = _local_path_from_url(get_storage(), episode.video_url)
            path = existing if existing.exists() else None
        if path is None:
            episode.video_status = "assembling"
            episode.video_error = ""
            self.db.commit()
            url, path = FilmVideoEditor(self.db).assemble(episode, on_step=lambda step: self._begin(step, episode))
            episode.video_url = url
        episode.video_status = "uploading"
        episode.video_error = ""
        self.db.commit()
        self._begin("upload", episode)

        token = get_access_token(self.db, account)
        adapter = YouTubeAdapter()
        result = adapter.upload_video(
            token,
            file_path=path,
            title=video_title(episode),
            description=build_description(episode, series),
            tags=[*TAGS, series.title],
            privacy_status="public",
            category_id=CATEGORY_EDUCATION,
            language="id",
            contains_synthetic_media=True,
            made_for_kids=True,
        )
        video_id = result.get("video_id") or ""
        if not video_id:
            raise ExternalServiceError("YouTube tidak mengembalikan ID video.")
        privacy = (result.get("status") or {}).get("privacyStatus") or "public"
        episode.youtube_video_id = video_id
        episode.youtube_privacy = privacy
        episode.video_status = "published"
        episode.published_at = utcnow()
        self.db.commit()
        try:
            playlist_id = adapter.find_or_create_playlist(token, PLAYLIST)
            adapter.add_to_playlist(token, playlist_id, video_id)
        except Exception:  # needs the manage scope; never fail the upload over it
            log.warning("Film playlist update failed for %s", video_id, exc_info=True)
        self._record_video(episode, account, privacy)
        self._event("upload", "completed", f"{STEP_TITLES['upload']}: {video_title(episode)}")
        self._step = None
        link = f"https://youtu.be/{video_id}"
        note = "" if privacy == "public" else (
            "\nMasih Private karena audit YouTube API belum disetujui; ubah ke Publik di YouTube Studio."
        )
        self._notify(episode, f"🎬 {video_title(episode)} sudah diunggah ke YouTube: {link}{note}")

    def _record_video(self, episode: FilmEpisode, account, privacy: str) -> None:
        from app.models.youtube import YouTubeChannel, YouTubeVideo

        try:
            channel = self.db.scalar(select(YouTubeChannel).where(YouTubeChannel.social_account_id == account.id))
            if channel:
                self.db.add(YouTubeVideo(
                    channel_id=channel.id, business_id=episode.business_id, content_project_id=episode.project_id,
                    video_id=episode.youtube_video_id, title=video_title(episode), description="", tags=TAGS,
                    status="uploaded", privacy=privacy, uploaded_at=utcnow(),
                ))
                self.db.commit()
        except Exception:
            log.exception("Could not record the film video")
            self.db.rollback()

    def _notify(self, episode: FilmEpisode, text: str) -> None:
        from app.services.film_reminders import notify_owner

        notify_owner(self.db, episode.business_id, text)
