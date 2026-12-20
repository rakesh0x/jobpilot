from __future__ import annotations

from datetime import timedelta

from sqlalchemy import String, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.time import ensure_utc, utcnow
from app.models import Company, Job, Source, Task
from app.sources.registry import get_connector
from app.sync.health import ensure_sources
from app.sync.queue import PRIORITY, enqueue_task

ENRICH_PER_RUN = 25


async def plan_tasks(session: AsyncSession) -> dict[str, int]:
    """Enqueue due scheduled work. Idempotency keys make this safe to call on every worker start."""
    await ensure_sources(session)
    now = utcnow()
    counts = {"sync": 0, "verify": 0, "purge": 0}

    for source in (await session.execute(select(Source))).scalars().all():
        connector = get_connector(source.key)
        if connector is None or not source.enabled or source.paused_reason:
            continue
        if connector.disabled_reason() is not None:
            continue
        last = ensure_utc(source.last_attempt_at)
        if last is not None and now < last + timedelta(minutes=source.interval_minutes):
            continue
        window = int(now.timestamp() // (source.interval_minutes * 60))
        task = await enqueue_task(
            session, "sync_source", {"source": source.key},
            priority=PRIORITY["sync_source_scheduled"], idempotency_key=f"sync:{source.key}:{window}",
        )
        counts["sync"] += task is not None

    stale = (
        await session.execute(
            select(Job.id)
            .where(Job.is_active.is_(True), (Job.last_verified_at.is_(None)) | (Job.last_verified_at < now - timedelta(days=7)))
            .order_by(Job.hiring_confidence.desc())
            .limit(settings.VERIFY_JOBS_PER_RUN)
        )
    ).scalars().all()
    for job_id in stale:
        task = await enqueue_task(
            session, "verify_job", {"job_id": str(job_id)},
            priority=PRIORITY["verify_job"], idempotency_key=f"verify:{job_id}",
        )
        counts["verify"] += task is not None

    # Skip companies already attempted this week, or the same 25 failing ones would starve everyone else.
    recent = select(Task.payload["company_id"].astext).where(
        Task.kind == "enrich_company", Task.created_at > now - timedelta(days=7)
    )
    unverified = (
        await session.execute(
            select(Company.id)
            .where(
                Company.domain_verified.is_(False), Company.domain.is_not(None), Company.is_agency.is_(False),
                Company.id.cast(String).not_in(recent),
            )
            .order_by(Company.id)
            .limit(ENRICH_PER_RUN)
        )
    ).scalars().all()
    for company_id in unverified:
        task = await enqueue_task(
            session, "enrich_company", {"company_id": str(company_id)},
            priority=PRIORITY["enrich_company"], idempotency_key=f"enrich:{company_id}:{now.isocalendar().week}",
        )
        counts["enrich"] = counts.get("enrich", 0) + (task is not None)

    task = await enqueue_task(
        session, "purge", {}, priority=PRIORITY["purge"], idempotency_key=f"purge:{now.date().isoformat()}"
    )
    counts["purge"] += task is not None
    await session.commit()
    return counts
