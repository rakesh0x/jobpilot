from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import ensure_utc, utcnow
from app.discovery.github_dispatch import dispatch_worker
from app.models import DiscoveryRequest, Match, Source, SyncRun, Task
from app.schemas.discovery import DiscoveryOut, StartDiscoveryOut
from app.sources.registry import get_connector
from app.sync.queue import PRIORITY, enqueue_task

TERMINAL = {"succeeded", "partial", "failed", "dead"}
FRESH_WINDOW_MINUTES = 30
DELAY_WINDOW_HOURS = 12


def next_scheduled_run(now: datetime | None = None) -> datetime:
    now = ensure_utc(now) or utcnow()
    for hour in (0, 6, 12, 18):
        candidate = now.replace(hour=hour, minute=17, second=0, microsecond=0)
        if candidate > now:
            return candidate
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=17, second=0, microsecond=0)
    return tomorrow


def _next_run_hint(now: datetime | None = None) -> str:
    nxt = next_scheduled_run(now)
    return f"Next scheduled run ≈ {nxt.strftime('%H:%M')} UTC"


async def _sync_overdue(session: AsyncSession) -> bool:
    from app.sync.health import compute_sync_status

    status = await compute_sync_status(session)
    return status.overdue


def derive_status(tasks: list[Task]) -> str:
    sync_tasks = [t for t in tasks if t.kind == "sync_source"]
    rematch_tasks = [t for t in tasks if t.kind == "rematch_user"]
    relevant = sync_tasks + rematch_tasks
    if not relevant:
        return "queued"
    if any(t.status == "running" for t in relevant):
        return "running"
    if all(t.status in TERMINAL for t in relevant):
        if sync_tasks and all(t.status in {"failed", "dead"} for t in sync_tasks):
            return "failed"
        if all(t.status == "succeeded" for t in relevant):
            return "completed"
        return "partially_completed"
    if any(t.status in TERMINAL or (t.attempts or 0) > 0 for t in relevant):
        return "running"
    return "queued"


async def _build_summary(
    session: AsyncSession, tasks: list[Task]
) -> tuple[dict[str, Any], int]:
    sync_tasks = [t for t in tasks if t.kind == "sync_source"]
    task_ids = [t.id for t in sync_tasks]
    runs_by_task: dict[uuid.UUID, SyncRun] = {}
    if task_ids:
        runs = (
            await session.execute(select(SyncRun).where(SyncRun.task_id.in_(task_ids)))
        ).scalars().all()
        for run in runs:
            if run.task_id:
                runs_by_task[run.task_id] = run
    summary: dict[str, Any] = {"sources": {}}
    for t in sync_tasks:
        key = (t.payload or {}).get("source") or (t.payload or {}).get("key") or "unknown"
        run = runs_by_task.get(t.id)
        if run is not None:
            summary["sources"][key] = {
                "status": run.status,
                "fetched": run.fetched,
                "inserted": run.inserted,
                "updated": run.updated,
                "deactivated": run.deactivated,
                "error": run.error,
            }
        else:
            summary["sources"][key] = {
                "status": t.status,
                "fetched": 0,
                "inserted": 0,
                "updated": 0,
                "deactivated": 0,
                "error": t.last_error,
            }
    return summary, 0


async def serialize_discovery(
    session: AsyncSession, req: DiscoveryRequest, *, persist: bool = False
) -> DiscoveryOut:
    tasks = (
        await session.execute(
            select(Task).where(Task.discovery_request_id == req.id).order_by(Task.created_at)
        )
    ).scalars().all()
    status = derive_status(tasks)
    now = utcnow()
    started_at = req.started_at
    if started_at is None and any((t.attempts or 0) > 0 or t.status in TERMINAL for t in tasks):
        started_at = min((t.created_at for t in tasks if (t.attempts or 0) > 0), default=None)
    finished_at = req.finished_at
    if status in {"completed", "partially_completed", "failed"}:
        if finished_at is None:
            finished_at = max((t.finished_at for t in tasks if t.finished_at), default=now)
    summary, _ = await _build_summary(session, tasks) if tasks else (req.summary or {"sources": {}}, 0)
    created = ensure_utc(req.created_at) or now
    delayed = status == "queued" and (now - created) > timedelta(hours=DELAY_WINDOW_HOURS)
    overdue = await _sync_overdue(session) if status in {"queued", "running"} else False
    next_hint = None
    message = None
    if status == "queued":
        if delayed:
            reason = "sync overdue" if overdue else "waiting for the next scheduled run"
            message = f"Delayed — {reason}"
        elif req.dispatch_status == "dispatched":
            next_hint = "Starting shortly"
            message = "Starting shortly"
        else:
            next_hint = _next_run_hint(now)
            message = next_hint
    elif status == "running":
        message = "Scanning sources for new jobs…"
    elif status == "completed":
        message = "Discovery complete"
    elif status == "partially_completed":
        message = "Discovery finished with some sources failing"
    elif status == "failed":
        message = "Discovery failed for all sources"

    new_matches = req.new_matches or 0
    if status in {"completed", "partially_completed"}:
        new_matches = int(
            (
                await session.execute(
                    select(func.count())
                    .select_from(Match)
                    .where(
                        Match.user_id == req.user_id,
                        Match.computed_at >= req.created_at,
                        Match.excluded.is_(False),
                    )
                )
            ).scalar_one()
        )

    out = DiscoveryOut(
        id=req.id,
        status=status,
        dispatch_status=req.dispatch_status,
        created_at=req.created_at,
        started_at=started_at,
        finished_at=finished_at,
        summary=summary,
        new_matches=new_matches,
        delayed=delayed,
        next_run_hint=next_hint,
        message=message,
    )
    if persist:
        req.status = status
        if started_at and req.started_at is None:
            req.started_at = started_at
        if finished_at and req.finished_at is None:
            req.finished_at = finished_at
        req.summary = summary
        req.new_matches = new_matches
    return out


async def start_discovery(session: AsyncSession, user_id: uuid.UUID) -> StartDiscoveryOut:
    from app.sync.health import ensure_sources

    await ensure_sources(session)
    now = utcnow()
    window = int(now.timestamp() // (FRESH_WINDOW_MINUTES * 60))
    sources = (await session.execute(select(Source).order_by(Source.key))).scalars().all()

    req = DiscoveryRequest(user_id=user_id, status="queued", dispatch_status="not_configured")
    session.add(req)
    await session.flush()

    fresh: list[str] = []
    queued: list[str] = []
    skipped_missing: list[str] = []
    for source in sources:
        connector = get_connector(source.key)
        if not source.enabled or source.paused_reason:
            continue
        if connector is None or connector.disabled_reason() is not None or connector.missing_keys():
            skipped_missing.append(source.key)
            continue
        last_success = ensure_utc(source.last_success_at)
        if last_success is not None and (now - last_success) < timedelta(minutes=FRESH_WINDOW_MINUTES):
            fresh.append(source.key)
            continue
        task = await enqueue_task(
            session,
            "sync_source",
            {"source": source.key, "discovery": True},
            priority=PRIORITY["sync_source_discovery"],
            idempotency_key=f"discover:{source.key}:{window}",
            discovery_request_id=req.id,
        )
        if task is not None:
            queued.append(source.key)
        else:
            fresh.append(source.key)

    rematch = await enqueue_task(
        session,
        "rematch_user",
        {"user_id": str(user_id)},
        priority=PRIORITY["rematch_user"],
        idempotency_key=f"discover-rematch:{user_id}:{window}",
        discovery_request_id=req.id,
    )

    if queued:
        result = await dispatch_worker(session, trigger="dispatch", max_seconds=300)
        req.dispatch_status = result.status
    else:
        req.dispatch_status = "not_configured"
        if rematch is None:
            # Everything was already fresh and no rematch needed: complete immediately.
            req.status = "completed"
            req.finished_at = now
            req.summary = {
                "sources": {k: {"status": "fresh"} for k in fresh},
                "note": "All sources were freshly synced; no new run required.",
            }
    req.summary = {
        **(req.summary or {}),
        "skipped_missing_keys": skipped_missing,
        "fresh": fresh,
    }
    await session.commit()
    out = await serialize_discovery(session, req, persist=False)
    await session.commit()
    return StartDiscoveryOut(request=out, sources_fresh=fresh, sources_queued=queued)


async def latest_for_user(session: AsyncSession, user_id: uuid.UUID) -> DiscoveryOut | None:
    req = (
        await session.execute(
            select(DiscoveryRequest)
            .where(DiscoveryRequest.user_id == user_id)
            .order_by(DiscoveryRequest.created_at.desc())
            .limit(1)
        )
    ).scalars().first()
    if req is None:
        return None
    out = await serialize_discovery(session, req, persist=True)
    await session.commit()
    return out


async def get_for_user(
    session: AsyncSession, user_id: uuid.UUID, request_id: uuid.UUID
) -> DiscoveryOut | None:
    req = await session.get(DiscoveryRequest, request_id)
    if req is None or req.user_id != user_id:
        return None
    out = await serialize_discovery(session, req, persist=True)
    await session.commit()
    return out

