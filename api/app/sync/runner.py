from __future__ import annotations

import logging
import uuid
from datetime import timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.cache import HttpCacheStore
from app.core.config import settings
from app.core.rate_limit import HostLimiter, TokenBucket
from app.core.time import utcnow
from app.enrichment.contacts import extract_published_contacts
from app.enrichment.service import store_published_contacts
from app.jobs.dedup import upsert_job
from app.jobs.freshness import handle_source_absence
from app.models import CompanyLead, Source, SyncRun
from app.sources.base import BudgetGate, RateLimitedHttpClient, SyncContext
from app.sources.registry import get_connector
from app.sync.queue import PRIORITY, enqueue_task

log = logging.getLogger("jobpilot.sync")

PAUSE_AFTER_FAILURES = 5


async def run_sync_source(
    sessionmaker: async_sessionmaker[AsyncSession],
    source_key: str,
    *,
    deadline_seconds: float,
    worker_run_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    test: bool = False,
) -> str:
    """Fetch -> normalize -> upsert one source. Returns 'succeeded' | 'partial'; raises on failure.

    Connectors never touch the DB; this runner owns persistence, freshness and follow-up tasks."""
    connector = get_connector(source_key)
    if connector is None:
        raise RuntimeError(f"unknown source {source_key}")

    async with sessionmaker() as session:
        source = await session.get(Source, source_key)
        if source is None:
            raise RuntimeError(f"source row {source_key} missing")
        reason = connector.disabled_reason()
        if reason and not (connector.key == "indeed_upload"):
            raise RuntimeError(f"source disabled: {reason}")
        connector.configure(source.config)
        cursor = dict(source.cursor or {})
        max_seconds = min(source.max_seconds_per_run, deadline_seconds)
        max_records = source.max_records_per_run
        if test:  # admin "test": 10 records / 20 s, normalize only, nothing persisted but the run row
            max_seconds, max_records, cursor = min(max_seconds, 20), 10, {}
        rate = source.rate_limit_per_min
        if not test:
            source.last_attempt_at = utcnow()
        run = SyncRun(source_key=source_key, worker_run_id=worker_run_id, task_id=task_id, status="running")
        session.add(run)
        await session.commit()
        run_id = run.id

    started = utcnow()
    deadline = started + timedelta(seconds=max_seconds)
    fetched = inserted = updated = 0
    seen: set = set()
    new_job_ids: list[uuid.UUID] = []
    hit_limit = False
    error: str | None = None

    async with httpx.AsyncClient(
        timeout=settings.HTTP_TIMEOUT_SECONDS,
        headers={"User-Agent": settings.HTTP_USER_AGENT, "Accept": "application/json, text/html;q=0.9, */*;q=0.5"},
        follow_redirects=True,
    ) as client:
        ctx = SyncContext(
            source_key=source_key,
            http=RateLimitedHttpClient(client, TokenBucket(rate), HostLimiter()),
            cache=HttpCacheStore(sessionmaker),
            budget=BudgetGate(sessionmaker),
            deadline=deadline,
            cursor=cursor,
            config=dict(connector.config),
            max_records=max_records,
        )
        try:
            async with sessionmaker() as session:
                async for raw in connector.fetch(ctx):
                    if ctx.expired() or fetched >= max_records:
                        hit_limit = True
                        break
                    fetched += 1
                    try:
                        norm = connector.normalize(raw)
                    except Exception as exc:  # one bad record never fails the run
                        log.warning("%s normalize failed: %s", source_key, exc)
                        continue
                    if test:
                        inserted += norm is not None
                        continue
                    if norm is None:
                        if raw.is_lead and (raw.company or raw.description):
                            session.add(
                                CompanyLead(
                                    company_name=raw.company,
                                    title=raw.title,
                                    url=raw.job_url,
                                    source=source_key,
                                    evidence=(raw.description or "")[:1000],
                                )
                            )
                        continue
                    outcome = await upsert_job(session, norm, source_key=source_key)
                    seen.add(outcome.job.id)
                    if source_key == "hn" and outcome.created:  # contacts the post itself publishes, nothing derived
                        await store_published_contacts(
                            session, outcome.company.id, extract_published_contacts(norm.description),
                            source="hn_post", source_url=norm.job_url,
                        )
                    if outcome.created:
                        inserted += 1
                    elif outcome.changed:
                        updated += 1
                    if outcome.created or outcome.changed:
                        new_job_ids.append(outcome.job.id)
                    if fetched % 100 == 0:
                        await session.commit()
                await session.commit()
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"[:2000]
            log.exception("sync %s failed", source_key)

    deactivated = 0
    async with sessionmaker() as session:
        source = await session.get(Source, source_key)
        run = await session.get(SyncRun, run_id)
        assert source is not None and run is not None
        if test:
            run.finished_at = utcnow()
            run.fetched, run.inserted = fetched, inserted  # inserted = records that normalized OK
            run.status = "failed" if error else "test_ok"
            run.error = error
            await session.commit()
            if error:
                raise RuntimeError(error)
            return "succeeded"
        if error is None:
            # A full sync = completed without hitting a limit, from an authoritative listing.
            if seen or fetched == 0:
                deactivated = await handle_source_absence(
                    session, source_key, seen, full_sync=connector.authoritative and not hit_limit, started_at=started
                )
            for job_id in new_job_ids:
                await enqueue_task(
                    session, "extract_requirements", {"job_id": str(job_id)},
                    priority=PRIORITY["extract_requirements"], idempotency_key=f"req:{job_id}",
                )
            source.cursor = ctx.cursor
            source.last_success_at = utcnow()
            source.last_count = fetched
            source.last_error = None
            source.consecutive_failures = 0
        else:
            source.last_error = error
            source.consecutive_failures = (source.consecutive_failures or 0) + 1
            if source.consecutive_failures >= PAUSE_AFTER_FAILURES:
                source.paused_reason = f"auto-paused after {source.consecutive_failures} consecutive failures"
        source.cache_hits += ctx.cache_hits
        source.cache_misses += ctx.cache_misses
        run.finished_at = utcnow()
        run.fetched, run.inserted, run.updated, run.deactivated = fetched, inserted, updated, deactivated
        run.status = "failed" if error else ("partial" if hit_limit else "succeeded")
        run.error = error
        await session.commit()

    if error:
        raise RuntimeError(error)
    return "partial" if hit_limit else "succeeded"
