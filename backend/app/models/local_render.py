from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, UUIDPrimaryKeyMixin, utcnow


class LocalRenderJob(UUIDPrimaryKeyMixin, Base):
    """One picture or one animated clip for a story video, drawn on the owner's own computer.

    The server cannot reach that computer, so a small agent there polls for jobs, renders them with
    ComfyUI and uploads the result. A clip job waits until its scene's picture exists.
    """

    __tablename__ = "local_render_jobs"

    batch_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("content_projects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # "image" (an illustration) or "clip" (a few seconds of animation from that illustration)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    # "anime" (the story videos) or "film" (3D, for the Sirah film frames)
    style: Mapped[str] = mapped_column(String(20), default="anime", server_default="anime")
    scene_key: Mapped[str] = mapped_column(String(160), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, default="")
    width: Mapped[int] = mapped_column(Integer, nullable=False)
    height: Mapped[int] = mapped_column(Integer, nullable=False)
    seconds: Mapped[float] = mapped_column(Float, default=0.0)
    aspect_ratio: Mapped[str] = mapped_column(String(10), default="16:9")
    # waiting (clip without its picture yet) | pending | claimed | done | failed
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    agent: Mapped[str] = mapped_column(String(80), default="")
    error: Mapped[str] = mapped_column(String(1000), default="")
    asset_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RenderAgent(UUIDPrimaryKeyMixin, Base):
    """A computer running the render agent, and when it last asked for work."""

    __tablename__ = "render_agents"

    name: Mapped[str] = mapped_column(String(80), nullable=False, unique=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
