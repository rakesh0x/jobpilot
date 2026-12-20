from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.jobs import JobCardOut

ApplicationStatus = Literal[
    "interested",
    "saved",
    "preparing",
    "applied",
    "assessment",
    "interview",
    "offer",
    "rejected",
    "withdrawn",
]


class ApplicationCreate(BaseModel):
    job_id: uuid.UUID
    status: ApplicationStatus = "interested"


class ApplicationUpdate(BaseModel):
    status: ApplicationStatus | None = None
    notes: str | None = Field(default=None, max_length=20_000)
    applied_at: datetime | None = None
    next_follow_up_at: datetime | None = None


class MaterialOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    kind: str
    content_md: str
    version: int
    created_at: datetime


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    from_status: str | None = None
    to_status: str | None = None
    note: str | None = None
    created_at: datetime


class ApplicationOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    status: str
    applied_at: datetime | None = None
    next_follow_up_at: datetime | None = None
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
    job: JobCardOut | None = None
    materials: list[MaterialOut] = Field(default_factory=list)


class MaterialSaveIn(BaseModel):
    content_md: str = Field(min_length=1, max_length=100_000)


class MaterialGenerateOut(BaseModel):
    application_id: uuid.UUID
    kind: str
    content_md: str
    version: int
    flagged: list[dict] = Field(default_factory=list)


class ApplyLinkOpenedOut(BaseModel):
    application_id: uuid.UUID
    status: str
    event_id: uuid.UUID


class FactFlag(BaseModel):
    term: str
    kind: str
    message: str
