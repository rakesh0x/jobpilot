from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import uuid
from datetime import timedelta

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.core.db import dispose_engines, get_direct_sessionmaker, normalize_url
from app.core.time import utcnow
from app.models import DiscoveryRequest, SyncRun, Task, WorkerRun
from app.sync.handlers import HANDLERS
from app.sync.planner import plan_tasks
from app.sync.runner import run_sync_source

log = logging.getLogger("jobpilot.worker")

WORKER_LOCK_KEY = 726_001
BACKOFF_MINUTES = [2, 10]
CLAIM_SQL = text(
    """
    UPDATE tasks SET status='running', locked_by=:run, lease_until=now() + make_interval(secs => :lease),
                     attempts=attempts+1
    WHERE id = (
        SELECT id FROM tasks WHERE status='pending' AND run_at <= now()
        ORDER BY priority DESC, run_at LIMIT 1 FOR UPDATE SKIP LOCKED
    ) RETURNING id
    """
)


async def reclaim_expired(session: AsyncSession) -> int:
    """Tasks whose lease expired (a killed previous run) go back to pending; attempts already counted."""
    result = await session.execute(
        update(Task).where(Task.status == "running", Task.lease_until < utcnow()).values(status="pending", locked_by=None)
    )
    await session.execute(
        update(SyncRun)
        .where(SyncRun.status == "running", SyncRun.started_at < utcnow() - timedelta(seconds=settings.TASK_LEASE_SECONDS))
        .values(status="failed", finished_at=utcnow(), error="worker died before finishing")
    )
    await session.commit()
    return result.rowcount or 0


async def claim(session: AsyncSession, run_id: uuid.UUID) -> Task | None:
    row = (await session.execute(CLAIM_SQL, {"run": run_id, "lease": settings.TASK_LEASE_SECONDS})).first()
    await session.commit()
    return await session.get(Task, row[0]) if row else None


async def finish_task(session: AsyncSession, task_id: uuid.UUID, outcome: str, error: str | None = None) -> str:
    task = await session.get(Task, task_id)
    assert task is not None
    now = utcnow()
    task.last_error = error
    if outcome in ("succeeded", "partial"):
        task.status = outcome
        task.finished_at = now
    elif task.attempts >= task.max_attempts:
        task.status = "dead"
        task.finished_at = now
    else:
        task.status = "pending"
        idx = min(task.attempts - 1, len(BACKOFF_MINUTES) - 1)
        # 2 min, 10 min, then wait for the next scheduled run
        task.run_at = now + timedelta(minutes=BACKOFF_MINUTES[idx]) if task.attempts <= len(BACKOFF_MINUTES) else now + timedelta(hours=6)
        task.locked_by = None
        outcome = "failed"
    await session.commit()
    return outcome


async def execute(task: Task, run_id: uuid.UUID, deadline_seconds: float) -> str:
    sm = get_direct_sessionmaker()
    payload = task.payload or {}
    if task.kind == "sync_source":
        return await run_sync_source(
            sm, payload["source"], deadline_seconds=deadline_seconds, worker_run_id=run_id, task_id=task.id,
            test=bool(payload.get("test")),
        )
    handler = HANDLERS.get(task.kind)
    if handler is None:
        raise RuntimeError(f"unknown task kind {task.kind}")
    async with sm() as session:
        return await handler(session, payload)


async def worker_loop(run_id: uuid.UUID, budget_seconds: int, concurrency: int, stats: dict) -> str:
    sm = get_direct_sessionmaker()
    started = utcnow()
    end = started + timedelta(seconds=budget_seconds)
    margin = settings.WORKER_TASK_SAFETY_MARGIN_SECONDS
    exit_reason = "queue_empty"

    async def lane() -> None:
        nonlocal exit_reason
        while True:
            remaining = (end - utcnow()).total_seconds()
            if remaining < margin:
                exit_reason = "time_budget"
                return
            async with sm() as session:
                task = await claim(session, run_id)
            if task is None:
                return
            stats["claimed"] += 1
            error = None
            try:
                outcome = await asyncio.wait_for(execute(task, run_id, remaining - 5), timeout=remaining)
            except Exception as exc:  # isolation: a failing task never affects others
                outcome, error = "failed", f"{type(exc).__name__}: {exc}"[:2000]
                log.warning("task %s %s failed: %s", task.kind, task.id, error)
            async with sm() as session:
                final = await finish_task(session, task.id, outcome, error)
            stats["succeeded" if final in ("succeeded", "partial") else "failed"] += 1

    await asyncio.gather(*(lane() for _ in range(concurrency)))
    return exit_reason


async def refresh_discovery_requests() -> None:
    from app.discovery.service import serialize_discovery

    async with get_direct_sessionmaker()() as session:
        open_reqs = (
            await session.execute(select(DiscoveryRequest).where(DiscoveryRequest.status.in_(["queued", "running"])))
        ).scalars().all()
        for req in open_reqs:
            await serialize_discovery(session, req, persist=True)
        await session.commit()


async def _lock_heartbeat(conn) -> None:
    # Cloud NATs drop idle TCP flows after a few minutes; the lock connection is otherwise idle for the whole run.
    while True:
        await asyncio.sleep(60)
        try:
            await conn.execute(text("SELECT 1"))
        except Exception:
            log.warning("lock heartbeat failed; lock will be released by the server")
            return


async def _release_lock(conn) -> None:
    try:
        await conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": WORKER_LOCK_KEY})
    except Exception:
        log.warning("advisory unlock skipped (connection gone; the server already released the lock)")


async def run_once(trigger: str, max_seconds: int) -> int:
    sm = get_direct_sessionmaker()
    # The advisory lock lives on its own unpooled connection so it never competes with task sessions.
    lock_url, lock_tls = normalize_url(settings.DATABASE_URL_DIRECT)
    lock_engine = create_async_engine(lock_url, poolclass=NullPool, connect_args={"ssl": True} if lock_tls else {})
    try:
        async with lock_engine.connect() as lock_conn:
            got = (await lock_conn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": WORKER_LOCK_KEY})).scalar()
            gh_run = os.environ.get("GITHUB_RUN_ID")
            gh_url = (
                f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{os.environ.get('GITHUB_REPOSITORY')}/actions/runs/{gh_run}"
                if gh_run and os.environ.get("GITHUB_REPOSITORY")
                else None
            )
            async with sm() as session:
                run = WorkerRun(trigger=trigger, gh_run_id=gh_run, gh_run_url=gh_url, status="running" if got else "skipped_locked")
                if not got:
                    run.finished_at = utcnow()
                    run.exit_reason = "locked"
                session.add(run)
                await session.commit()
                run_id = run.id
            if not got:
                log.info("another worker holds the lock; exiting")
                return 0
            from app.migrate import schema_is_current

            if not await schema_is_current():
                log.error("schema is behind migrations; refusing to run (exit 2)")
                async with sm() as session:
                    row = await session.get(WorkerRun, run_id)
                    row.status, row.exit_reason, row.finished_at = "failed", "schema_mismatch", utcnow()
                    await session.commit()
                await _release_lock(lock_conn)
                return 2
            stats = {"claimed": 0, "succeeded": 0, "failed": 0}
            reason, status = "queue_empty", "succeeded"
            heartbeat = asyncio.create_task(_lock_heartbeat(lock_conn))
            try:
                async with sm() as session:
                    await reclaim_expired(session)
                    planned = await plan_tasks(session)
                    log.info("planned %s", planned)
                # Each lane holds one DB connection while a sync runs; keep one free for short queries.
                lanes = max(1, min(settings.WORKER_CONCURRENCY, settings.WORKER_DB_POOL_SIZE - 1))
                reason = await worker_loop(run_id, max_seconds, lanes, stats)
                await refresh_discovery_requests()
                status = "partial" if stats["failed"] else "succeeded"
            except Exception:
                log.exception("worker crashed")
                status, reason = "failed", "crash"
                raise
            finally:
                heartbeat.cancel()
                await asyncio.gather(heartbeat, return_exceptions=True)
                async with sm() as session:
                    row = await session.get(WorkerRun, run_id)
                    if row:
                        row.finished_at = utcnow()
                        row.status, row.exit_reason = status, reason
                        row.tasks_claimed, row.tasks_succeeded, row.tasks_failed = (
                            stats["claimed"], stats["succeeded"], stats["failed"],
                        )
                        await session.commit()
                await _release_lock(lock_conn)
        return 0
    except Exception:
        log.exception("worker infrastructure failure")
        return 1
    finally:
        await lock_engine.dispose()
        await dispose_engines()


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m app.worker")
    parser.add_argument("--once", action="store_true", help="drain the queue once, then exit (required)")
    parser.add_argument("--max-seconds", type=int, default=settings.WORKER_MAX_SECONDS)
    parser.add_argument("--trigger", default="manual", choices=["schedule", "dispatch", "manual", "local"])
    args = parser.parse_args()
    if not args.once:
        parser.error("--once is required (the worker is bounded and on-demand)")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    sys.exit(asyncio.run(run_once(args.trigger, args.max_seconds)))


if __name__ == "__main__":
    main()
