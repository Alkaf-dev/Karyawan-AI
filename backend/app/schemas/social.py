from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class PlatformOut(ORMModel):
    id: uuid.UUID
    key: str
    name: str
    capabilities: dict
    docs_url: str
    status: str


class AccountCreate(BaseModel):
    platform_key: str = Field(min_length=2, max_length=40)
    account_name: str = Field(default="", max_length=200)


class AccountOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    platform_key: str
    account_name: str
    external_id: str
    status: str
    scopes: list
    followers: int
    token_expires_at: datetime | None
    last_synced_at: datetime | None
    meta: dict
    error_note: str
    created_at: datetime


class ConnectStartOut(BaseModel):
    authorization_url: str
    state: str
    platform: str


class PostCreate(BaseModel):
    title: str = Field(default="", max_length=300)
    caption: str = Field(min_length=1, max_length=10000)
    hashtags: list[str] = Field(default_factory=list)
    media_urls: list[str] = Field(default_factory=list)
    social_account_ids: list[uuid.UUID] = Field(default_factory=list)
    content_project_id: uuid.UUID | None = None
    scheduled_at: datetime | None = None


class PostOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    content_project_id: uuid.UUID | None
    title: str
    caption: str
    hashtags: list
    media_urls: list
    status: str
    scheduled_at: datetime | None
    created_at: datetime


class PostPlatformOut(ORMModel):
    id: uuid.UUID
    social_post_id: uuid.UUID
    social_account_id: uuid.UUID
    platform_key: str
    external_post_id: str
    status: str
    error: str
    published_at: datetime | None


class PublishRequest(BaseModel):
    social_post_id: uuid.UUID


class PublishOut(BaseModel):
    post_id: uuid.UUID
    status: str
    results: list[dict]


class AnalyticsOut(ORMModel):
    id: uuid.UUID
    social_account_id: uuid.UUID | None
    business_id: uuid.UUID
    platform_key: str
    period_date: datetime
    followers: int
    likes: int
    comments: int
    shares: int
    views: int
    captured_at: datetime
