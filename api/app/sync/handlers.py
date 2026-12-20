from __future__ import annotations

import logging
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.cache import purge_http_cache
from app.core.config import settings
from app.core.time import utcnow
from app.jobs.freshness import expire_job, refresh_job_freshness
from app.matching.service import ensure_requirements, match_job_for_all_users, rematch_user
from app.models import Application, Job, SyncRun, UserJobState, WorkerRun
from app.sync.queue import PRIORITY, enqueue_task

log = logging.getLogger("jobpilot.sync")

BLOCKED_VERIFY_HOSTS = ("indeed.", "linkedin.", "x.com", "twitter.com", "reddit.com")


async def handle_extract_requirements(session: AsyncSession, payload: dict) -> str:
    job = await session.get(Job, uuid.UUID(payload["job_id"]))
    if job is None:
        return "succeeded"
    await ensure_requirements(session, job)
    await enqueue_task(
        session, "match_job", {"job_id": str(job.id)},
        priority=PRIORITY["match_job"], idempotency_key=f"match:{job.id}",
    )
    await session.commit()
    return "succeeded"


async def handle_match_job(session: AsyncSession, payload: dict) -> str:
    await match_job_for_all_users(session, uuid.UUID(payload["job_id"]))
    await session.commit()
    return "succeeded"


async def handle_rematch_user(session: AsyncSession, payload: dict) -> str:
    await rematch_user(session, uuid.UUID(payload["user_id"]))
    return "succeeded"


async def handle_verify_job(session: AsyncSession, payload: dict) -> str:
    """One robots-allowed GET of the apply URL; 404/410 => expired. Never for blocked sites."""
    job = await session.get(Job, uuid.UUID(payload["job_id"]))
    if job is None or not job.is_active:
        return "succeeded"
    url = job.apply_url or job.job_url
    if not url or any(h in url for h in BLOCKED_VERIFY_HOSTS):
        return "succeeded"
    try:
        async with httpx.AsyncClient(
            timeout=settings.HTTP_TIMEOUT_SECONDS, follow_redirects=True, headers={"User-Agent": settings.HTTP_USER_AGENT}
        ) as client:
            resp = await client.get(url)
    except httpx.HTTPError:
        return "succeeded"  # transient network trouble is not evidence the job closed
    if resp.status_code in (404, 410):
        expire_job(job, "http_gone")
    elif resp.status_code < 400:
        job.last_verified_at = utcnow()
    await session.commit()
    return "succeeded"


async def handle_purge(session: AsyncSession, payload: dict) -> str:
    now = utcnow()
    await purge_http_cache(session)
    await session.execute(delete(SyncRun).where(SyncRun.started_at < now - timedelta(days=30)))
    await session.execute(delete(WorkerRun).where(WorkerRun.started_at < now - timedelta(days=30)))
    keep = select(UserJobState.job_id).where(UserJobState.saved.is_(True)).union(select(Application.job_id))
    await session.execute(
        delete(Job).where(Job.is_active.is_(False), Job.expired_at < now - timedelta(days=90), Job.id.not_in(keep))
    )
    await refresh_job_freshness(session, now)
    await session.commit()
    return "succeeded"


async def handle_enrich_company(session: AsyncSession, payload: dict) -> str:
    from app.enrichment.service import enrich_company

    summary = await enrich_company(session, uuid.UUID(payload["company_id"]), scan=bool(payload.get("scan")))
    log.info("enrich_company %s -> %s", payload["company_id"], summary)
    await session.commit()
    return "succeeded"


HANDLERS = {
    "enrich_company": handle_enrich_company,
    "extract_requirements": handle_extract_requirements,
    "match_job": handle_match_job,
    "rematch_user": handle_rematch_user,
    "verify_job": handle_verify_job,
    "purge": handle_purge,
}

_ = async_sessionmaker
