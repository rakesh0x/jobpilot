from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class DiscoveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    status: str
    dispatch_status: str
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    summary: dict[str, Any] | None = None
    new_matches: int = 0
    delayed: bool = False
    next_run_hint: str | None = None
    message: str | None = None


class SourceHealthOut(BaseModel):
    key: str
    enabled: bool
    paused: bool = False
    paused_reason: str | None = None
    interval_minutes: int
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    last_count: int | None = None
    last_error: str | None = None
    consecutive_failures: int = 0
    status: str = "unknown"


class SyncStatusOut(BaseModel):
    sources: list[SourceHealthOut]
    last_successful_run_at: datetime | None = None
    last_run_status: str | None = None
    overdue: bool = False
    overdue_hours: float | None = None
    stale_alert_hours: int = 9
    last_sync_at: datetime | None = None
    degraded: bool = False
    message: str | None = None


class StartDiscoveryOut(BaseModel):
    request: DiscoveryOut
    sources_fresh: list[str] = Field(default_factory=list)
    sources_queued: list[str] = Field(default_factory=list)
