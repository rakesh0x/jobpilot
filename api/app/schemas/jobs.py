from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class CompanyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    website: str | None = None
    domain: str | None = None
    domain_verified: bool = False
    description: str | None = None
    size_range: str | None = None
    founded_year: int | None = None
    yc_batch: str | None = None
    is_agency: bool = False


class CompanyMini(BaseModel):
    id: uuid.UUID | None = None
    name: str
    domain: str | None = None
    website: str | None = None
    is_agency: bool = False
    size_range: str | None = None


class MatchOut(BaseModel):
    score: int
    components: dict[str, Any] | None = None
    explanation: dict[str, Any] | None = None
    excluded: bool = False
    computed_at: datetime | None = None
    profile_version: int = 1


class JobSourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    source: str
    source_url: str | None = None
    source_job_id: str | None = None
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None


class UserJobStateOut(BaseModel):
    saved: bool = False
    hidden: bool = False
    hidden_reasons: list[str] = Field(default_factory=list)
    seen_at: datetime | None = None


class FreshnessOut(BaseModel):
    posted_at: datetime | None = None
    first_discovered_at: datetime | None = None
    last_seen_at: datetime | None = None
    last_verified_at: datetime | None = None
    closes_at: datetime | None = None
    expired_at: datetime | None = None
    expiry_reason: str | None = None
    is_stale: bool = False


class JobCardOut(BaseModel):
    id: uuid.UUID
    title: str
    company: CompanyMini | None = None
    location: str | None = None
    locations: list[str] = Field(default_factory=list)
    remote_type: str | None = None
    employment_type: str | None = None
    experience_level: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    source: str
    posted_at: datetime | None = None
    first_discovered_at: datetime | None = None
    last_verified_at: datetime | None = None
    is_active: bool = True
    is_stale: bool = False
    hiring_confidence: int = 50
    confidence_band: str = "Medium"
    job_url: str | None = None
    apply_url: str | None = None
    skills: list[str] = Field(default_factory=list)
    snippet: str | None = None
    match: MatchOut | None = None
    saved: bool = False
    hidden: bool = False
    hidden_reasons: list[str] = Field(default_factory=list)
    application_id: uuid.UUID | None = None
    application_status: str | None = None


class FeedOut(BaseModel):
    items: list[JobCardOut]
    next_cursor: str | None = None


class JobDetailOut(JobCardOut):
    description_html: str | None = None
    description: str | None = None
    requirements: dict[str, Any] | None = None
    company_detail: CompanyOut | None = None
    sources: list[JobSourceOut] = Field(default_factory=list)
    freshness: FreshnessOut | None = None
    user_state: UserJobStateOut = Field(default_factory=UserJobStateOut)
    contacts: list[dict[str, Any]] = Field(default_factory=list)


class FeedbackIn(BaseModel):
    rating: str = Field(pattern="^(relevant|not_relevant)$")
    reasons: list[str] = Field(default_factory=list, max_length=10)
    note: str | None = Field(default=None, max_length=2000)


class FeedbackOut(BaseModel):
    feedback_id: uuid.UUID
    rating: str
    suggestions: list[dict[str, Any]] = Field(default_factory=list)
    rematch_inline: int = 0


class HideIn(BaseModel):
    reasons: list[str] = Field(default_factory=list, max_length=10)


class SaveOut(BaseModel):
    job_id: uuid.UUID
    saved: bool
    hidden: bool
    hidden_reasons: list[str] = Field(default_factory=list)


class FeedbackSuggestion(BaseModel):
    kind: str
    label: str
    changes: dict[str, Any]
