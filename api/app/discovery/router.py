from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.deps import get_current_user
from app.core.db import get_session
from app.core.time import utcnow
from app.discovery.service import (
    get_for_user,
    latest_for_user,
    next_scheduled_run,
    serialize_discovery,
    start_discovery,
)
from app.jobs.feed import FeedFilters, get_feed
from app.matching.weights import merge_prefs
from app.models import (
    Application,
    ApplicationEvent,
    Job,
    Match,
    User,
    UserJobState,
    UserSettings,
)
from app.schemas.discovery import DiscoveryOut, StartDiscoveryOut, SyncStatusOut
from app.schemas.overview import OverviewCounts, OverviewOut
from app.sync.health import compute_sync_status

router = APIRouter(tags=["discovery"])


@router.post("/discovery/start", response_model=StartDiscoveryOut)
async def discovery_start(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    return await start_discovery(session, user.id)


@router.get("/discovery/latest", response_model=DiscoveryOut | None)
async def discovery_latest(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    return await latest_for_user(session, user.id)


@router.get("/discovery/{request_id}", response_model=DiscoveryOut)
async def discovery_get(
    request_id: uuid.UUID,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    out = await get_for_user(session, user.id, request_id)
    if out is None:
        raise HTTPException(status_code=404, detail="Discovery request not found")
    return out


@router.get("/sync/status", response_model=SyncStatusOut)
async def sync_status(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    return await compute_sync_status(session)


overview_router = APIRouter(tags=["overview"])


@overview_router.get("/overview", response_model=OverviewOut)
async def overview(
    user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)
):
    us = await session.get(UserSettings, user.id)
    prefs = merge_prefs(us.match_prefs if us else None)
    min_score = int(prefs.get("min_score_to_show", 40))
    include_stale = bool(prefs.get("include_stale", False))

    app_counts_rows = (
        await session.execute(
            select(Application.status, func.count())
            .where(Application.user_id == user.id)
            .group_by(Application.status)
        )
    ).all()
    app_counts = {row[0]: int(row[1]) for row in app_counts_rows}

    saved_count = int(
        (
            await session.execute(
                select(func.count())
                .select_from(UserJobState)
                .where(UserJobState.user_id == user.id, UserJobState.saved.is_(True))
            )
        ).scalar_one()
    )

    visible_filters = [
        Match.user_id == user.id,
        Match.excluded.is_(False),
        Match.score >= min_score,
        Job.is_active.is_(True),
    ]
    if not include_stale:
        visible_filters.append(Job.is_stale.is_(False))
    visible_matches = int(
        (
            await session.execute(
                select(func.count())
                .select_from(Match)
                .join(Job, Job.id == Match.job_id)
                .where(*visible_filters)
            )
        ).scalar_one()
    )

    activity_rows = (
        await session.execute(
            select(ApplicationEvent, Application.id, Job.title, Job.id)
            .join(Application, Application.id == ApplicationEvent.application_id)
            .join(Job, Job.id == Application.job_id)
            .where(Application.user_id == user.id)
            .order_by(ApplicationEvent.created_at.desc())
            .limit(12)
        )
    ).all()
    recent_activity = [
        {
            "id": str(ev.id),
            "kind": ev.kind,
            "application_id": str(app_id),
            "job_id": str(job_id),
            "job_title": title,
            "from_status": ev.from_status,
            "to_status": ev.to_status,
            "note": ev.note,
            "created_at": ev.created_at.isoformat(),
        }
        for ev, app_id, title, job_id in activity_rows
    ]

    follow_up_rows = (
        await session.execute(
            select(Application, Job.title)
            .join(Job, Job.id == Application.job_id)
            .where(Application.user_id == user.id, Application.next_follow_up_at.is_not(None))
            .order_by(Application.next_follow_up_at.asc())
            .limit(6)
        )
    ).all()
    follow_ups = [
        {
            "application_id": str(app.id),
            "job_id": str(app.job_id),
            "job_title": title,
            "status": app.status,
            "next_follow_up_at": app.next_follow_up_at.isoformat() if app.next_follow_up_at else None,
            "overdue": bool(app.next_follow_up_at and app.next_follow_up_at < utcnow()),
        }
        for app, title in follow_up_rows
    ]

    discovery = await latest_for_user(session, user.id)
    sync = await compute_sync_status(session)
    try:
        top_cards, _ = await get_feed(session, user.id, FeedFilters(limit=5))
    except Exception:
        top_cards = []

    from app.models import CandidateProfile

    profile = await session.get(CandidateProfile, user.id)
    profile_complete = bool(
        profile
        and (profile.skills or [])
        and (profile.target_roles or [])
        and ((profile.preferred_locations or []) or profile.remote_pref)
    )

    next_hint = None
    if not discovery or discovery.status in {"queued", "failed", "partially_completed"}:
        next_hint = f"Next scheduled run ≈ {next_scheduled_run().strftime('%H:%M')} UTC"

    return OverviewOut(
        counts=OverviewCounts(
            saved=saved_count,
            applications=sum(app_counts.values()),
            applied=app_counts.get("applied", 0)
            + app_counts.get("assessment", 0)
            + app_counts.get("interview", 0)
            + app_counts.get("offer", 0)
            + app_counts.get("rejected", 0)
            + app_counts.get("withdrawn", 0),
            interviews=app_counts.get("interview", 0),
            offers=app_counts.get("offer", 0),
            visible_matches=visible_matches,
        ),
        application_counts=app_counts,
        recent_activity=recent_activity,
        follow_ups=follow_ups,
        discovery=discovery,
        sync=sync,
        top_matches=top_cards,
        profile_complete=profile_complete,
        next_run_hint=next_hint,
    )


_ = (timedelta, and_, serialize_discovery)
