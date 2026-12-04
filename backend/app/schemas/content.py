from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class ProjectCreate(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    description: str = Field(default="", max_length=3000)
    content_type: str = Field(default="video_long", max_length=60)
    platforms: list[str] = Field(default_factory=lambda: ["youtube"])
    objective: str = Field(default="", max_length=500)
    target_audience: str = Field(default="", max_length=1000)
    brand_id: uuid.UUID | None = None
    scheduled_for: datetime | None = None


class ProjectUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    status: str | None = None
    platforms: list[str] | None = None
    scheduled_for: datetime | None = None


class ProjectOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    brand_id: uuid.UUID | None
    title: str
    description: str
    content_type: str
    platforms: list
    objective: str
    target_audience: str
    status: str
    scheduled_for: datetime | None
    created_at: datetime
    updated_at: datetime


class IdeaGenerateRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=300)
    platform: str = Field(default="youtube", max_length=60)
    count: int = Field(default=5, ge=1, le=20)
    objective: str = Field(default="", max_length=500)


class IdeaCreate(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    hook: str = Field(default="", max_length=1000)
    angle: str = Field(default="", max_length=2000)
    target_audience: str = Field(default="", max_length=1000)
    search_intent: str = Field(default="informational", max_length=100)
    outline: list[str] = Field(default_factory=list)
    effort_estimate: str = Field(default="medium", max_length=40)
    strategic_objective: str = Field(default="", max_length=500)
    monetization_relevance: str = Field(default="", max_length=500)


class IdeaOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    project_id: uuid.UUID | None
    title: str
    hook: str
    angle: str
    target_audience: str
    search_intent: str
    outline: list
    effort_estimate: str
    strategic_objective: str
    monetization_relevance: str
    status: str
    created_at: datetime


class ScriptGenerateRequest(BaseModel):
    language: str = Field(default="en", max_length=20)
    duration_minutes: int = Field(default=8, ge=1, le=60)
    tone: str = Field(default="", max_length=200)


class ScriptOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    business_id: uuid.UUID
    version: int
    language: str
    title: str
    hook: str
    body: str
    cta: str
    word_count: int
    fact_check_status: str
    created_at: datetime


class AssetOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    business_id: uuid.UUID
    asset_type: str
    name: str
    storage_url: str
    mime_type: str
    meta: dict
    status: str
    created_at: datetime


class ReviewOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    business_id: uuid.UUID
    reviewer_agent_id: uuid.UUID | None
    review_type: str
    status: str
    score: Decimal | None
    findings: list
    notes: str
    created_at: datetime


class PillarCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = Field(default="", max_length=2000)
    objective: str = Field(default="", max_length=500)
    weight: int = Field(default=1, ge=1, le=100)


class PillarOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    description: str
    objective: str
    weight: int
    created_at: datetime


class CalendarCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    month: str = Field(pattern=r"^\d{4}-\d{2}$")


class CalendarOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    month: str
    status: str
    created_at: datetime


class CalendarItemCreate(BaseModel):
    platform: str = Field(default="youtube", max_length=60)
    scheduled_date: date
    title: str = Field(min_length=2, max_length=300)
    content_idea_id: uuid.UUID | None = None
    content_project_id: uuid.UUID | None = None
    notes: str = Field(default="", max_length=1000)


class CalendarItemOut(ORMModel):
    id: uuid.UUID
    calendar_id: uuid.UUID
    business_id: uuid.UUID
    platform: str
    scheduled_date: date
    title: str
    content_idea_id: uuid.UUID | None
    content_project_id: uuid.UUID | None
    status: str
    notes: str


class CalendarGenerateRequest(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    platform: str = Field(default="youtube", max_length=60)
    posts_per_week: int = Field(default=3, ge=1, le=14)
    topics: list[str] = Field(default_factory=list)


class CalendarItemUpdate(BaseModel):
    status: str | None = None
    notes: str | None = Field(default=None, max_length=1000)
    scheduled_date: date | None = None


class ThumbnailRequest(BaseModel):
    prompt: str | None = Field(default=None, max_length=2000)


class VoiceoverRequest(BaseModel):
    text: str | None = Field(default=None, max_length=20000)


class RenderRequest(BaseModel):
    aspect_ratio: str = Field(default="16:9", pattern="^(16:9|9:16|1:1)$")


class RepurposeRequest(BaseModel):
    platforms: list[str] = Field(default_factory=lambda: ["youtube", "tiktok", "instagram"])


class MediaPipelineRequest(BaseModel):
    image_prompt: str | None = Field(default=None, max_length=2000)
    narration_text: str | None = Field(default=None, max_length=20000)
    aspect_ratio: str = Field(default="16:9", pattern="^(16:9|9:16|1:1)$")
    render_video: bool = False


class QARequest(BaseModel):
    review_types: list[str] = Field(default_factory=lambda: ["quality", "compliance"])
