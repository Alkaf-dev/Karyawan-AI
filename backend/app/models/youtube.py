from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, JSON, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utcnow


class YouTubeChannel(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "youtube_channels"

    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    social_account_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("social_accounts.id", ondelete="SET NULL"), index=True
    )
    channel_id: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    custom_url: Mapped[str] = mapped_column(String(300), default="")
    subscriber_count: Mapped[int] = mapped_column(Integer, default=0)
    video_count: Mapped[int] = mapped_column(Integer, default=0)
    view_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(40), default="connected")
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class YouTubeVideo(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "youtube_videos"

    channel_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("youtube_channels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    content_project_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("content_projects.id", ondelete="SET NULL"), index=True
    )
    video_id: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(40), default="uploaded", index=True)
    privacy: Mapped[str] = mapped_column(String(30), default="private")
    publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    thumbnail_url: Mapped[str] = mapped_column(String(1000), default="")
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class YouTubePlaylist(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "youtube_playlists"

    channel_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("youtube_channels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    playlist_id: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(300), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    item_count: Mapped[int] = mapped_column(Integer, default=0)


class YouTubeVideoAnalytics(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "youtube_video_analytics"

    youtube_video_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("youtube_videos.id", ondelete="CASCADE"), nullable=False, index=True
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    views: Mapped[int] = mapped_column(Integer, default=0)
    watch_time_minutes: Mapped[int] = mapped_column(Integer, default=0)
    average_view_duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    average_view_percentage: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    impressions: Mapped[int] = mapped_column(Integer, default=0)
    ctr: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    subscribers_gained: Mapped[int] = mapped_column(Integer, default=0)
    estimated_revenue: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    retention: Mapped[dict] = mapped_column(JSON, default=dict)


class YouTubeMonetizationStatus(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "youtube_monetization_status"

    channel_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("youtube_channels.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True
    )
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    subscriber_count: Mapped[int] = mapped_column(Integer, default=0)
    public_watch_hours: Mapped[int] = mapped_column(Integer, default=0)
    shorts_views_90d: Mapped[int] = mapped_column(Integer, default=0)
    eligibility_conditions: Mapped[dict] = mapped_column(JSON, default=dict)
    policy_compliant: Mapped[bool] = mapped_column(Boolean, default=False)
    application_status: Mapped[str] = mapped_column(String(60), default="not_eligible")
    source_note: Mapped[str] = mapped_column(String(1000), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
