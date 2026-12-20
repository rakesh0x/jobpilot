from __future__ import annotations

from datetime import timedelta

from sqlalchemy import and_, not_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.time import ensure_utc, utcnow
from app.jobs.dedup import _recompute_confidence
from app.matching.scorer import is_stale
from app.models import Job, JobSource


def expire_job(job: Job, reason: str, now=None) -> None:
    job.is_active = False
    job.expired_at = now or utcnow()
    job.expiry_reason = reason


async def mark_stale_jobs(session: AsyncSession, now=None) -> int:
    now = now or utcnow()
    stale_cutoff = now - timedelta(days=settings.JOB_STALE_DAYS)
    verify_cutoff = now - timedelta(days=14)
    is_stale_expr = or_(
        and_(Job.posted_at.is_not(None), Job.posted_at < stale_cutoff),
        and_(Job.last_verified_at.is_not(None), Job.last_verified_at < verify_cutoff),
        and_(Job.last_verified_at.is_(None), Job.first_discovered_at < verify_cutoff),
    )
    res1 = await session.execute(
        update(Job).where(Job.is_active.is_(True), is_stale_expr, Job.is_stale.is_(False)).values(is_stale=True)
    )
    res2 = await session.execute(
        update(Job)
        .where(Job.is_active.is_(True), not_(is_stale_expr), Job.is_stale.is_(True))
        .values(is_stale=False)
    )
    return int((res1.rowcount or 0) + (res2.rowcount or 0))


async def expire_closing_passed(session: AsyncSession, now=None) -> int:
    now = now or utcnow()
    rows = (
        await session.execute(
            select(Job).where(
                Job.is_active.is_(True), Job.closes_at.is_not(None), Job.closes_at < now
            )
        )
    ).scalars().all()
    for job in rows:
        expire_job(job, "closing_date_passed", now)
    return len(rows)


async def handle_source_absence(
    session: AsyncSession,
    source_key: str,
    seen_job_ids: set,
    *,
    full_sync: bool,
    started_at,
) -> int:
    """Expire jobs a full sync no longer returns, or count missed syncs for incremental feeds."""
    jobs = (
        await session.execute(
            select(Job).where(Job.is_active.is_(True), Job.source == source_key)
        )
    ).scalars().all()
    deactivated = 0
    for job in jobs:
        if job.id in seen_job_ids:
            continue
        # Still present from another source? Keep it alive.
        other = (
            await session.execute(
                select(JobSource.id).where(
                    JobSource.job_id == job.id,
                    JobSource.source != source_key,
                    JobSource.last_seen_at >= (started_at or utcnow()) - timedelta(days=1),
                )
            )
        ).first()
        if other is not None:
            continue
        if full_sync:
            expire_job(job, "removed_from_source")
            deactivated += 1
        else:
            job.missed_syncs = (job.missed_syncs or 0) + 1
            if job.missed_syncs >= 2:
                expire_job(job, "missed_syncs")
                deactivated += 1
    return deactivated


async def refresh_job_freshness(session: AsyncSession, now=None, limit: int = 10_000) -> int:
    """Recompute stale flag + decayed hiring confidence for active jobs."""
    now = now or utcnow()
    changed = await mark_stale_jobs(session, now)
    rows = (
        await session.execute(select(Job).where(Job.is_active.is_(True)).limit(limit))
    ).scalars().all()
    for job in rows:
        job.is_stale = is_stale(job, now)
        await _recompute_confidence(session, job, now)
    await session.flush()
    return changed


def is_verified_recently(job: Job, now=None) -> bool:
    now = now or utcnow()
    verified = ensure_utc(job.last_verified_at)
    return verified is not None and (now - verified) <= timedelta(days=7)
