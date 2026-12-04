from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, field_validator


class AutopilotRunRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=300)
    objective: str = Field(default="", max_length=500)
    target_audience: str = Field(default="", max_length=1000)
    platforms: list[str] = Field(default_factory=lambda: ["youtube"], min_length=1)
    content_type: str = Field(default="video_short", max_length=60)
    language: str = Field(default="en", max_length=20)
    duration_minutes: int = Field(default=1, ge=1, le=60)
    tone: str = Field(default="", max_length=200)
    aspect_ratio: str = Field(default="9:16", pattern="^(16:9|9:16|1:1)$")
    idea_count: int = Field(default=1, ge=1, le=10)
    idea_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    generate_seo: bool = True
    generate_thumbnail: bool = True
    generate_voiceover: bool = True
    render_video: bool = True
    media_prompt: str | None = Field(default=None, max_length=2000)
    repurpose: bool = True
    social_account_ids: list[uuid.UUID] = Field(default_factory=list)
    scheduled_at: datetime | None = None
    auto_publish: bool = False

    @field_validator("platforms")
    @classmethod
    def normalize_platforms(cls, value: list[str]) -> list[str]:
        seen: list[str] = []
        for item in value:
            key = item.strip().lower()
            if key and key not in seen:
                seen.append(key)
        if not seen:
            raise ValueError("At least one platform is required")
        return seen
