from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class ResearchRequest(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    objective: str = Field(min_length=5, max_length=3000)
    research_type: str = Field(default="market", max_length=60)
    run_now: bool = True


class ResearchProjectOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    title: str
    objective: str
    research_type: str
    status: str
    created_at: datetime
    updated_at: datetime


class ResearchReportOut(ORMModel):
    id: uuid.UUID
    project_id: uuid.UUID
    business_id: uuid.UUID
    title: str
    executive_summary: str
    methodology: str
    findings: list
    sources: list
    assumptions: list
    confidence: str
    verified_facts_count: int
    status: str
    created_at: datetime


class TrendCreate(BaseModel):
    name: str = Field(min_length=2, max_length=300)
    description: str = Field(default="", max_length=5000)
    source: str = Field(default="", max_length=300)
    source_url: str = Field(default="", max_length=1000)
    region: str = Field(default="global", max_length=100)
    growth_signal: str = Field(default="", max_length=100)
    confidence: str = Field(default="low", max_length=20)
    verified: bool = False


class TrendOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    description: str
    source: str
    source_url: str
    region: str
    growth_signal: str
    confidence: str
    verified: bool
    captured_at: datetime


class CompetitorCreate(BaseModel):
    name: str = Field(min_length=2, max_length=300)
    platform: str = Field(default="youtube", max_length=60)
    url: str = Field(default="", max_length=1000)
    followers_estimate: int | None = Field(default=None, ge=0)
    content_summary: str = Field(default="", max_length=5000)
    strengths: list[str] = Field(default_factory=list)
    weaknesses: list[str] = Field(default_factory=list)
    source: str = Field(default="", max_length=300)
    verified: bool = False


class CompetitorOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    platform: str
    url: str
    followers_estimate: int | None
    content_summary: str
    strengths: list
    weaknesses: list
    source: str
    verified: bool
    created_at: datetime


class KeywordCreate(BaseModel):
    keyword: str = Field(min_length=1, max_length=300)
    platform: str = Field(default="youtube", max_length=60)
    search_volume: int | None = Field(default=None, ge=0)
    competition: str = Field(default="unknown", max_length=40)
    difficulty: int | None = Field(default=None, ge=0, le=100)
    intent: str = Field(default="informational", max_length=100)
    source: str = Field(default="", max_length=300)
    verified: bool = False


class KeywordOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID
    keyword: str
    platform: str
    search_volume: int | None
    competition: str
    difficulty: int | None
    intent: str
    source: str
    verified: bool
    created_at: datetime


class OpportunityCreate(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    niche: str = Field(default="", max_length=200)
    description: str = Field(default="", max_length=10000)
    market_size_note: str = Field(default="", max_length=1000)
    competition_level: str = Field(default="unknown", max_length=40)
    monetization_paths: list[str] = Field(default_factory=list)
    estimated_effort: str = Field(default="medium", max_length=40)
    risk_level: str = Field(default="medium", max_length=40)
    score: Decimal | None = Field(default=None, ge=0, le=100)
    rationale: str = Field(default="", max_length=10000)
    assumptions: list[str] = Field(default_factory=list)


class OpportunityOut(ORMModel):
    id: uuid.UUID
    business_id: uuid.UUID | None
    title: str
    niche: str
    description: str
    market_size_note: str
    competition_level: str
    monetization_paths: list
    estimated_effort: str
    risk_level: str
    score: Decimal | None
    rationale: str
    assumptions: list
    status: str
    created_at: datetime
