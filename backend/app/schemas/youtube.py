from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class ChannelOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    social_account_id: uuid.UUID | None
    channel_id: str
    title: str
    description: str
    custom_url: str
    subscriber_count: int
    video_count: int
    view_count: int
    status: str
    last_synced_at: datetime | None
    created_at: datetime


class VideoOut(ORMModel):
    id: uuid.UUID
    channel_id: uuid.UUID
    business_id: uuid.UUID
    content_project_id: uuid.UUID | None
    video_id: str
    title: str
    description: str
    tags: list
    status: str
    privacy: str
    publish_at: datetime | None
    thumbnail_url: str
    duration_seconds: int
    uploaded_at: datetime | None
    created_at: datetime


class VideoAnalyticsOut(ORMModel):
    id: uuid.UUID
    youtube_video_id: uuid.UUID
    captured_at: datetime
    views: int
    watch_time_minutes: int
    average_view_duration_seconds: int
    average_view_percentage: Decimal | None
    impressions: int
    ctr: Decimal | None
    subscribers_gained: int
    estimated_revenue: Decimal | None
    retention: dict


class MonetizationStatusOut(ORMModel):
    id: uuid.UUID
    channel_id: uuid.UUID
    business_id: uuid.UUID
    captured_at: datetime
    subscriber_count: int
    public_watch_hours: int
    shorts_views_90d: int
    eligibility_conditions: dict
    policy_compliant: bool
    application_status: str
    source_note: str
    notes: str


class UploadFromProjectRequest(BaseModel):
    channel_id: uuid.UUID
    project_id: uuid.UUID
    title: str = Field(min_length=2, max_length=100)
    description: str = Field(default="", max_length=5000)
    tags: list[str] = Field(default_factory=list)
    privacy: str = Field(default="private", pattern="^(private|unlisted|public)$")
    publish_at: datetime | None = None


class UploadResult(BaseModel):
    post_id: uuid.UUID
    status: str
    results: list[dict]
    note: str


class VideoUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=2, max_length=100)
    description: str | None = Field(default=None, max_length=5000)
    tags: list[str] | None = None
    privacy: str | None = Field(default=None, pattern="^(private|unlisted|public)$")
    publish_at: datetime | None = None


class PlaylistAddRequest(BaseModel):
    playlist_title: str = Field(min_length=2, max_length=150)
    description: str = Field(default="", max_length=5000)


class ChannelProfileRequest(BaseModel):
    description: str | None = Field(default=None, max_length=1000)
    keywords: str | None = Field(default=None, max_length=500)
