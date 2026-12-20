from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.schemas.discovery import DiscoveryOut, SyncStatusOut
from app.schemas.jobs import JobCardOut


class OverviewCounts(BaseModel):
    saved: int = 0
    applications: int = 0
    applied: int = 0
    interviews: int = 0
    offers: int = 0
    visible_matches: int = 0


class OverviewOut(BaseModel):
    counts: OverviewCounts
    application_counts: dict[str, int] = Field(default_factory=dict)
    recent_activity: list[dict[str, Any]] = Field(default_factory=list)
    follow_ups: list[dict[str, Any]] = Field(default_factory=list)
    discovery: DiscoveryOut | None = None
    sync: SyncStatusOut
    top_matches: list[JobCardOut] = Field(default_factory=list)
    profile_complete: bool = False
    next_run_hint: str | None = None
