from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import log_audit
from app.auth.deps import client_ip, get_admin_user
from app.core import budgets
from app.core.config import settings
from app.core.db import get_session
from app.core.time import utcnow
from app.discovery.github_dispatch import dispatch_worker
from app.models import Source, SyncRun, Task, User, WorkerRun
from app.schemas.admin import (
    AdminAlertsOut,
    AdminRunsOut,
    AdminSourceOut,
    AdminSourcePatch,
    AlertOut,
    BudgetOut,
    BudgetsOut,
    SourceTestOut,
    SyncRunOut,
    TaskOut,
    TasksOut,
    WorkerRunOut,
)
from app.sources.registry import get_connector
from app.sync.health import compute_sync_status, connector_status, ensure_sources
from app.sync.queue import PRIORITY, enqueue_task, requeue_task

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(get_admin_user)])
BUDGET_PROVIDERS = ["llm", "tavily", "firecrawl", "x", "github_dispatch"]
SECRET_HINTS = ("key", "token", "secret", "password")


def _mask(config: dict | None) -> dict | None:
    """Never echo secrets back to the browser, even to admins."""
    if not config:
        return config
    return {k: ("***" if any(h in k.lower() for h in SECRET_HINTS) and v else v) for k, v in config.items()}


def _source_out(s: Source) -> AdminSourceOut:
    connector = get_connector(s.key)
    missing, status = connector_status(s)
    return AdminSourceOut(
        key=s.key,
        display_name=getattr(connector, "display_name", s.key),
        enabled=s.enabled,
        requires=list(getattr(connector, "requires", [])),
        missing_keys=missing,
        status=status,
        interval_minutes=s.interval_minutes,
        rate_limit_per_min=s.rate_limit_per_min,
        max_seconds_per_run=s.max_seconds_per_run,
        max_records_per_run=s.max_records_per_run,
        last_attempt_at=s.last_attempt_at,
        last_success_at=s.last_success_at,
        last_count=s.last_count,
        last_error=s.last_error,
        consecutive_failures=s.consecutive_failures,
        paused_reason=s.paused_reason,
        config=_mask(s.config),
        cache_hits=s.cache_hits,
        cache_misses=s.cache_misses,
    )


async def _source_or_404(session: AsyncSession, key: str) -> Source:
    await ensure_sources(session)
    row = await session.get(Source, key)
    if row is None:
        raise HTTPException(404, "Unknown source")
    return row


@router.get("/sources", response_model=list[AdminSourceOut])
async def list_sources(session: AsyncSession = Depends(get_session)):
    await ensure_sources(session)
    await session.commit()
    rows = (await session.execute(select(Source).order_by(Source.key))).scalars().all()
    return [_source_out(s) for s in rows]


@router.patch("/sources/{key}", response_model=AdminSourceOut)
async def patch_source(
    key: str,
    body: AdminSourcePatch,
    request: Request,
    admin: User = Depends(get_admin_user),
    session: AsyncSession = Depends(get_session),
):
    row = await _source_or_404(session, key)
    data = body.model_dump(exclude_unset=True)
    if "paused_reason" in data:
        row.paused_reason = data.pop("paused_reason") or None
        if row.paused_reason is None:  # un-pausing resets the auto-pause counter
            row.consecutive_failures = 0
    for field, value in data.items():
        setattr(row, field, value)
    await log_audit(session, "admin.source_patched", user_id=admin.id, target=key,
                    meta={k: ("***" if k == "config" else v) for k, v in body.model_dump(exclude_unset=True).items()},
                    ip=client_ip(request))
    await session.commit()
    return _source_out(row)


async def _enqueue_source(session: AsyncSession, key: str, *, test: bool) -> SourceTestOut:
    row = await _source_or_404(session, key)
    connector = get_connector(key)
    if connector is None or connector.disabled_reason() and key != "indeed_upload":
        raise HTTPException(409, f"Source cannot run: {connector.disabled_reason() if connector else 'unknown'}")
    window = int(utcnow().timestamp() // 60)  # at most one queued request per minute per source
    payload = {"source": row.key, "test": True} if test else {"source": row.key, "admin": True}
    task = await enqueue_task(
        session, "sync_source", payload,
        priority=PRIORITY["sync_source_test" if test else "sync_source_discovery"],
        idempotency_key=f"admin-{'test' if test else 'run'}:{key}:{window}",
        max_attempts=1 if test else None,
    )
    if task is None:
        await session.commit()
        return SourceTestOut(queued=False, dispatch_status="already_queued")
    result = await dispatch_worker(session, trigger="dispatch", max_seconds=300)
    await session.commit()
    return SourceTestOut(queued=True, task_id=task.id, dispatch_status=result.status)


@router.post("/sources/{key}/test", response_model=SourceTestOut)
async def test_source(key: str, session: AsyncSession = Depends(get_session)):
    """Runs the connector in the worker (never in the api): 10 records / 20 s, nothing persisted."""
    return await _enqueue_source(session, key, test=True)


@router.post("/sources/{key}/run", response_model=SourceTestOut)
async def run_source(key: str, session: AsyncSession = Depends(get_session)):
    return await _enqueue_source(session, key, test=False)


@router.get("/sync-runs", response_model=list[SyncRunOut])
async def sync_runs(source: str | None = None, limit: int = Query(50, ge=1, le=200), session: AsyncSession = Depends(get_session)):
    stmt = select(SyncRun).order_by(SyncRun.started_at.desc()).limit(limit)
    if source:
        stmt = stmt.where(SyncRun.source_key == source)
    return (await session.execute(stmt)).scalars().all()


@router.get("/worker-runs", response_model=list[WorkerRunOut])
async def worker_runs(limit: int = Query(30, ge=1, le=200), session: AsyncSession = Depends(get_session)):
    return (await session.execute(select(WorkerRun).order_by(WorkerRun.started_at.desc()).limit(limit))).scalars().all()


@router.get("/runs", response_model=AdminRunsOut)
async def runs(session: AsyncSession = Depends(get_session)):
    return AdminRunsOut(
        worker_runs=await worker_runs(30, session),
        sync_runs=await sync_runs(None, 50, session),
    )


@router.get("/tasks", response_model=TasksOut)
async def tasks(
    status: str = Query("dead", pattern="^(pending|running|succeeded|partial|failed|dead)$"),
    limit: int = Query(100, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
):
    rows = (
        await session.execute(select(Task).where(Task.status == status).order_by(Task.created_at.desc()).limit(limit))
    ).scalars().all()
    return TasksOut(tasks=[TaskOut.model_validate(t) for t in rows])


@router.post("/tasks/{task_id}/requeue", response_model=TaskOut)
async def requeue(
    task_id: uuid.UUID,
    request: Request,
    admin: User = Depends(get_admin_user),
    session: AsyncSession = Depends(get_session),
):
    task = await session.get(Task, task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    if task.status not in ("dead", "failed"):
        raise HTTPException(409, f"Only dead or failed tasks can be requeued (this one is {task.status})")
    await requeue_task(session, task)
    await log_audit(session, "admin.task_requeued", user_id=admin.id, target=str(task_id), ip=client_ip(request))
    await session.commit()
    return TaskOut.model_validate(task)


@router.get("/budgets", response_model=BudgetsOut)
async def get_budgets(session: AsyncSession = Depends(get_session)):
    out = []
    for provider in BUDGET_PROVIDERS:
        limits = budgets.limits_for(provider)
        totals = await budgets.usage_totals(session, provider)
        exhausted = any(
            (limits.get(lk) is not None and totals[tk] >= limits[lk])
            for lk, tk in (("daily_calls", "today_calls"), ("daily_units", "today_units"), ("monthly_calls", "month_calls"))
        )
        out.append(BudgetOut(provider=provider, limits=limits, exhausted=exhausted, **totals))
    return BudgetsOut(budgets=out)


@router.get("/alerts", response_model=AdminAlertsOut)
async def alerts(session: AsyncSession = Depends(get_session)):
    status = await compute_sync_status(session)
    items: list[AlertOut] = []
    if status.overdue:
        items.append(AlertOut(level="error", code="sync_overdue", message=status.message or "Sync is overdue",
                              meta={"overdue_hours": status.overdue_hours}))
    elif status.last_run_status == "failed":
        items.append(AlertOut(level="error", code="last_run_failed", message="The last worker run failed"))
    dead = (await session.execute(select(func.count()).select_from(Task).where(Task.status == "dead"))).scalar_one()
    if dead:
        items.append(AlertOut(level="warning", code="dead_tasks", message=f"{dead} dead task(s) need attention", meta={"count": dead}))
    for s in (await session.execute(select(Source).where(Source.paused_reason.is_not(None)))).scalars():
        items.append(AlertOut(level="warning", code="source_paused", message=f"{s.key} is paused: {s.paused_reason}", meta={"source": s.key}))
    for b in (await get_budgets(session)).budgets:
        if b.exhausted:
            items.append(AlertOut(level="warning", code="budget_exhausted", message=f"{b.provider} budget exhausted", meta={"provider": b.provider}))
    size_mb = None
    try:
        size_mb = round((await session.execute(text("SELECT pg_database_size(current_database())"))).scalar_one() / 1_048_576, 1)
        if size_mb > settings.DB_SIZE_ALERT_MB:
            items.append(AlertOut(level="warning", code="db_size", message=f"Database is {size_mb} MB (alert at {settings.DB_SIZE_ALERT_MB} MB)",
                                  meta={"size_mb": size_mb}))
    except Exception:  # size is informational; never fail the alerts page on it
        pass
    return AdminAlertsOut(alerts=items, sync_overdue=status.overdue, db_size_mb=size_mb)
