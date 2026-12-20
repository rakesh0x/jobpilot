from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class AdminSourceOut(BaseModel):
    key: str
    display_name: str = ""
    enabled: bool
    requires: list[str] = Field(default_factory=list)
    missing_keys: list[str] = Field(default_factory=list)
    status: str = "ok"
    interval_minutes: int
    rate_limit_per_min: int
    max_seconds_per_run: int
    max_records_per_run: int
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    last_count: int | None = None
    last_error: str | None = None
    consecutive_failures: int = 0
    paused_reason: str | None = None
    config: dict[str, Any] | None = None
    cache_hits: int = 0
    cache_misses: int = 0


class AdminSourcePatch(BaseModel):
    enabled: bool | None = None
    interval_minutes: int | None = Field(default=None, ge=5, le=10_080)
    rate_limit_per_min: int | None = Field(default=None, ge=1, le=1000)
    max_seconds_per_run: int | None = Field(default=None, ge=5, le=3600)
    max_records_per_run: int | None = Field(default=None, ge=1, le=50_000)
    config: dict[str, Any] | None = None
    paused_reason: str | None = None


class WorkerRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    trigger: str
    gh_run_id: str | None = None
    gh_run_url: str | None = None
    started_at: datetime
    finished_at: datetime | None = None
    status: str
    exit_reason: str | None = None
    tasks_claimed: int = 0
    tasks_succeeded: int = 0
    tasks_failed: int = 0
    log_excerpt: str | None = None


class SyncRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    source_key: str
    worker_run_id: uuid.UUID | None = None
    task_id: uuid.UUID | None = None
    started_at: datetime
    finished_at: datetime | None = None
    status: str
    fetched: int = 0
    inserted: int = 0
    updated: int = 0
    deactivated: int = 0
    error: str | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    kind: str
    payload: dict[str, Any] | None = None
    priority: int = 50
    status: str
    attempts: int = 0
    max_attempts: int = 3
    last_error: str | None = None
    created_at: datetime
    finished_at: datetime | None = None


class BudgetOut(BaseModel):
    provider: str
    limits: dict[str, int]
    today_calls: int = 0
    today_units: int = 0
    month_calls: int = 0
    month_units: int = 0
    exhausted: bool = False


class AlertOut(BaseModel):
    level: str
    code: str
    message: str
    meta: dict[str, Any] | None = None


class AdminAlertsOut(BaseModel):
    alerts: list[AlertOut]
    sync_overdue: bool = False
    db_size_mb: float | None = None


class AdminRunsOut(BaseModel):
    worker_runs: list[WorkerRunOut]
    sync_runs: list[SyncRunOut]


class TasksOut(BaseModel):
    tasks: list[TaskOut]


class BudgetsOut(BaseModel):
    budgets: list[BudgetOut]


class SourceTestOut(BaseModel):
    queued: bool
    task_id: uuid.UUID | None = None
    dispatch_status: str | None = None
